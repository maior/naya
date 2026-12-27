"""Track J2: differential testing. Each program runs twice: as the Rust that naya generates (built with rustc) and
in the reference interpreter (nayac/interp.py), on the same arguments and stdin. Any difference in stdout, exit
code or error text is reported with the first line where the two part.

    python3 difftest.py --out DIR FILE.naya ...     -> DIR/report.json, DIR/summary.txt

What external Rust functions return (Track X1) is recorded in the native run and given to the interpreter, which must
ask for the same calls with the same arguments: the library itself is not checked, only what the program does with it.

A program that reads stdin or args gets the input sets below (crossed); one that reads neither runs once.
"""
from __future__ import annotations

import argparse
import errno
import itertools
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

from nayac import agent, ask, cage, compile_source, together, trial, vfs, web
from nayac.clock import START
from nayac.errors import NayaError
from nayac.interp import CRASH, DIVERGED, TIMEOUT, Interp, Outcome, run_program, told
from nayac.nodes import Call, walk_exprs
from nayac.record import ExternError  # noqa: F401 (its callers get it from here)
from nayac.replay import split
from nayac.stdlib import FILES
from nayac.trial import build_rust, native  # noqa: F401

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


def cases_for(prog, stdins=None, argsets=None):
    """(args, stdin) pairs to run prog on: only what it can read is varied."""
    called = {e.name for f in prog.fns for e in walk_exprs(f.body) if isinstance(e, Call)}
    user = {f.name for f in prog.fns}
    stdins = (STDINS if stdins is None else stdins) if {"readLines", "readLine"} & called - user else [""]
    argsets = (ARGSETS if argsets is None else argsets) if "args" in called and "args" not in user else [()]
    return [(a, s) for a in argsets for s in stdins]


def detail_of(code, stderr):
    """What a run said when it stopped: the panic message, or main's `Error: ...` report."""
    if code == 101:
        stops = re.findall(r"panicked at [^\n]*:\n([^\n]*)", stderr)
        if stops:
            return stops[-1]  # a server answers 500 for those before and goes on: the last one ended the program
        lines = [ln for ln in stderr.splitlines() if ln.strip()]
        return lines[-1] if lines else ""
    if code == 0:
        return ""
    return stderr.strip()


def _lines(s):
    out = s.split("\n")
    return out[:-1] if out and out[-1] == "" else out


def compare(rust, mine):
    """None when both runs agree; else the kind of difference (extern > exit > overlap > stdout > detail > sent > files) and where it shows.
    overlap: a request that was in with others got another answer than the same requests get one at a time (web.py)."""
    if mine.code == DIVERGED:
        k, was, asked = mine.call
        return {"kind": "extern", "call": k, "rust": was, "interp": asked}
    a, b = _lines(rust.stdout), _lines(mine.stdout)
    k = next((i for i in range(max(len(a), len(b))) if (a[i] if i < len(a) else END) != (b[i] if i < len(b) else END)),
             None)
    where = {} if k is None else {"line": k + 1}
    if rust.code != mine.code:
        return {"kind": "exit", "rust": f"{rust.code} {rust.detail}".strip(), "interp": f"{mine.code} {mine.detail}".strip(),
                **where}
    if rust.alone:
        return rust.alone
    if rust.took and (got := web.unlike(rust.took, mine.took or [], mine.given)):
        return {"kind": "overlap", "request": got[0], "against": "the interpreter, which works the requests out one at a time", "rust": got[1], "interp": got[2]}
    if k is not None:
        return {"kind": "stdout", "line": k + 1, "rust": a[k] if k < len(a) else END, "interp": b[k] if k < len(b) else END}
    if rust.detail != mine.detail:
        return {"kind": "detail", "rust": rust.detail, "interp": mine.detail}
    if rust.sent is not None and mine.sent is not None and rust.code != TIMEOUT:
        a, b = rust.sent, [s["request"] for s in mine.sent]
        if k := next((k for k in range(max(len(a), len(b))) if a[k:k + 1] != b[k:k + 1]), 0) + 1 if a != b else 0:
            return {"kind": "sent", "request": k, "rust": "".join(a[k - 1:k]) or "(no request)", "interp": "".join(b[k - 1:k]) or "(no request)"}
    if rust.files is not None and mine.files is not None and rust.code != TIMEOUT:  # cut off: anywhere in its work
        # what a library keeps (a database) is its own: only the files that the program itself asked for are worked out twice
        for name in sorted(rust.files.keys() | mine.files.keys() if mine.asked is None else mine.asked):
            a, b = (o.files.get(name, "(no such file)") for o in (rust, mine))
            if a != b:
                return {"kind": "files", "file": name, **{k: _content(v, a, b) for k, v in (("rust", a), ("interp", b))}}
    return None


def _content(v, a, b):
    """The part of a file's text where the two differ."""
    if not isinstance(v, bytes):
        return v or "(a folder)"
    k = len(os.path.commonprefix([a, b])) if isinstance(a, bytes) and isinstance(b, bytes) else 0
    at = max(0, k - 40)
    return ("…" if at else "") + v[at:at + 200].decode("utf-8", "replace")


def run_binary(exe, args, stdin, timeout=20, env=None, prefix=(), folder=None):
    def text(b):  # as it is: text=True would turn a \r that the program printed into \n
        return (b or b"").decode("utf-8", "replace")
    try:
        for left in range(100, -1, -1):
            try:
                p = subprocess.run([*prefix, str(Path(exe).resolve()), *args], input=stdin.encode(), capture_output=True, timeout=timeout, env=env, cwd=folder)
                break
            except OSError as e:  # Linux: a child that another thread just started still holds the fresh copy of the program open
                if e.errno != errno.ETXTBSY or not left:
                    raise
                time.sleep(0.05)
    except subprocess.TimeoutExpired as t:
        return Outcome(text(t.stdout), TIMEOUT, "timeout")
    if p.returncode < 0:  # killed by a signal (a stack overflow aborts)
        return Outcome(text(p.stdout), CRASH, f"signal {-p.returncode}")
    return Outcome(text(p.stdout), p.returncode, detail_of(p.returncode, text(p.stderr)))


def run_recorded(exe, args, stdin, timeout=20, start=None, clock=START, order=None, said=None):
    """(what the program did, the external calls it made), in a folder of its own and isolated: see nayac/replay.py, cage.py.
    What requests did that were in at once comes in the order of their turns. order: work them out one at a time, in these turns. said: a file with what a bad AI says (agent.play)."""
    key = secrets.token_hex(8)
    told = {web.ORDER: ";".join(",".join(map(str, order.get(g, ()))) for g in range(max(order) + 1))} if order else {} if order is None else {web.ORDER: ""}
    with cage.Run({**os.environ, "NAYA_RECORD": key, "NAYA_CLOCK": str(clock), **told, **({agent.SAID: said} if said else {})}, start) as r:
        o = run_binary(exe, args, stdin, timeout, r.env, r.prefix, r.folder)
        left, sent, took = vfs.left_in(r.folder), ask.noted(r.sent), web.noted(r.took)
    out, calls = split(o.stdout, key)
    return Outcome(out, o.code, o.detail, files=left, sent=[s for _, s in web.in_turn(sent, took)], took=took), [c for _, c in web.in_turn([(c.get("at"), c) for c in calls], took)]


def at_once(rust, diff):
    """What is said of the requests that a run had in at once: how many, what got another answer than alone, why nobody can tell."""
    return {"at_once": {"requests": len(rust.took), "differ": [diff["request"]] if diff and diff["kind"] == "overlap" else [], "unsure": [rust.unsure] if rust.unsure else []}} if rust.took or rust.alone or rust.unsure else {}


def one_at_a_time(prog, rust, calls, again):
    """X4: a library may remember what no file shows, so what it answered is no proof that its requests may overlap. The same
    requests one at a time, in the order of their turns, must get the same answers, and so must the items of a parallelMap. again() is such a run.
    -> (the difference, or None; why nothing can be said, or None)."""
    then, then_calls = again()
    if got := web.unlike(rust.took, then.took, prog.calls):
        if web.unlike(then.took, again()[0].took, prog.calls):
            return None, VARIES.format("requests")
        return {"kind": "overlap", "request": got[0], "against": "the same program with the requests one at a time, in the same order", "rust": got[1], "interp": got[2]}, None
    if got := items_unlike(calls, then_calls):
        if items_unlike(then_calls, again()[1]):
            return None, VARIES.format("items")
        return {"kind": "overlap", "request": together.NAME, "against": "the same program with the items one at a time, in the same order", "rust": got[0], "interp": got[1]}, None
    return None, None


VARIES = "a library answers the same {} differently each time, so whether they may overlap could not be checked"


def items_unlike(a, b):
    """The first call of a library in a parallelMap that got another answer in the second run, as (the one, the other), or None."""
    a, b = ([c for c in calls if len(c.get("at") or ()) == 4] for calls in (a, b))
    for x, y in itertools.zip_longest(a, b, fillvalue={}):
        one, other = ({k: c.get(k) for k in ("fn", "args", "ret", "err")} for c in (x, y))
        if one != other:
            return tuple(f"{c['fn']}({json.dumps(c['args'], ensure_ascii=False)[1:-1]}) gave {json.dumps(c['ret'] if c['err'] is None else c['err'], ensure_ascii=False)}" if c["fn"] else "(no call)" for c in (one, other))
    return None


def run_both(prog, exe, args, stdin, start=None, clock=None):
    """(native outcome, interpreter outcome, recorded external calls) of one run; exe is from native(), start
    is what its folder holds at first (vfs.start_files), clock the time at which it starts."""
    files, clock = trial.calls(prog, FILES), START if clock is None else clock
    if not prog.externs and not files and not ask.asks(prog) and not prog.agents and not any(c[3] for c in prog.calls):
        return run_binary(exe, args, stdin, env={**os.environ, "NAYA_CLOCK": str(clock)}), interpret(prog, args, stdin, None, None, None, clock), []
    rust, calls = run_recorded(exe, args, stdin, start=start, clock=clock)
    mine = interpret(prog, args, stdin, calls, rust, start, clock, web.turns(rust.took))
    if prog.externs and (rust.took or any(len(c.get("at") or ()) == 4 for c in calls)):
        rust.alone, rust.unsure = one_at_a_time(prog, rust, calls, lambda: run_recorded(exe, args, stdin, start=start, clock=clock, order=web.turns(rust.took or [])))
    if any("changed" in c for c in calls):
        mine.files = None  # stopped for a broken `reads only`: the file it names is why, not a second finding
    if not files:
        rust.files = mine.files = None  # what a library alone does to files is not the program's doing
    return rust, mine, calls


def interpret(prog, args, stdin, calls=None, ended=None, start=None, clock=None, order=None, kind=Interp):
    try:
        return run_program(prog, args=args, stdin=stdin, fuel=FUEL, calls=calls, ended=ended, start=start, clock=clock, order=order, kind=kind)
    except (AssertionError, TypeError, KeyError, AttributeError) as e:  # a construct it does not know: report it
        return Outcome("", CRASH, f"interpreter: {type(e).__name__}: {e}")


def _told(o):
    return {k: v for k, v in asdict(o).items() if k not in ("call", "files", "asked", "sent", "served", "took", "given", "alone", "unsure")}  # the difference tells about them


def diff_program(path, workdir, target=None, **inputs):
    """Records for every input case of one program: both outcomes and their difference (None = agree)."""
    r = compile_source(Path(path).read_text(encoding="utf-8"), str(path))
    start = vfs.start_files(path)
    exe = native(r, path, workdir, target)
    recs = []
    for args, stdin in cases_for(r.program, **inputs):
        rust, mine, calls = run_both(r.program, exe, args, stdin, start)
        recs.append({"program": str(path), "args": list(args), "stdin": stdin, "rust": _told(rust),
                     "interp": _told(mine), "diff": (d := compare(rust, mine)), **at_once(rust, d), **({"served": mine.served} if mine.served is not None else {}), **({"external": told(r.program, calls), "isolated": cage.works()} if r.program.externs else {})})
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
