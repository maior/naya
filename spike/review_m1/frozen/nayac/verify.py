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
import shutil
import subprocess
from pathlib import Path

from .driver import build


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


def _cols(span):
    return {"line": span["line_start"], "start": span["column_start"], "end": span["column_end"]}


def _in_main(span):
    while span is not None and not span.get("file_name", "").endswith("src/main.rs"):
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


def check_build(out):
    """Run cargo on an already generated DIR/build and write DIR/rustc_check.json."""
    out = Path(out)
    cargo = shutil.which("cargo")
    if cargo is None:
        raise RuntimeError("cargo not found on PATH (see README: Rust toolchain environment)")
    p = subprocess.run([cargo, "build", "--quiet", "--message-format=json"], cwd=out / "build",
                       capture_output=True, text=True, env=dict(os.environ))
    lens = json.loads((out / "lens.json").read_text(encoding="utf-8"))
    errors = attribute(parse_cargo_messages(p.stdout), lens)
    check = {"ok": p.returncode == 0 and not errors, "errors": errors}
    if p.returncode != 0 and not errors:  # cargo failed without a rustc error we could read
        check["cargo_stderr"] = p.stderr[-2000:]
    if lens.get("tests"):
        check["run"] = run_tests(cargo, out, lens["tests"], built=check["ok"])
        check["ok"] = check["ok"] and all(t["pass"] for t in check["run"]["tests"])
    (out / "rustc_check.json").write_text(json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return check


def run_tests(cargo, out, tests, built):
    """Run the program once; stdout test k passes when stdout line k equals its expectation, an exit test when
    the exit code is the one it names."""
    if not built:
        return {"exit": None, "tests": [{"id": t["id"], "expect": t["expect"], "actual": None, "pass": None}
                                        for t in tests]}
    p = subprocess.run([cargo, "run", "--quiet"], cwd=out / "build", capture_output=True, text=True,
                       env=dict(os.environ), timeout=60)
    got = p.stdout.split("\n")
    res = []
    for t in tests:
        if t.get("exit") is not None:  # an exit-code test
            actual = f"exit {p.returncode}"
        else:
            actual = got[t["order"] - 1] if t["order"] <= len(got) else None
        res.append({"id": t["id"], "expect": t["expect"], "actual": actual, "pass": actual == t["expect"]})
    return {"exit": p.returncode, "tests": res}


def verify(path, out):
    _, outdir = build(path, out)
    return check_build(outdir), outdir
