"""Track N3, stage 3: `naya update` takes a new version of a package, after it has shown what that changes here (docs/packages-design.md).

    naya update                              which packages have a new version
    naya update money [--version 1.3.0]      what the newest one with the same first number changes for this project; nothing is changed
    naya update money --take                 the same, and then it is taken

Three things are looked at: what the package does outside and did not before, the shape of what the project uses, and the answers
(compared.py). The new version is put together aside, as `naya add` does it, and the programs are compiled where they are, with the packages
of that folder. Nothing that a person has to allow is allowed here: `may` in naya.toml is theirs.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import compared, crates, fetch, lock, packages, project, vfs
from .errors import NayaError, shown
from .fetch import FetchError
from .lexer import tokenize
from .modules import on_disk
from .parser import parse

USAGE = "usage: naya update   which packages have a new version, or: naya update NAME [--version 1.3.0] [--take]"
PAGE = Path(__file__).with_name("update.html")
SHOWN = 5  # examples of one function or program in the terminal


@dataclass
class Update:
    """What a new version changes for this project."""

    name: str
    was: str
    now: str
    others: list = field(default_factory=list)  # (package that came with it, its version before or None, and now or None)
    allowed: tuple = ()  # may, as it stands in naya.toml
    can: dict = field(default_factory=dict)     # {a word of may: the way to it}, what is new
    missing: list = field(default_factory=list)  # words of may that a person has to write first
    rust: list = field(default_factory=list)  # (file, its lines before or None, now or None, how many of them are others)
    libraries: list = field(default_factory=list)  # (Rust library before or None, now or None)
    shapes: list = field(default_factory=list)  # (gone, shape or changes; name, before, now)
    broken: dict = field(default_factory=dict)  # {program: what the compiler says of it with the new version}
    functions: list = field(default_factory=list)  # of compared.Function
    programs: dict = field(default_factory=dict)  # {program: compared.Whole}
    inside: list = field(default_factory=list)  # what works in another way now, and no answer that was tried shows it
    new: list = field(default_factory=list)  # functions and types that it offers and did not before

    @property
    def tried(self):
        return sum(f.tried for f in self.functions)

    @property
    def quiet(self):
        return not (self.can or self.rust or self.libraries or self.shapes or self.broken or self.inside or any(f.changed for f in self.functions) or any(w.changed for w in self.programs.values()))


# ---------------------------------------------------------------- which versions there are
def newest(versions, now):
    """(the highest with the same first number, the highest of all), None where there is no higher one."""
    higher = [v for v in versions if lock.number(v) > lock.number(now)]
    same = [v for v in higher if lock.first(v) == lock.first(now)]
    top = max(higher, key=lock.number, default=None)
    return max(same, key=lock.number, default=None), top if top and lock.first(top) != lock.first(now) else None


def listed(root):
    given = {n: g for n, g in project.read(root / "naya.toml").packages.items() if packages.REMOTE.match(g["from"])}
    if not given:
        yield "naya.toml names no package that was fetched"
    for n, g in given.items():
        same, other = newest(fetch.versions(g["from"]), g["version"])
        yield (f"{n} {g['version']} -> {same}: naya update {n} shows what it changes here" if same else f"{n} {g['version']}: the newest" + (" with this first number" if other else "")) \
            + (f". {other} is there too, with another first number: --version {other}" if other else "")


# ---------------------------------------------------------------- what it changes
@dataclass
class Thing:
    """A function or type of a package, as a person reads it."""

    text: str
    offered: bool
    types: list  # the words of its types
    code: tuple = ()  # its words, without the comments
    changes: list = field(default_factory=list)  # the parameters that a function changes


def entry(at, name):
    """The file that a fetched package offers."""
    folder = at / lock.FOLDER / name
    return next(x.file for x in project.read(folder / "naya.toml", there=False).libraries if x.name == name)


def brought(folder):
    """({Rust file: its text}, {library: how it is wanted}) of a package"""
    rust, libs = {}, {}
    for p in sorted(folder.rglob("*.naya")) if folder.is_dir() else ():
        if not any(part.endswith((".web", ".files")) for part in p.relative_to(folder).parts):  # those are for its tests
            for x in parse(tokenize(on_disk(p), str(p)), str(p)).externs:
                at = p.with_name(x.adapter)
                rust[at.relative_to(folder).as_posix()] = at.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
                for name, version, _, parts in x.crates:
                    libs[crates.same(name)] = name, version, sorted({*parts, *libs.get(crates.same(name), ("", "", ()))[2]})
    return rust, {n: crates.told(*c) for n, c in libs.items()}


def differ(was, now):
    """How many lines of a text are others, more or gone."""
    return sum(max(b - a, d - c) for what, a, b, c, d in difflib.SequenceMatcher(None, was.split("\n"), now.split("\n"), autojunk=False).get_opcodes() if what != "equal")


def of_rust(root, aside, u, touched):
    """What nobody can compare by its answers: the Rust of the packages and its libraries."""
    for p in sorted(touched):
        (had, libs), (has, more) = (brought(at / lock.FOLDER / p) for at in (root, aside))
        mine = "" if p == u.name else f"{p}/"
        for f in sorted({*had, *has}):
            if had.get(f) != has.get(f):
                u.rust.append((mine + f, *(len(x[f].splitlines()) if f in x else None for x in (had, has)), differ(had.get(f, ""), has.get(f, ""))))
        u.libraries += [(libs.get(n), more.get(n)) for n in sorted({*libs, *more}) if libs.get(n) != more.get(n)]


def things(r, file):
    """{name: Thing} of a package that was compiled by itself, and what it can do outside."""
    told, out = r.program.names.told, {}

    def fields(fs):
        return ", ".join(f"{n}: {told(t)}" for n, t in fs)
    lens = {s["name"]: s for s in r.lens["symbols"] if s["kind"] == "fn"}
    for f in r.program.fns:
        if not getattr(f, "package", None) and f.name != "main":
            s = lens[f.name]
            fails = "" if not s["throws"] else " throws" if s["error_type"] in (None, "String") else f" throws {s['error_type']}"
            text = f"{f.name}({fields((p.name, p.type) for p in f.params)})" + ("" if f.ret == "Unit" else f" -> {told(f.ret)}") + fails
            out[f.name] = Thing(text, f.file == str(file), [*(p.type for p in f.params), f.ret, s["error_type"] or ""], changes=[e.removeprefix("mutates:") for e in s["effects"] if e.startswith("mutates:")])
    for d in r.program.structs:
        if not getattr(d, "package", None) and not getattr(d, "given", False):
            out[d.name] = Thing(f"{d.name}({fields(d.fields)})", d.file == str(file), [t for _, t in d.fields])
    for d in r.program.enums:
        if not getattr(d, "package", None):
            out[d.name] = Thing(f"{d.name} {{ {', '.join(v + (f'({fields(fs)})' if fs else '') for v, fs in d.variants)} }}", d.file == str(file), [t for _, fs in d.variants for _, t in fs])
    for x in r.program.externs:
        for f in x.fns if not x.package else ():
            text = f"{f.name}({fields((p.name, p.type) for p in f.params)})" + ("" if f.ret == "Unit" else f" -> {told(f.ret)}") + " throws" * f.throws + " reads only" * f.reads_only + (f" checked by {f.checked_by[0]}" if f.checked_by else "")
            out[f.name] = Thing(text, x.file == str(file), [*(p.type for p in f.params), f.ret], (text, *([f.checked_by[0]] if f.checked_by else ())))
    return _coded(out, r.program)


def reached(names, had, code=False):
    """These names and the types that they lead to; code: and all that their code speaks of."""
    todo = [n for n in names if n in had]
    for n in todo:
        words = had[n].code if code else [w for t in had[n].types for w in re.findall(r"\w+", t)]
        todo += [w for w in dict.fromkeys(words) if w in had and w not in todo]
    return list(dict.fromkeys(todo))


def _coded(out, prog):
    """Puts the words of its code into every Thing."""
    words = {}
    for d in [*prog.fns, *prog.structs, *prog.enums]:
        if d.name in out:
            if d.file not in words:
                words[d.file] = tokenize(on_disk(d.file), d.file)
            nxt = min((e.pos for e in [*prog.fns, *prog.structs, *prog.enums, *prog.externs] if e.file == d.file and e.pos > d.pos), default=(10 ** 9, 0))
            out[d.name].code = tuple(w for t in words[d.file] if tuple(d.pos) <= (t.line, t.col) < tuple(nxt) for w in [str(t.value), *(re.findall(r"\w+", str(t.value)) if t.kind not in ("IDENT", "INT") else ())])
    return out


def compile_(path, instead=None):
    from .driver import compile_source
    return compile_source(Path(path).read_text(encoding="utf-8"), str(path), need_main=False, fmt=False, instead=instead)


def taken(r):
    """{package.name} that the program takes, kinds of enums left out."""
    names = r.program.names
    kept = [*r.program.fns, *r.program.structs, *r.program.enums, *(f for x in r.program.externs for f in x.fns)]
    theirs = {d.file for d in kept if getattr(d, "package", None)}
    real = {str(d.name) for d in kept}
    return [n for n in dict.fromkeys(names.told(x) for p, by in names.seen.items() if p not in theirs for x in by.values() if x in real) if "." in n]


def compare(root, aside, u, touched):
    """Fills in what the packages in `aside` change for the programs of the project. touched: the packages that are others there."""
    toml = (root / "naya.toml").resolve()
    its, pairs, noted, used = project.read(toml), [], {}, {}
    for part in [*its.programs, *its.libraries]:
        try:
            old = compile_(part.file)
        except NayaError as e:
            raise FetchError(f"{part.name} does not compile as it is: put it right first\n{shown(e, on_disk)}") from None
        if not touched & {getattr(d, "package", None) for d in [*old.program.fns, *old.program.structs, *old.program.enums, *old.program.externs]}:
            continue
        used |= dict.fromkeys(taken(old))
        try:
            new = compile_(part.file, {toml: aside / "naya.toml"})
        except NayaError as e:
            said = shown(e, on_disk)
            for at in (aside, root, toml.parent):
                said = said.replace(str(at) + os.sep, "")
            u.broken[part.name] = said
            continue
        pairs.append((old, new, vfs.start_files(part.file)))
        u.programs[part.name], got = compared.whole(old, new, str(part.file))
        for f, calls in got.items():
            noted.setdefault(old.program.names.told(f), {}).update(calls)
    texts = [f.read_text(encoding="utf-8") for at in (root, aside) for p in sorted(touched) for f in sorted((at / lock.FOLDER / p).rglob("*.naya"))]
    others = set()  # what the project uses, and whose code is another one
    for p in sorted(touched):
        here = [n.partition(".")[2] for n in used if n.startswith(f"{p}.")]
        if p != u.name and not here:
            continue
        old, new = (compile_(entry(at, p)) for at in (root, aside)) if (aside / lock.FOLDER / p).is_dir() else (compile_(entry(root, p)), None)
        had, has = things(old, entry(root, p)), things(new, entry(aside, p)) if new else {}
        mine = "" if p == u.name else f"{p}."
        for n in reached(here, had):
            if n not in has or n in here and not has[n].offered:
                u.shapes.append(("gone", mine + n, had[n].text, None))
            elif had[n].text != has[n].text:
                u.shapes.append(("shape", mine + n, had[n].text, has[n].text))
            elif more := [x for x in has[n].changes if x not in had[n].changes]:
                u.shapes.append(("changes", mine + n, None, ", ".join(more)))
        others |= {f"{p}.{n}" for n in here if new is None or any(x not in has or had[x].code != has[x].code for x in reached([n], had, code=True))}
        if p == u.name:
            u.new = [n for n, t in has.items() if t.offered and not (n in had and had[n].offered)]
            does, did = (packages.doings(r.ownership, r.lens, r.program.names, {n for n in t if t[n].offered and any(s["kind"] == "fn" and s["name"] == n for s in r.lens["symbols"])}, r.program.externs) for r, t in ((new, has), (old, had)))
            u.can = {w: way for w, way in does.items() if w not in did}
            u.missing = [w for w in does if w not in its.packages[p].get("may", ())]
    rust = {n for old, new, _ in pairs for r in (old, new) for n in compared.on_rust(r)}
    for n in used:
        if n.partition(".")[0] in touched and n in rust:
            u.functions.append(compared.Function(n, why=compared.RUST))
        elif n.partition(".")[0] in touched and (pair := next((x for x in pairs if compared.same_shape(n, *x[:2])), None)):
            u.functions.append(compared.function(n, *pair[:2], noted.get(n, {}), texts, pair[2], max(compared.ALL // 6, min(compared.ALL, 2 * compared.ALL // len(used)))))
    u.inside = [f.name for f in u.functions if f.name in others and not f.changed]


# ---------------------------------------------------------------- how it is told
def told(u):
    """The lines for the terminal."""
    yield f"{u.name} {u.was} -> {u.now}"
    for n, was, now in u.others:
        yield f"  with it {n} {was or 'comes: '}" + ("" if was is None else " -> " if now else " goes") + (now or "")
    for w, way in u.can.items():
        yield f"  it can now {packages.MAY[w][1]}: {way}"
    if u.can and u.missing:
        yield f"  that is not allowed yet. To allow it, write in naya.toml: {may(u)}"
    for f, was, now, others in u.rust if packages.RUST not in u.can else ():
        yield "  Rust that Naya does not see into: " + (f"{f} is gone" if now is None else f"{f} is new, {now} lines" if was is None else f"{f}: {others} of {now} lines are not the same")
    for was, now in u.libraries if packages.RUST not in u.can else ():
        yield "  " + (f"a library more: {now}" if was is None else f"a library less: {was}" if now is None else f"another version of a library: {was} -> {now}")
    for kind, n, was, now in u.shapes:
        yield {"gone": f"  {n} is gone: {was}", "shape": f"  {was} is now {now}", "changes": f"  {n} changes {now} now"}[kind]
    for p, why in u.broken.items():
        yield f"  {p} does not compile with it:"
        yield from (f"    {x}" for x in why.splitlines())
    for f in u.functions:
        if f.changed:
            yield f"  {f.name}: {len(f.changed)} of {f.tried} calls are answered differently"
            yield from (f"    {call}: {was} -> {now}" + ("   (your program asks this)" if own else "") for call, was, now, own in f.changed[:SHOWN])
            if len(f.changed) > SHOWN:
                yield f"    and {len(f.changed) - SHOWN} more"
    for f in u.functions:
        if f.name in u.inside:
            yield f"  {f.name} works in another way now, and " + (f"none of the {f.tried} calls that were tried shows a difference" if f.tried else "it was not tried")
    for p, w in u.programs.items():
        yield from (f"  {p}: {where}: {was} -> {now}" for where, was, now in w.changed[:SHOWN])
        if len(w.changed) > SHOWN:
            yield f"  {p}: and {len(w.changed) - SHOWN} more"
    ran = [p for p, w in u.programs.items() if not w.why]
    yield ("  all answers are the same: " if u.quiet else "  tried: ") + f"{u.tried} calls of {sum(bool(f.tried) for f in u.functions)} functions" + (f", and all that {', '.join(ran)} {'does' if len(ran) == 1 else 'do'}" if ran else "")
    yield from (f"  not tried: {f.name}, {f.why}" for f in u.functions if f.why)
    yield from (f"  not tried: {p}, {w.why}" for p, w in u.programs.items() if w.why)


def page(u, root, ko, out):
    """The same as a picture, for the person who decides."""
    model = {**asdict(u), "allowed": list(u.allowed), "quiet": u.quiet, "tried": u.tried, "project": project.read(root / "naya.toml").name, "doors": list(packages.MAY), "may": may(u)}
    for f in model["functions"]:
        f["different"], f["changed"] = len(f["changed"]), f["changed"][:12]
    for w in model["programs"].values():
        w["different"], w["changed"] = len(w["changed"]), w["changed"][:12]
    head, tail = PAGE.read_text(encoding="utf-8").replace("__LANG__", "ko" if ko else "en").split("__MODEL__")
    out.parent.mkdir(exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps({"name": u.name, "was": u.was, "now": u.now, "broken": bool(u.broken), "missing": list(u.missing), "rust": bool(u.rust or u.libraries), "different": sum(  # for the first screen (home.py)
        x["different"] > 0 for x in (*model["functions"], *model["programs"].values()))}) + "\n", encoding="utf-8")
    out.write_text(head + json.dumps(model, ensure_ascii=False).replace("<", "\\u003c") + tail, encoding="utf-8")
    return out


def korean(root):
    """Is the page for somebody who writes Korean? The programs of the project say so."""
    its = project.read(root / "naya.toml")
    return any(re.search("[가-힣]", on_disk(x.file)) for x in [*its.programs, *its.libraries])


def may(u):
    have = u.missing
    return f"may = [{', '.join(chr(34) + w + chr(34) for w in packages.MAY if w in have or w in u.allowed)}]"


# ---------------------------------------------------------------- the command
def with_version(text, name, was, now):
    """naya.toml with the other version of a package; all else in it stays."""
    before = tomllib.loads(text)
    want = before | {"packages": before["packages"] | {name: before["packages"][name] | {"version": now}}}
    for m in re.finditer(r"""(["'])""" + re.escape(was) + r"\1", text):
        out = f"{text[:m.start()]}{m[1]}{now}{m[1]}{text[m.end():]}"
        try:
            if tomllib.loads(out) == want:
                return out
        except tomllib.TOMLDecodeError:
            continue
    raise FetchError(f'naya.toml is written in a way that this cannot change. Write version = "{now}" for {name} yourself')


def update(root, name, version=None, take=False):
    """-> (Update or None: there is nothing newer, the lines to tell)"""
    toml = root / "naya.toml"
    text = toml.read_bytes().decode("utf-8")
    given = project.read(toml).packages
    table = lock.read(root)
    if name not in given:
        by = table.get(name, {}).get("by")
        raise FetchError(f"there is no package '{name}' in naya.toml" + (f": {', '.join(by)} uses it, and it comes with that" if by else ""))
    g = given[name]
    if not packages.REMOTE.match(g["from"]):
        raise FetchError(f"{name} is the folder {g['from']}, and is always what stands there")
    if name not in table:
        raise FetchError(f"the package {name} is not fetched yet: run naya add")
    there = fetch.versions(g["from"])
    if version is None and there:
        version, other = newest(there, g["version"])
        if version is None:
            return None, [f"{name} {g['version']}: the newest" + (f" with this first number. {other} is there too: --version {other}" if other else "")]
    f = fetch.begin(root, given)
    try:
        was = {n: dict(got) for n, got in f.table.items()}
        fetch.leave(f, name)
        f.given = given | {name: g | {"version": version}} if version else given
        f.bring(fetch.Want(g["from"], version, g.get("folder", ""), name))
        f.table[name].pop("by", None)
        now = f.table[name]["version"]
        if f.table[name]["sha256"] == was[name]["sha256"] and now == was[name]["version"]:
            return None, [f"{name} {now}: this is the one that is here"]
        touched = {n for n in {*was, *f.table} if was.get(n, {}).get("sha256") != f.table.get(n, {}).get("sha256")}
        u = Update(name, was[name]["version"], now, [(n, was.get(n, {}).get("version"), f.table.get(n, {}).get("version")) for n in sorted(touched - {name})], allowed=tuple(g.get("may", ())))
        every = list(packages.MAY)  # to compare them it may do all; what is not allowed is told
        f.given = {n: x | {"may": every} | ({"version": f.table[n]["version"]} if packages.REMOTE.match(x["from"]) else {"from": (root / x["from"]).resolve().as_posix()}) for n, x in given.items()}
        aside = fetch.aside(f, f.given)
        try:
            of_rust(root, aside, u, touched)
            compare(root, aside, u, touched & set(was))
        except NayaError as e:
            raise FetchError("it cannot be compared, and nothing was changed\n" + shown(e, on_disk).replace(str(aside) + os.sep, "")) from None
        lines = [*told(u), f"  the picture of it: {page(u, root, korean(root), root / 'out' / f'update-{name}.html').relative_to(root).as_posix()}"]
        if not take:
            return u, [*lines, f"Nothing was changed. To take it: naya update {name}" + (f" --version {now}" if version != newest(there, u.was)[0] else "") + " --take"]
        if u.missing:
            raise FetchError("\n".join([*lines, f"It was not taken: what it does outside has to be allowed first. In naya.toml, for {name}: {may(u)}"]))
        text = with_version(text, name, g["version"], now) if now != g["version"] else text
        fetch.put(root, f, aside, [n for n in f.table if n in touched], [n for n in was if n not in f.table])
        toml.write_bytes(text.encode())
        return u, [*lines, f"{name} {now} is taken. Commit naya.toml, {lock.FILE} and {lock.FOLDER}/" + (", when the program fits it" if u.broken else "")]
    finally:
        f.close()


def main(argv):
    given, rest, take = {}, [], False
    words = iter(argv)
    for a in words:
        if a == "--version":
            given["version"] = next(words, "")
        elif a == "--take":
            take = True
        else:
            rest.append(a)
    if len(rest) > 1 or [a for a in rest if a.startswith("-")] or "" in given.values() or (given or take) and not rest:
        print(USAGE, file=sys.stderr)
        return 1
    root = Path.cwd()
    try:
        if not (root / "naya.toml").is_file():
            raise FetchError("there is no naya.toml here")
        if (v := given.get("version")) and not project.VERSION.fullmatch(v):
            raise FetchError(f'a version has three numbers, as in "0.1.0", not "{v}"')
        for line in update(root, rest[0], v, take)[1] if rest else listed(root):
            print(line)
    except (FetchError, lock.LockError, project.ProjectError, packages.ShelfError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0
