"""Checks the test material: `python verify.py` (stdlib only; needs Rust, see naya/README.md for the environment).

1. every program compiles with naya and cargo, and its size and layout are as asked
2. for each defect: after prints `wrong` and fixed prints `right` on the trigger; the model of the requirements prints `right`
3. on every input: the correct program (fixed, or after for a clean change) prints what the model prints;
   after agrees with it except on inputs that reach the defect; before agrees with it where the request keeps old behaviour
"""
from __future__ import annotations

import difflib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
from models import MODELS, rows

HERE = Path(__file__).resolve().parent
NAYA = HERE.parent / "naya" / "naya.py"
NEW = {"change-01": {"shrink"}, "change-02": {"settle", "bonus"}, "change-03": {"order"}, "change-04": {"coupon", "credit"},
       "change-05": {"room", "travel"}, "change-07": {"prepay", "exact"}, "change-08": {"rule"}}


def keeps_old(change, text):
    """Does the request promise the old output for this input?"""
    r = rows(text)
    if change == "change-01" and "수수료" in MODELS[change](text):
        return False
    if change == "change-06":  # no two parcels of one customer, day and region
        keys = [tuple(x[1:4]) for x in r]
        return len(set(keys)) == len(keys)
    if change == "change-09":  # nothing left over, nobody a regular yet
        buys = [int(x[3]) for x in r if x[0] == "buy"]
        return all(x[0] != "pay" for x in r) and all(b % 1000 == 0 for b in buys) and sum(buys) < 100000
    return not any(x[0] in NEW[change] for x in r)


def build(job):
    folder, out = job
    env = {**os.environ, "CARGO_TARGET_DIR": str(out / "target")}
    for cmd, cwd in (([sys.executable, str(NAYA), "build", str(folder / "main.naya"), "--out", str(out)], None),
                     (["cargo", "build", "-q"], out / "build")):
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
        if p.returncode:
            return f"{folder.relative_to(HERE)} does not build: {p.stdout}{p.stderr}"
    return out / "target" / "debug" / "main"


def main():
    changes = json.loads((HERE / "key.json").read_text())["changes"]
    inputs = json.loads((HERE / "inputs.json").read_text())
    failures = []

    def check(ok, message):
        if not ok:
            failures.append(message)

    check(sorted(changes) == sorted(MODELS) == sorted(inputs), "key, models and inputs name different changes")
    check(sum(c["bug"] is None for c in changes.values()) == 3, "3 changes should be clean")
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for name, c in changes.items():
            for v in ("before", "after", *(["fixed"] if c["bug"] else [])):
                jobs.append(((name, v), (HERE / "sources" / name / v, Path(tmp) / f"{name}-{v}")))
        with ThreadPoolExecutor(4) as pool:
            exe = dict(zip([k for k, _ in jobs], pool.map(build, [j for _, j in jobs])))
        broken = [e for e in exe.values() if isinstance(e, str)]
        if broken:
            sys.exit("\n".join(broken))

        def run(name, version, text):
            p = subprocess.run([str(exe[name, version])], input=text, capture_output=True, text=True)
            return p.stdout if p.returncode == 0 else f"exit {p.returncode}: {p.stderr}"

        def source(name, version):
            files = sorted((HERE / "sources" / name / version).glob("*.naya"))
            return {f.name: f.read_text().splitlines() for f in files}

        def changed(a, b):
            n = 0
            for f in sorted({*a, *b}):
                d = list(difflib.unified_diff(a.get(f, []), b.get(f, []), n=0, lineterm=""))[2:]
                n += max(sum(x[0] == "+" for x in d), sum(x[0] == "-" for x in d))
            return n

        for name, c in changes.items():
            bug, right = c["bug"], "fixed" if c["bug"] else "after"
            src = {v: source(name, v) for v in ("before", "after", right)}
            size = {v: sum(map(len, s.values())) for v, s in src.items()}
            for v, s in src.items():
                check(2 <= len(s) - 1 <= 4, f"{name}/{v}: {len(s) - 1} modules besides main")
                check(150 <= size[v] <= 300, f"{name}/{v}: {size[v]} lines")
                check(not any("// test" in line for ls in s.values() for line in ls), f"{name}/{v}: has a test comment")
            delta = changed(src["before"], src["after"])
            check(30 <= delta <= 80, f"{name}: {delta} changed lines")
            texts, differ, old = inputs[name], 0, 0
            check(len(set(texts)) >= 6, f"{name}: fewer than 6 inputs")
            if bug:
                repair = changed(src["after"], src["fixed"])
                check(1 <= repair <= 4, f"{name}: the fix changes {repair} lines")
                check(run(name, "after", bug["trigger"]) == bug["wrong"], f"{name}: after does not print `wrong`")
                check(run(name, "fixed", bug["trigger"]) == bug["right"], f"{name}: fixed does not print `right`")
                check(MODELS[name](bug["trigger"]) == bug["right"], f"{name}: the model does not print `right`")
                check(bug["right"] != bug["wrong"], f"{name}: right and wrong are the same")
            for i, text in enumerate(texts):
                want, got = MODELS[name](text), run(name, "after", text)
                check(run(name, right, text) == want, f"{name} input {i}: {right} differs from the model")
                differ += got != want
                if keeps_old(name, text):
                    old += 1
                    check(run(name, "before", text) == want, f"{name} input {i}: old behaviour changed")
            check(old >= 2, f"{name}: only {old} inputs without the new feature")
            check(differ == 0 if not bug else differ <= len(texts) - 2, f"{name}: after is wrong on {differ} inputs")
            print(f"{name}: lines {size['before']} -> {size['after']}, {delta} changed; {len(texts)} inputs, "
                  f"{old} old-behaviour, after differs on {differ}; {bug['kind'] if bug else 'clean'}")
    for f in failures:
        print("FAIL", f)
    print("verify: FAILED" if failures else "verify: ok")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
