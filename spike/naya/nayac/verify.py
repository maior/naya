"""verify: build, run `cargo build`, and attribute every rustc error to the decisions that produced the code.

    python3 naya.py verify FILE.naya --out DIR   -> DIR/rustc_check.json, exit 0 (ok) / 2 (rustc errors)

Attribution, most specific first:
  line       the error's primary line is one of a decision's `rust_lines` (secondary/note decisions are added)
  secondary  only a secondary or note span line is (e.g. E0308's "expected because of return type" label,
             E0502's "immutable borrow occurs here", the note "function defined here")
  use        neither line matches, but the primary span is a use of a variable that a decision bound (its `uses`)
  `decisions` lists all of them, closest to rustc's columns first; `best` = the closest on the primary line
  (or, without one, on the secondary lines).
  fn         the primary line lies inside a fn: all decisions of that fn (a weak link, not a diagnosis)
  None       unattributed (e.g. inside a struct, or a fn without decisions still records `fn`)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

from . import agent, cage, crates, faults, trial, vfs
from .driver import build, speak
from .lensmodel import uses_files


def parse_cargo_messages(text):
    """Error-level rustc messages (with a span in src/main.rs) from `cargo build --message-format=json`."""
    out = []
    for raw in text.splitlines():
        try:
            m = json.loads(raw)
        except ValueError:
            continue
        if m.get("reason") != "compiler-message":
            continue
        msg = m["message"]
        # a span inside a macro (format!, vec!) is followed through its expansion to the call site in main.rs
        spans = [(s.get("is_primary"), _in_main(s)) for s in msg.get("spans", [])]
        spans = [(prim, s) for prim, s in spans if s is not None]
        # notes and help ("function defined here", "consider changing this to be mutable") point at causes too,
        # but less directly than the main diagnostic's labels: kept apart (Track H2)
        notes = [x for c in msg.get("children", []) for x in map(_in_main, c.get("spans", [])) if x is not None]
        if msg.get("level") == "error" and not any(prim for prim, _ in spans) and (at := _in_adapter(msg)):  # X1
            out.append({"code": (msg.get("code") or {}).get("code"), "message": msg["message"], "adapter": at[0], "line": at[1]})
            continue
        if msg.get("level") != "error" or not spans:
            continue
        primary = next((s for prim, s in spans if prim), spans[0][1])
        secondary = [s for _, s in spans if s is not primary]
        e = {"code": (msg.get("code") or {}).get("code"), "message": msg["message"],
             "line": primary["line_start"],
             "secondary_lines": sorted({s["line_start"] for s in secondary} - {primary["line_start"]})}
        e["note_lines"] = sorted({s["line_start"] for s in notes} - {primary["line_start"]})
        if "column_start" in primary:
            e["primary_span"] = _cols(primary)
            e["secondary_spans"] = [_cols(s) for s in secondary if "column_start" in s]
            e["note_spans"] = [_cols(s) for s in notes if "column_start" in s]
        out.append(e)
    return out


def _in_adapter(msg):
    """(file, line) when the main span is in an adapter file of the generated project (a library's own files are absolute)."""
    for s in msg.get("spans", []):
        while s is not None:
            m = re.fullmatch(r"src/((?:\w+/)?\w+\.rs)", s.get("file_name", "").replace("\\", "/"))
            if m and s.get("is_primary", True):
                return m[1], s["line_start"]
            s = (s.get("expansion") or {}).get("span")
    return None


def _const(lines, n):
    """Index of the `const _` line that line n (from 1) belongs to: rustfmt breaks a long one."""
    return next(k for k in range(n - 1, -1, -1) if lines[k].startswith("const _"))


def _fn_line(text, name):
    m = re.search(rf"^[ \t]*(?:pub(?:\([^)]*\))? +)?fn +{re.escape(name)}\b", text, re.MULTILINE)
    return f":{text.count(chr(10), 0, m.start()) + 1}" if m else ""


def explain_externs(errors, lens, src):
    """X1: a mistake in an adapter file, or one that does not fit its declaration, is no decision's fault. Says where to look."""
    rust = (src / "main.rs").read_text(encoding="utf-8")
    lines, broken = rust.split("\n"), False
    named = {x.get("rust_file", x["adapter"]): x["adapter"] for x in lens["symbols"] if x["kind"] == "extern_fn"}
    for e in errors:
        if "adapter" in e:
            e.update(decisions=[], best=[], match="extern", fn=None, rules=[], where=f"{named.get(e['adapter'], e['adapter'])}:{e['line']}")
        elif any(r.startswith("rule:extern.signature") for r in e["rules"]):
            broken = True
            m = re.search(r"const _: *(fn\(.*?) *= *crate::((?:\w+::)+)((?:r#)?\w+);", " ".join(ln.strip() for ln in lines[_const(lines, e["line"]):]))
            file = "/".join(m[2].split("::")[:-1]) + ".rs"
            x = next(x for x in lens["symbols"] if x["kind"] == "extern_fn" and (x.get("rust_file", x["adapter"]), x["rust_name"]) == (file, m[3]))
            here = dict(re.findall(r"^    pub\(crate\) use crate::(\w+) as (\w+);", rust, re.MULTILINE)) if "rust_file" in x else {}
            shape = re.sub(r"\w+", lambda w, here=here: here.get(w[0], w[0]), m[1])  # the types as that file calls them
            e.update(decisions=[], best=[], match="extern",
                     where=x["adapter"] + _fn_line((src / file).read_text(encoding="utf-8"), m[3]),
                     message=f"{x['naya_file']}:{x['naya_span']['start'][0]} declares {x['name']}, so this file needs `pub {m[3]}: {shape}` ({e['message']})")
    # where a declaration and its adapter differ, the calls fail too: tell the cause, and the rest once that is mended
    return [e for e in errors if e["match"] == "extern"] if broken else errors


def _cols(span):
    return {"line": span["line_start"], "start": span["column_start"], "end": span["column_end"]}


def _in_main(span):
    while span is not None and not span.get("file_name", "").replace("\\", "/").endswith("src/main.rs"):
        span = (span.get("expansion") or {}).get("span")
    return span


def attribute(errors, lens):
    """Add `decisions`, `match` and `fn` to every error (see module docstring)."""
    decisions = lens.get("decisions", [])
    fns = [(s["name"], s["rust_span"]["start_line"], s["rust_span"]["end_line"])
           for s in lens.get("symbols", []) if s["kind"] == "fn"]

    def ranked(line, span=None):
        """Decisions on a line, closest to the span's columns first; and the closest ones (`best`).
        Columns rank, they never drop: the line itself is rustc's evidence."""
        found = [d for d in decisions if line in d["rust_lines"]]

        def dist(d):
            cs = [c for c in d.get("rust_cols", []) if c["line"] == line]
            if span is None or not cs:
                return 10 ** 6
            return min(0 if c["start"] < span["end"] and span["start"] < c["end"]
                       else min(abs(c["start"] - span["end"]), abs(span["start"] - c["end"])) for c in cs)
        def continuation(d):
            """The line is only a continuation of a construct rustfmt split (a collect chain around a closure):
            J1 claims it so nothing there is unattributed, but any decision written on the line itself ranks first."""
            cs = [c for c in d.get("rust_cols", []) if c["line"] == line]
            return bool(cs) and all(c.get("continuation") for c in cs)
        keys = {id(d): (continuation(d), dist(d)) for d in found}  # before sorting: list.sort empties `found` meanwhile
        found.sort(key=lambda d: keys[id(d)])
        best = [d["id"] for d in found if keys[id(d)] == keys[id(found[0])]] if found else []
        return [d["id"] for d in found], best

    out = []
    for e in errors:
        fn = next((name for name, a, b in fns if a <= e["line"] <= b), None)
        prim, best = ranked(e["line"], e.get("primary_span"))
        spans = e.get("secondary_spans")
        secs = [ranked(x["line"], x) for x in spans] if spans is not None else \
            [ranked(ln) for ln in e.get("secondary_lines", [])]
        sec = [i for ids, _ in secs for i in ids]
        nspans = e.get("note_spans")
        nts = [ranked(x["line"], x) for x in nspans] if nspans is not None else \
            [ranked(ln) for ln in e.get("note_lines", [])]
        note = [i for ids, _ in nts for i in ids]
        # Track H2: the primary span is a use of a variable (or the method right after it: `xs.push`, E0599 names
        # `push` and the dot is at u.end) -> the decision that bound the variable. Ranks below the primary line,
        # above the secondary notes: rustc's main span is on the use, the note only names the other side.
        ps = e.get("primary_span")
        use = [d["id"] for d in decisions if ps and any(
            u["line"] == ps["line"] and (u["start"] < ps["end"] and ps["start"] < u["end"] or ps["start"] == u["end"] + 1)
            for u in d.get("uses", []))]
        # rank: primary line > labels of the main diagnostic > a use on the primary span > notes > fn
        ids = list(dict.fromkeys(prim + sec + use + note))
        match = "line" if prim else "secondary" if sec else "use" if use else "secondary" if note else None
        if not prim:
            best = (list(dict.fromkeys(i for _, b in secs for i in b)) if sec else list(use) if use
                    else list(dict.fromkeys(i for _, b in nts for i in b)))
        # Track J1: the fixed rules whose code is on the primary line; they name the rule when no decision does
        rule_ids = [r["id"] for r in lens.get("rules", []) if any(
            c["line"] == e["line"] and (ps is None or c["start"] < ps["end"] and ps["start"] < c["end"])
            for c in r.get("rust_cols", []))]
        if not ids and rule_ids:
            match = "rule"
        elif not ids and fn is not None:
            ids, match, best = [d["id"] for d in decisions if d["fn"] == fn], "fn", []
        out.append({**e, "decisions": ids, "best": best, "match": match, "fn": fn, "rules": rule_ids})
    return out


def check_build(out, ran=None, start=None):
    """Run cargo on an already generated DIR/build and write DIR/rustc_check.json. ran() -> what `judged` returns, for a
    caller that runs the program itself."""
    out = Path(out)
    cargo = shutil.which("cargo")
    if cargo is None:
        raise RuntimeError("cargo not found on PATH (see README: Rust toolchain environment)")
    p = subprocess.run([cargo, "build", "--quiet", *crates.flags(out / "build"), "--message-format=json"], cwd=out / "build",
                       capture_output=True, encoding="utf-8", errors="replace", env=dict(os.environ))
    crates.keep(out / "build")
    lens = json.loads((out / "lens.json").read_text(encoding="utf-8"))
    found = parse_cargo_messages(p.stdout)
    errors = attribute([e for e in found if "adapter" not in e], lens) + [e for e in found if "adapter" in e]
    if any(s["kind"] == "extern_fn" for s in lens.get("symbols", [])):
        errors = explain_externs(errors, lens, out / "build/src")
    check = {"ok": p.returncode == 0 and not errors, "errors": errors}
    if p.returncode != 0 and not errors:  # cargo failed without a rustc error we could read
        check["cargo_stderr"] = p.stderr[-2000:]
    if lens.get("tests"):
        exe = next((m["executable"] for ln in reversed(p.stdout.splitlines()) if ln.startswith("{") and (m := json.loads(ln)).get("executable")), None)
        reaches_out = any(s["kind"] == "extern_fn" for s in lens.get("symbols", [])) or uses_files(lens)
        check["run"] = run_tests(cargo, out, lens["tests"], built=check["ok"], caged=exe if reaches_out else None, start=start) if ran is None or not check["ok"] else ran()
        check["ok"] = check["ok"] and all(t["pass"] for t in check["run"]["tests"])
    (out / "rustc_check.json").write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return check


def run_tests(cargo, out, tests, built, caged=None, start=None):
    """Run the program once; stdout test k passes when stdout line k equals its expectation, an exit test when
    the exit code is the one it names. Nothing is typed in: a program that asks is told that nothing more comes. caged: the built program when it uses external Rust code or files; it runs isolated, on a copy of the start files."""
    if not built:
        return {"exit": None, "tests": [{"id": t["id"], "expect": t["expect"], "actual": None, "pass": None}
                                        for t in tests]}
    if caged:
        with cage.Run(start=start) as r:
            p = subprocess.run([*r.prefix, caged], cwd=r.folder, capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", env=r.env, timeout=60)
        return {**judged(tests, p.stdout, p.returncode), "isolated": r.isolated}
    p = subprocess.run([cargo, "run", "--quiet", *crates.flags(out / "build")], cwd=out / "build", capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                       env=dict(os.environ), timeout=60)
    got, at = judged(tests, p.stdout, p.returncode), p.stderr.find("[!_!]")
    return {**got, "said": p.stderr[at:].rstrip()} if at >= 0 else got


def judged(tests, stdout, code):
    got = stdout.split("\n")
    res = []
    for t in tests:
        if t.get("exit") is not None:  # an exit-code test
            actual = f"exit {code}"
        else:
            actual = got[t["order"] - 1] if t["order"] <= len(got) else None
        res.append({"id": t["id"], "expect": t["expect"], "actual": actual, "pass": actual == t["expect"]})
    return {"exit": code, "tests": res}


def verify(path, out, ran=None):
    """ran: see check_build. A program with files or time is judged on the build that stays in its folder and has a known clock."""
    start = vfs.start_files(path)
    r, outdir = build(path, out, alone=True)
    speak(r, outdir)

    def tried():
        exe = trial.native(r, path, outdir / "trial", outdir / "build/target")
        return run_tests(None, outdir, r.lens["tests"], built=True, caged=exe.resolve(), start=start)
    check = check_build(outdir, tried if ran is None and trial.special(r.program) else ran, start)
    if r.program.agents and check["ok"]:
        exe = trial.native(r, path, outdir / "trial", outdir / "build/target").resolve()
        got = agent.play(r, exe, 10, start)
        if 0 < got.jobs < 100:
            got = agent.play(r, exe, min(200, 10 * 100 // got.jobs + 1), start)
        check["agents"] = {"told": got.told(), **asdict(got)}
        check["ok"] = not got.breaches and not got.differences
        (outdir / "rustc_check.json").write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if check["ok"] and (got := faults.tried(r.program, start)):
        check |= {"faults": got, "ok": not got["wrong"]}
        (outdir / "rustc_check.json").write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return check, outdir
