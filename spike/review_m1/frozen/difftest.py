"""Track J2: differential testing. Each program runs twice: as the Rust that naya generates (built with rustc) and
in the reference interpreter (nayac/interp.py), on the same arguments and stdin. Any difference in stdout, exit
code or error text is reported with the first line where the two part.

    python3 difftest.py --out DIR FILE.naya ...     -> DIR/report.json, DIR/summary.txt

A program that reads stdin or args gets the input sets below (crossed); one that reads neither runs once.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from nayac import compile_source
from nayac.errors import NayaError
from nayac.interp import CRASH, TIMEOUT, Outcome, run_program
from nayac.nodes import Call, walk_exprs

# inputs chosen to reach the edges: signs, spaces, blank lines, overflow, CRLF, non-ASCII, a missing comma
STDINS = ["A b a\nB a c\nthe The a\n",
          "3\n1\n2\n10\n",
          " 7 \n+5\n-3\nabc\n\n9999999999999999999\n-9223372036854775808\n",
          "kim,42\nlee,abc\npark\nchoi,-1\nhan,151\n",
          "x\r\ny\r\n한글 단어 한글\n",
          ""]
ARGSETS = [(), ("2",), ("0",), ("-1",), ("x",)]
FUEL = 5_000_000
END = "<end of output>"


def cases_for(prog):
    """(args, stdin) pairs to run prog on: only what it can read is varied."""
    called = {e.name for f in prog.fns for e in walk_exprs(f.body) if isinstance(e, Call)}
    user = {f.name for f in prog.fns}
    stdins = STDINS if "readLines" in called and "readLines" not in user else [""]
    argsets = ARGSETS if "args" in called and "args" not in user else [()]
    return [(a, s) for a in argsets for s in stdins]


def detail_of(code, stderr):
    """What a run said when it stopped: the panic message, or main's `Error: ...` report."""
    if code == 101:
        m = re.search(r"panicked at [^\n]*:\n([^\n]*)", stderr)
        if m:
            return m.group(1)
        lines = [ln for ln in stderr.splitlines() if ln.strip()]
        return lines[-1] if lines else ""
    if code == 0:
        return ""
    return stderr.strip()


def _lines(s):
    out = s.split("\n")
    return out[:-1] if out and out[-1] == "" else out


def compare(rust, mine):
    """None when both runs agree; else the kind of difference (exit > stdout > detail) and where it shows."""
    a, b = _lines(rust.stdout), _lines(mine.stdout)
    k = next((i for i in range(max(len(a), len(b))) if (a[i] if i < len(a) else END) != (b[i] if i < len(b) else END)),
             None)
    where = {} if k is None else {"line": k + 1}
    if rust.code != mine.code:
        return {"kind": "exit", "rust": f"{rust.code} {rust.detail}".strip(), "interp": f"{mine.code} {mine.detail}".strip(),
                **where}
    if k is not None:
        return {"kind": "stdout", "line": k + 1, "rust": a[k] if k < len(a) else END, "interp": b[k] if k < len(b) else END}
    if rust.detail != mine.detail:
        return {"kind": "detail", "rust": rust.detail, "interp": mine.detail}
    return None


def build_rust(rust, workdir):
    """rustc on the generated main.rs, overflow checks on (as naya's Cargo.toml sets for every profile)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "main.rs").write_text(rust, encoding="utf-8")
    exe = workdir / "prog"
    # -A warnings: only errors come back (deny-level lints still are errors), so a long warning list cannot hide them
    p = subprocess.run(["rustc", "--edition", "2021", "-C", "overflow-checks=on", "-C", "debuginfo=0", "-A", "warnings",
                        "-o", str(exe),
                        str(workdir / "main.rs")], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-2000:])
    return exe


def run_binary(exe, args, stdin, timeout=20):
    try:
        p = subprocess.run([str(exe), *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as t:
        out = t.stdout.decode() if isinstance(t.stdout, bytes) else (t.stdout or "")
        return Outcome(out, TIMEOUT, "timeout")
    if p.returncode < 0:  # killed by a signal (a stack overflow aborts)
        return Outcome(p.stdout, CRASH, f"signal {-p.returncode}")
    return Outcome(p.stdout, p.returncode, detail_of(p.returncode, p.stderr))


def interpret(prog, args, stdin):
    try:
        return run_program(prog, args=args, stdin=stdin, fuel=FUEL)
    except (AssertionError, TypeError, KeyError, AttributeError) as e:  # a construct it does not know: report it
        return Outcome("", CRASH, f"interpreter: {type(e).__name__}: {e}")


def diff_program(path, workdir):
    """Records for every input case of one program: both outcomes and their difference (None = agree)."""
    r = compile_source(Path(path).read_text(encoding="utf-8"), str(path))
    exe = build_rust(r.rust, workdir)
    recs = []
    for args, stdin in cases_for(r.program):
        rust, mine = run_binary(exe, args, stdin), interpret(r.program, args, stdin)
        recs.append({"program": str(path), "args": list(args), "stdin": stdin, "rust": asdict(rust),
                     "interp": asdict(mine), "diff": compare(rust, mine)})
    return recs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(os.environ.get("CARGO_TARGET_DIR") or out) / "difftest"
    recs, skipped, rows = [], [], []
    for i, f in enumerate(a.files):
        try:
            got = diff_program(f, work / f"{i:02d}_{Path(f).stem}")
        except (NayaError, RuntimeError) as e:
            skipped.append({"program": f, "reason": str(e)[:500]})
            rows.append(f"{f[-48:]:48} skipped: {str(e).splitlines()[0][:60]}")
            continue
        recs += got
        bad = [r for r in got if r["diff"]]
        rows.append(f"{f[-48:]:48} {len(got):5} {len(got) - len(bad):6} {len(bad):7}")
    bad = [r for r in recs if r["diff"]]
    table = [f"{'program':48} {'cases':>5} {'agree':>6} {'differ':>7}", *rows,
             f"{'(all)':48} {len(recs):5} {len(recs) - len(bad):6} {len(bad):7}"]
    for r in bad:
        d = r["diff"]
        table.append(f"- {r['program']} args={r['args']} stdin={r['stdin']!r}: {d['kind']}"
                     + (f" line {d['line']}" if "line" in d else "") + f": rust {d['rust']!r} | interp {d['interp']!r}")
    text = "\n".join(table)
    (out / "report.json").write_text(json.dumps({"records": recs, "skipped": skipped}, ensure_ascii=False, indent=1)
                                     + "\n", encoding="utf-8")
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    shutil.rmtree(work, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
