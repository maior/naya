"""python3 ab.py make DIR | ask DIR MODEL.. | score DIR      (Rust env needed for make; ask calls the claude command)"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "naya")]
from cases import CASES, INPUT, SAMPLES
from nayac import compile_source
from nayac.interp import run_program
from runrecord import graph, record

GUIDE = (HERE.parents[1] / "agent/guide.md").read_text(encoding="utf-8")
SYSTEM = "You find out why a program stopped. It is written in Naya, a small language described here.\n\n" + GUIDE
ASK = """A program stopped with an error. Exactly one function has a defect; the person's input is legitimate. Find the defect and repair it.
The function where the program stopped is not necessarily the one that is wrong.

Answer with one JSON object and nothing else:
{"function": "name of the defective function", "cause": "one sentence", "evidence": ["one to three passages copied word for word from the material below"],
 "replacement": "the whole repaired function in Naya, from fn to its last brace"}
"""
REPEATS = 3


def span(text, name):
    """Where a function stands: to the brace in the first column, or to the end of its line when it has a short body."""
    m = re.search(rf"^fn {re.escape(name)}\b.*", text, re.MULTILINE)
    return m and (m.start(), text.index("\n}", m.start()) + 2 if m[0].endswith("{") else m.end())


def program(case, defect=True, replacement=None):
    """{file: text} of a case; replacement: (function, its new text)."""
    sample, module, _, right, wrong, *_ = CASES[case]
    texts = {f.name: f.read_text(encoding="utf-8") for f in sorted((SAMPLES / sample).glob("*.naya"))}
    if defect:
        name = f"{module}.naya"
        assert texts[name].count(right) == 1, case
        texts[name] = texts[name].replace(right, wrong)
    if replacement:
        name, new = replacement
        for f, t in texts.items():
            at = span(t, name)
            if at:
                texts[f] = t[:at[0]] + new.strip() + t[at[1]:]
                break
        else:
            raise ValueError(f"no function {name}")
    return texts


def compiled(case, texts):
    entry = f"{CASES[case][0]}.naya"
    with tempfile.TemporaryDirectory() as d:
        for f, t in texts.items():
            (Path(d) / f).write_text(t, encoding="utf-8")
        return compile_source(texts[entry], f"{d}/{entry}", fmt=False)


def outcome(case, texts, data):
    name = INPUT[CASES[case][0]]
    o = run_program(compiled(case, texts).program, args=(name,), start={name: data.encode()}, fuel=3_000_000)
    return o.stdout, o.code, o.detail


def make(out):
    def one(case):
        sample, *_, stops, other = CASES[case]
        d = out / case
        d.mkdir(parents=True)
        texts, name = program(case), INPUT[sample]
        for f, t in texts.items():
            (d / f).write_text(t, encoding="utf-8")
        (d / name).write_text(stops, encoding="utf-8")
        for data in (stops, other):  # the program before the defect does not stop
            assert outcome(case, program(case, defect=False), data)[1] == 0, case
        assert outcome(case, texts, stops)[1] != 0, case
        p = subprocess.run([sys.executable, str(HERE.parents[1] / "naya/naya.py"), "run", f"{sample}.naya", "--out", "out", "--", name], cwd=d, capture_output=True, text=True,
                           env={**os.environ, "CARGO_TARGET_DIR": f"{os.environ['CARGO_TARGET_DIR']}/{case}"})  # programs of one name must not share it
        said = "\n".join(ln for ln in (p.stdout + p.stderr).splitlines() if not ln.startswith("ok: wrote"))
        r = compiled(case, texts)
        a = "\n\n".join([*(f"## {f}\n```\n{t}```" for f, t in texts.items()), f"## The run\n```\n$ naya run {sample}.naya -- {name}\n{said}\n(exit code {p.returncode})\n```"])
        seen, rec = record(r.program, (name,), {name: stops.encode()})
        assert (seen.code != 0) == (p.returncode != 0)
        b = f"{a}\n\n## The record of this run\n```\n{rec}\n```\n\n## The graph of the program\n```\n{graph(r.lens)}\n```"
        (d / "A.txt").write_text(a, encoding="utf-8")
        (d / "B.txt").write_text(b, encoding="utf-8")
        return f"{case}: {said.splitlines()[-1][:110]} | A {len(a)} B {len(b)} letters"
    with ThreadPoolExecutor(4) as ex:
        print("\n".join(ex.map(one, CASES)))


def ask(out, models):
    (out / "empty").mkdir(exist_ok=True)

    def one(job):
        model, case, cond, k = job
        f = out / "answers" / f"{model}-{case}-{cond}-{k}.json"
        if f.exists():
            return
        text = ASK + "\n" + (out / case / f"{cond}.txt").read_text(encoding="utf-8")
        p = subprocess.run(["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--system-prompt", SYSTEM,
                            "--output-format", "json", "--no-session-persistence"], input=text, cwd=out / "empty", capture_output=True, text=True, timeout=400)
        got = json.loads(p.stdout)
        r = next(x for x in (got if isinstance(got, list) else [got]) if x["type"] == "result")
        if r.get("is_error"):
            raise RuntimeError(r.get("result"))
        f.write_text(json.dumps({k: r.get(k) for k in ("result", "total_cost_usd", "duration_ms", "usage")}, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "answers").mkdir(exist_ok=True)
    # A and B side by side in time, so that a slow or busy hour hits both
    jobs = [(m, c, x, k) for k in range(REPEATS) for c in CASES for m in models for x in "AB"]
    with ThreadPoolExecutor(8) as ex:
        failed = [f"{j}: {e}" for j, e in zip(jobs, ex.map(lambda j: _safe(one, j), jobs)) if e]
    print(len(jobs), "asked,", len(failed), "failed", *failed[:5], sep="\n")


def _safe(fn, job):
    try:
        fn(job)
    except Exception as e:  # noqa: BLE001 - told by ask, and asked again on the next run
        return f"{type(e).__name__}: {str(e)[:200]}"


def judge(out, model, case, cond, k):
    got = json.loads((out / "answers" / f"{model}-{case}-{cond}-{k}.json").read_text(encoding="utf-8"))
    row = {"model": model, "case": case, "cond": cond, "k": k, "fixed": False, "fn": False, "invented": 0, "cost": got["total_cost_usd"], "ms": got["duration_ms"], "why": ""}
    m = re.search(r"\{.*\}", got["result"] or "", re.DOTALL)
    try:
        a = json.loads(m[0], strict=False)
        fn, new = a["function"].strip("`() "), a["replacement"]
    except (TypeError, KeyError, AttributeError, json.JSONDecodeError) as e:
        return {**row, "why": f"no usable answer: {type(e).__name__}"}
    material = " ".join((out / case / f"{cond}.txt").read_text(encoding="utf-8").split())
    row["fn"] = fn == CASES[case][2]
    row["invented"] = sum(" ".join(str(q).split()) not in material for q in a.get("evidence", []))
    row["told"] = {"function": fn, "cause": a.get("cause")}
    try:
        texts = program(case, replacement=(fn, new))
        for data in CASES[case][5:]:
            want, have = (outcome(case, t, data) for t in (program(case, defect=False), texts))
            if want != have:
                return {**row, "why": f"other output: {have[2] or 'different lines'}"[:160]}
        row["fixed"] = True
    except Exception as e:  # noqa: BLE001 - a replacement that does not compile
        row["why"] = f"{type(e).__name__}: {str(e)[:140]}"
    return row


def score(out):
    names = sorted(p.stem.rsplit("-", 3) for p in (out / "answers").glob("*.json"))
    rows = [judge(out, *n) for n in names]
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    def rate(key, **by):
        some = [r for r in rows if all(r[k] == v for k, v in by.items())]
        return f"{sum(bool(r[key]) for r in some)}/{len(some)}"
    for m in sorted({r["model"] for r in rows}):
        for x in "AB":
            some = [r for r in rows if r["model"] == m and r["cond"] == x]
            print(f"{m:8} {x}  fixed {rate('fixed', model=m, cond=x):6} function {rate('fn', model=m, cond=x):6} invented {rate('invented', model=m, cond=x):6}"
                  f" cost ${sum(r['cost'] for r in some):.2f}  {sum(r['ms'] for r in some) / len(some) / 1000:.0f} s each")
    print("all      " + "  ".join(f"{x} fixed {rate('fixed', cond=x)}" for x in "AB"))
    n = {c: [sum(r["fixed"] for r in rows if r["case"] == c and r["cond"] == x) for x in "AB"] for c in CASES}
    print("per program (A, B):", n)
    print("better", sum(b > a for a, b in n.values()), "worse", sum(b < a for a, b in n.values()))


if __name__ == "__main__":
    cmd, out = sys.argv[1], Path(sys.argv[2]).resolve()
    if cmd == "make":
        make(out)
    elif cmd == "ask":
        ask(out, sys.argv[3:])
    else:
        score(out)
