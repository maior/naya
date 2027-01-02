"""Pipeline driver and CLI: compile_source, build, main."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import (
    agent,
    ask,
    crates,
    faults,
    making,
    maps,
    messages,
    packages,
    refusing,
    saying,
    stops,
    together,
    touched,
    web,
)
from . import swap as handing
from .checker import Checker
from .codegen import Codegen
from .codegen_types import snake
from .errors import NayaError, shown
from .lensmodel import lens_model
from .modules import load, on_disk
from .names import Names
from .nodes import Call, FieldGet, Program, StrLit, Var, dump_ast, fmt_pos, src_of, walk_exprs
from .ownership import Ownership
from .reqs import requirements_of
from .sourcemap import locate, strip_marks

NO_MAIN = "no 'fn main()' found"
WHY = Path(__file__).resolve().parents[2] / "agents/once.py"  # belongs to Naya Agents, as the keeper does (alongside.py)
SUFFIX = ".exe" if os.name == "nt" else ""


def utf8():
    """What is read and told is UTF-8 also where the computer's own encoding is another, as on Windows."""
    for s in (sys.stdin, sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")


@dataclass
class Result:
    tokens: list
    program: Program
    ast_text: str
    types_text: str
    modes: dict
    ownership_text: str
    rust: str
    cargo_toml: str
    lens: dict
    formatted: bool = False
    choices: list = field(default_factory=list)  # every codegen choice (Codegen.pick), for the mutation harness
    places: object = None  # the accesses codegen read (Track K3)
    ownership: object = None  # the Ownership codegen read: the types of external functions (X1)
    stops: list = field(default_factory=list)  # where it can stop while it runs (stops.py)


def rustfmt(text: str):
    """Format generated Rust with rustfmt if available (as bindgen etc. do). Returns (text, formatted)."""
    exe = shutil.which("rustfmt")
    if not exe:
        return text, False
    p = subprocess.run([exe, "--edition", "2021", "--emit", "stdout"], input=text, capture_output=True, encoding="utf-8", errors="replace")
    return (p.stdout, True) if p.returncode == 0 and p.stdout.strip() else (text, False)


def remap_spans(rust: str, items):
    """Recompute 1-based Rust line spans after formatting: item start .. first top-level `}`."""
    lines = rust.split("\n")
    spans = {}
    for name, head in items:
        generic = head[:-1] + "<"  # `fn find<'a>(` as well as `fn find(`
        start = next(i for i, l in enumerate(lines, 1) if l.startswith((head, generic)))
        if head.startswith(("struct", "enum")) and start > 1 and lines[start - 2].startswith("#["):
            start -= 1
        # an empty body is folded onto the head line by rustfmt (`fn noop() {}`): the item ends where it starts
        end = start if lines[start - 1].rstrip().endswith("{}") else \
            next(i for i, l in enumerate(lines, 1) if i >= start and l.startswith("}"))
        spans[name] = (start, end)
    return spans


def checksums(files, modules, rust):
    """Of every text the positions in lens.json point into: a viewer can tell when one has changed (Track L2)."""
    texts = {**{m["file"]: text for m, (_, text) in zip(modules, files)}, "main.rs": rust}
    return {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()}


def source_id(files, modules):
    """Of the program as it was written, its imports included: a running server puts it into its file of events, so that a reader knows
    whether the lines told there are still the lines of the file."""
    return hashlib.sha256(json.dumps(sorted((m["file"], text) for m, (_, text) in zip(modules, files))).encode()).hexdigest()[:12]


def compile_source(src: str, filename="<src>", mutate=None, need_main=True, fmt=True, read=on_disk, library=False, swap=False, instead=None) -> Result:
    """library: the Rust stops on an overflow by itself, for a crate that others build (library.py).
    swap: a server that can hand its ledger over to a repaired one (swap.py).
    fmt=False skips rustfmt, for callers that only want errors or decisions; read, instead: see modules.load.
    mutate(prog, checker, own, gen), if given, runs between ownership and codegen: the mutation harness uses it
    to flip one decision (ownership state) or set a codegen override (gen.overrides)."""
    prog, toks, files, modules = load(src, filename, read, instead)  # Track I4: imported files join the entry's Program
    try:
        return _compiled(prog, toks, files, modules, src, filename, mutate, need_main, fmt, library, swap)
    except NayaError as e:
        raise prog.names.error(e) from None


def _compiled(prog, toks, files, modules, src: str, filename="<src>", mutate=None, need_main=True, fmt=True, library=False, swap=False) -> Result:
    reqs = requirements_of([f for f, m in zip(files, modules) if "package" not in m])  # those of a package are its own
    named = {path: m["file"] for (path, _), m in zip(files, modules)}
    for q in [*reqs[0], *reqs[1]]:
        q["naya_file"] = named[q.pop("file")]
    prog.calls = web.calls(src, prog, filename)
    try:
        prog.messages = None if library else messages.of(packages.toml_of(filename))
    except messages.Wrong as e:
        raise NayaError(f"naya.toml: {e}", 1, 1, filename) from None
    prog.web = ask.prepared(filename) if ask.asks(prog) else None
    if library and prog.agents:
        a = prog.agents[0]
        raise NayaError(f"a library cannot have an agent fn: '{a.name}' belongs into a program", *a.pos, a.file)
    prog.said = agent.prepared(filename, prog.agents) if prog.agents else None
    agent.judges(prog)
    try:
        checker = Checker(prog, filename).run()
    except NayaError as e:
        raise (agent.own_errors(prog, e) if prog.agents else e) from None
    if need_main and not library and "main" not in {f.name for f in prog.fns}:
        raise NayaError(NO_MAIN, 1, 1, filename)
    names = Names(prog, checker)
    names.check()  # two names Rust would spell the same must not reach codegen: one would shadow the other (K6)
    own = Ownership(prog, checker).run()
    own.maps = maps.chosen(prog, checker, library)
    own.hashed = frozenset(t for t, why in own.maps.items() if why is None and not swap)  # a ledger is written in order
    web.changing(prog, own)
    agent.check(prog, own, web.Reach(prog))
    if swap:
        handing.lists(prog)
    touched.mark(prog)
    together.check(prog, own)
    can_stop = stops.stops(prog, own)
    gen = Codegen(prog, checker, own, names)
    gen.strict, gen.swap = library, swap
    gen.stopping = {id(s.node) for s in can_stop}
    gen.filename, gen.source_id = Path(filename).name, source_id(files, modules)
    if mutate is not None:
        mutate(prog, checker, own, gen)
    raw = "// Generated by naya-spike from " + Path(filename).name + ". Do not edit.\n\n" + gen.run()
    clean, marks = strip_marks(raw)  # the source-map marks never reach rustfmt or the output (Track H4)
    rust, formatted = rustfmt(clean) if fmt else (clean, False)
    gen.mark_pos = {gen.marks[n]: pos for n, pos in locate(clean, rust, marks).items()}
    items = [(en.name, f"enum {en.name} ") for en in prog.enums] + [(st.name, f"struct {st.name} ") for st in prog.structs] + [(f.name, f"fn {snake(f.name)}(") for f in prog.fns]
    gen.spans = remap_spans(rust, items)
    gen.rust_text = rust  # decisions point at lines of the formatted file
    uses = crates.wanted(prog)
    crate = crates.package(Path(filename).stem, uses)
    # overflow-checks in release too: `naya.py run` (debug) and `naya.py exe` (release) must give the same answer;
    # without it an i64 overflow panics in one and silently wraps in the other
    cargo = (f'[package]\nname = "{crate}"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\n'
             + crates.dependencies(prog) + '\n'
             '[profile.release]\noverflow-checks = true\n\n'
             '[lints.rust]\ndead_code = "allow"\n')  # an unread field is no news to someone who runs a Naya program
    types = "\n".join(checker.types_log) + "\n\n-- expression types\n" + "".join(
        f"  {fmt_pos(e.pos)}  {src_of(e)} : {e.ty}\n" for f in prog.fns for e in walk_exprs(f.body)
        if isinstance(e, (Var, FieldGet, Call, StrLit)))
    lens = lens_model(prog, checker, own, gen, filename, reqs, modules)
    if prog.packages:
        packages.fence(own, lens, prog.packages, prog.names, {f.name: f.file for f in prog.fns})
    lens = prog.names.model(lens)
    return Result(toks, prog, dump_ast(prog), types, dict(own.modes), own.report(), rust, cargo,
                  {**lens,
                   "stops": [{**s.model(), "rust_lines": lines_of(s, gen)} for s in can_stop], "refusals": refusing.model(gen.refusing, prog, Path(filename).name), "sha256": checksums(files, modules, rust), "source_id": gen.source_id}, formatted,
                  [{k: (list(v) if isinstance(v, tuple) else v) for k, v in c.items() if k != "node"}
                   | {"pos": list(c["node"].pos), "alts": [list(a) if isinstance(a, tuple) else a for a in c["alts"]]}
                   for c in sorted(gen.choice_log.values(), key=lambda c: tuple(c["node"].pos))],
                  gen.places, own, can_stop)


def lines_of(stop, gen):
    """The lines of the Rust that this stop can come from; those of the whole function when it is no expression of its own there."""
    at = gen.mark_pos.get(("stop", id(stop.node)))
    first, last = (at[0][0], at[1][0]) if at else gen.spans.get(stop.fn, (1, 1))
    return list(range(first, last + 1))


def build(path, out, alone=False):
    """alone: a file without a main is a part of other programs. It is built with an empty one, so that rustc sees all of it."""
    src = Path(path).read_text(encoding="utf-8")
    try:
        r = compile_source(src, str(path))
    except NayaError as e:
        if not alone or e.msg != NO_MAIN:
            raise
        r = compile_source(f"{src}\n\nfn main() {{}}\n", str(path))
    write(r, path, out)
    return r, Path(out)


def write(r, path, out):
    """DIR/build (the Rust project) and the compiler's reports, for a CompileResult of the program at path."""
    out = Path(out)
    (out / "build" / "src").mkdir(parents=True, exist_ok=True)
    (out / "tokens.txt").write_text("".join(f"{t.line}:{t.col}\t{t.kind}\t{t.value!r}\n" for t in r.tokens),
                                    encoding="utf-8")
    (out / "ast.txt").write_text(r.ast_text, encoding="utf-8")
    (out / "types.txt").write_text(r.types_text, encoding="utf-8")
    (out / "ownership.txt").write_text(r.ownership_text, encoding="utf-8")
    (out / "build" / "Cargo.toml").write_text(r.cargo_toml, encoding="utf-8")
    (out / "build" / "src" / "main.rs").write_text(r.rust, encoding="utf-8")
    if not crates.prepare(r.program, re.search(r'name = "([^"]+)"', r.cargo_toml)[1], path, out / "build"):
        for line in crates.raised(r.program):  # the versions are chosen now, and kept
            print(line, file=sys.stderr)
    (out / "lens.json").write_text(json.dumps(r.lens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def speak(r, out):
    """The program that is built now says by itself where and why it stops (saying.py)."""
    text = saying.spoken(r)
    if text != r.rust:
        (out / "build" / "src" / "main.rs").write_text(text, encoding="utf-8")
        (out / "build" / "src" / saying.FILE).write_text(saying.table(r), encoding="utf-8")


def shown_as(path, out):
    """The name by which a person means this program: of naya.toml, or its file."""
    return out.name if out.parent.name == "out" else path


def once(r, cmd, path, out, env=None):
    """Runs a program that ends, says what it could not say itself, and keeps how it ended for `naya home`."""
    from . import alongside, home
    told = (out / "said").resolve()
    told.unlink(missing_ok=True)
    home.forget(out, home.LAST)
    since = time.monotonic()
    code = alongside.finish(subprocess.Popen(cmd, stdin=alongside.given(), env={**(env or os.environ), saying.TELL: str(told)}))
    seconds = time.monotonic() - since
    stop = saying.which(r, code, told.read_text() if told.exists() else "")
    told.unlink(missing_ok=True)
    if said := saying.ended(r, code, seconds, stop):
        print(said, file=sys.stderr)
    if code not in (-2, -15, -9):  # a person ended it
        home.ended(out, path, "well" if code == 0 else "stopped" if stop or code == 101 or code < 0 else "own", code, {**saying.note(r, stop), "args": cmd[1:]})
        if stop and stop.kind != "deep" and saying.at_terminal() and alongside.asks():
            print(f"      고칠 방법: naya why {shown_as(path, out)}" if saying.korean() else f"      what may be done: naya why {shown_as(path, out)}", file=sys.stderr)
    return code


def unreadable(path):
    """Why the program at path cannot be read, or None."""
    try:
        path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "there is no such file"
    except UnicodeDecodeError:
        return "it is not text in UTF-8"
    except OSError as e:  # Windows tells a folder as a file that may not be read
        return "it is a folder" if path.is_dir() else e.strerror
    return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # words after `--` belong to the program (`naya.py run f.naya -- a b`), not to naya
    argv, prog_args = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    if argv[:1] == ["lsp"]:  # an editor may add its own flags (--stdio)
        from .lsp import serve
        return serve()
    put_in = argv[:1] == ["run"] and "--calls" in argv
    argv = [a for a in argv if not (put_in and a == "--calls")]
    alone = argv[:1] == ["run"] and "--alone" in argv
    argv = [a for a in argv if not (alone and a == "--alone")]
    if argv[:1] == ["run"] and "--held" in argv:
        from . import alongside
        argv = [a for a in argv if a != "--held"]
        alongside.hold()
    if argv[:1] in (["run"], ["verify"]) and "--at" in argv:
        k = argv.index("--at")
        if k + 1 == len(argv):
            print("--at needs a folder", file=sys.stderr)
            return 2
        try:
            os.chdir(argv[k + 1])
        except OSError as e:
            print(f"cannot go to {argv[k + 1]}: {e.strerror}", file=sys.stderr)
            return 1
        argv = argv[:k] + argv[k + 2:]
    if argv[:1] == ["add"]:
        from .fetch import main as add
        return add(argv[1:])
    if argv[:1] == ["ai"]:
        from .ai import main as choose
        return choose(argv[1:])
    if argv[:1] == ["why"]:
        return subprocess.call([sys.executable, str(WHY), *argv[1:]])
    if argv[:1] == ["panel"]:
        from .panel import main as panel
        return panel(argv[1:])
    if argv[:1] == ["update"]:
        from .update import main as update
        return update(argv[1:])
    if argv[:1] == ["lib"] and len(argv) > 1:
        from .library import main as lib
        return lib(argv[1:])
    if argv and argv[0] in ("check", "build", "run", "verify") and not put_in and len(argv) < 3 and not [a for a in argv[1:] if a.endswith(".naya") or a.startswith("-") or Path(a).exists()]:
        from .project import main as project  # nothing, or a name that naya.toml knows
        return project(argv[0], argv[1:], prog_args, alone)
    if not argv and sys.argv[1:] == []:
        from . import home
        if home.wanted():
            return home.main([sys.executable, sys.argv[0]])
    if argv[:1] == ["home"]:
        from .homepage import main as homepage
        return homepage([sys.executable, sys.argv[0]], argv[1:])
    if len(argv) < 2 or argv[0] not in ("check", "build", "run", "verify", "exe"):
        print("usage: naya.py check|build|run|verify|exe FILE.naya [--out DIR] [-o EXE] [-- PROGRAM ARGS]   or: naya.py lsp\n"
              "       naya.py lib FILE.naya [--for rust,python] [-o DIR]   a library, in DIR/rust and DIR/python (dist)\n"
              "       naya.py check|build|verify [NAME], naya.py run [NAME]   what naya.toml names\n"
              "       naya.py add ADDRESS [--version 1.2.0]   the code of another team, out of git into packages/\n"
              "       naya.py update [NAME] [--take]   a new version of it: what it changes here, and then take it\n"
              "       naya.py ai [NAME [MODEL]]|off   which AI finds repairs and answers an agent fn: ollama, claude, anthropic or company\n"
              "       naya.py why NAME|FILE.naya [--keep N]   what may be done about a program that has stopped: asks the chosen AI, and tries what it says\n"
              "       naya.py run --calls FILE.naya   put in the requests of the '// call' comments and the answers of FILE.web/, open no connection\n"
              "       naya.py run --alone ..   a server without the picture and the agent that come with it\n"
              "       naya.py run|verify .. --at DIR   for an editor: as if the command was given in that folder\n"
              "       naya.py home [--no-open]   what runs, what the agent did and what needs you, as a picture in the browser\n"
              "       naya.py home|run .. --held   for an app that starts it: it ends when its stdin closes\n"
              "       naya.py panel FILE.naya --out DIR   for an editor that starts it: what it shows beside the code",
              file=sys.stderr)
        return 2
    if why := unreadable(Path(argv[1])):
        print(f"cannot read {argv[1]}: {why}", file=sys.stderr)
        return 1
    out = argv[argv.index("--out") + 1] if "--out" in argv else "out"
    with making.trying(argv[1], {"verify": "test", "run": "run"}.get(argv[0], "build"), out if argv[0] == "run" else None) as told:
        code = on_file(argv, out, prog_args, alone, put_in, told)
        if code and argv[0] != "verify" or argv[0] == "run":
            told.code(code)
        return code


def on_file(argv, out, prog_args, alone, put_in, told):
    """A command that names a file. told: how it goes (making.py)."""
    if argv[0] != "check":  # which is for editors, and costs nothing
        messages.ready(argv[1])
    if argv[0] == "check":  # for editors: every compiler step, no files but the line of making.py, and a library file needs no main
        try:
            r = compile_source(Path(argv[1]).read_text(encoding="utf-8"), argv[1], need_main=False, fmt=False)
        except NayaError as e:
            told.failed(e)
            print(shown(e, on_disk), file=sys.stderr)
            return 1
        print("\n".join(["ok", *stops.told(r.stops), *agent.notices(r.program), *(r.program.messages.notes if r.program.messages else ())]))
        return 0
    if argv[0] == "verify":
        from .verify import verify
        try:
            check, outdir = verify(argv[1], out)
        except NayaError as e:
            told.failed(e)
            print(shown(e, on_disk), file=sys.stderr)
            return 1
        told.checked(check)
        print(f"{summary(check)} -> {outdir}/rustc_check.json")
        if not check["ok"] and (why := (check.get("run") or {}).get("said")):
            print(why)
        for x in faults.told(check.get("faults")):
            print(x)
        for e in check["errors"]:
            if e["match"] == "extern":
                print(f"  {e['where']}: {e['message']}")
        return 0 if check["ok"] else 2
    try:
        r, outdir = build(argv[1], out)
        if put_in and not (web.serves(r.program) or ask.asks(r.program) or r.program.agents):
            raise NayaError("--calls is for a program that says serve or asks another server: this one has no server to ask", 1, 1, argv[1])
    except NayaError as e:
        told.failed(e)
        print(shown(e, on_disk), file=sys.stderr)
        return 1
    for note in r.program.messages.notes if r.program.messages else ():
        print(note, file=sys.stderr)
    # flushed: the program's own output must come after this line even when stdout is a pipe
    print(f"ok: wrote {outdir}/ (tokens, ast, types, ownership, lens.json, build/)", flush=True)
    if argv[0] in ("run", "exe") and shutil.which("cargo") is None:
        print(f"cannot {argv[0]}: 'cargo' not found on PATH. Install the Rust toolchain via rustup "
              "(https://rustup.rs) and retry. The generated project is in " f"{outdir}/build", file=sys.stderr)
        return 3
    if put_in:
        return with_calls(r, argv[1], outdir, prog_args)
    if argv[0] in ("run", "exe"):
        speak(r, outdir)
    if argv[0] == "run":
        from . import alongside
        with_picture, heal = not alone and alongside.wanted(web.serves(r.program)), None
        if with_picture and alongside.heals():
            r, heal = replaceable(r, argv[1], outdir)
        p = subprocess.run(["cargo", "build", "--quiet", *crates.flags(outdir / "build"), "--message-format=json-render-diagnostics"],
                           cwd=outdir / "build", stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        crates.keep(outdir / "build")
        if p.returncode != 0:
            return p.returncode
        made = [json.loads(ln) for ln in p.stdout.splitlines() if ln.startswith("{")]
        exe_ = next(m["executable"] for m in reversed(made) if m.get("executable"))
        cmd = [exe_, *prog_args]  # where the command was given: a file it names is looked for there (X2)
        from . import ai
        env = ai.handed(r.program.agents, os.environ)
        if with_picture:
            code = alongside.run(cmd, argv[1], outdir, heal, env)
        elif web.serves(r.program):
            code = alongside.finish(subprocess.Popen(cmd, stdin=alongside.given(), env=env))
        else:
            code = once(r, cmd, argv[1], outdir, env)
        return code if code >= 0 else 128 - code  # stopped by a signal, as a shell tells it
    if argv[0] == "exe":
        if web.serves(r.program):
            from . import alongside, beside
            heal = None
            if alongside.heals():
                r, heal = replaceable(r, argv[1], outdir)
            beside.put(r, argv[1], outdir, heal == "", heal)
        return exe(r, outdir, Path(argv[argv.index("-o") + 1]) if "-o" in argv else outdir / Path(argv[1]).stem)
    return 0


def replaceable(r, path, outdir):
    """(the server built so that a repair can take its place while it runs, ""), or (r, why that is not possible)."""
    if why := handing.reason(r.program):
        return r, why
    r = compile_source(Path(path).read_text(encoding="utf-8"), path, swap=True)
    write(r, path, outdir)
    speak(r, outdir)
    return r, ""


def summary(check):
    n = len(check["errors"])
    linked = sum(1 for e in check["errors"] if e["decisions"])
    tests = (check.get("run") or {}).get("tests", [])
    status = "ok" if check["ok"] else "rustc errors" if n else "a save goes wrong" if (check.get("faults") or {}).get("wrong") else "a limit was broken" if "agents" in check else "tests failed" if tests else "cargo failed"
    tail = f", tests {sum(1 for t in tests if t['pass'])}/{len(tests)} passed" if tests else ""
    tail += f", {check['agents']['told']}" if "agents" in check else ""
    tail += f", {faults.short(check['faults'])}" if "faults" in check else ""
    return f"{status}: {n} {'rustc error(s)' if tests else 'error(s)'}, {linked} attributed to decisions{tail}"


def with_calls(r, path, outdir, prog_args):
    """The program with the requests of its comments and the answers of its .web folder, in a folder of its own as `naya verify` runs it."""
    from . import cage, trial, vfs
    program = trial.native(r, path, outdir / "trial", outdir / "build/target").resolve()
    with cage.Run(start=vfs.start_files(path)) as run:
        code = subprocess.call([*run.prefix, program, *prog_args], cwd=run.folder, env=run.env)
    return code if code >= 0 else 128 - code


def exe(r, outdir, dest):
    """cargo build --release, then copy the native binary to dest: the program runs without naya or cargo."""
    p = subprocess.run(["cargo", "build", "--release", "--quiet", *crates.flags(outdir / "build")], cwd=outdir / "build",
                       capture_output=True, encoding="utf-8", errors="replace")
    crates.keep(outdir / "build")
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        return 2
    crate = re.search(r'name = "([^"]+)"', r.cargo_toml).group(1) + SUFFIX
    if SUFFIX and dest.suffix.lower() != SUFFIX:
        dest = dest.with_name(dest.name + SUFFIX)
    target = Path(os.environ.get("CARGO_TARGET_DIR") or outdir / "build" / "target")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target / "release" / crate, dest)
    print(f"executable: {dest}")
    return 0
