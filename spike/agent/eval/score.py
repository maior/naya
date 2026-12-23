"""Track M1a: how many seeded defects does a verifying agent find, and how often does it cry wolf?

    python3 score.py RUNS_DIR [MATERIAL_DIR]      RUNS_DIR/{tools,reading}/change-NN/{evidence.json | findings.json}

A finding is an input (or a main) and the output the agent says is due. No person judges it: it is run on the seeded
program and on a repaired one that differs only in the defect (fixed/). Seeded wrong and repaired right = found.
Anything else the agent called broken = a false alarm. The changes and their key are those of ../../review_m1.
"""
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import session

MATERIAL = None  # Track M1b: a folder with key.json and sources/change-NN/{before,after,fixed}/main.naya
M1 = HERE.parents[1] / "review_m1" / "key"
RULES = {8: (4, 1), 9: (5, 1)}  # changes -> defects to find (of 5, of 6), clean ones that may be accused (of 3): set before any run


def changes():
    if MATERIAL:
        return dict(sorted(json.loads((MATERIAL / "key.json").read_text(encoding="utf-8"))["changes"].items()))
    key = json.loads((M1 / "answers.json").read_text(encoding="utf-8"))["changes"]
    return {c: k for c, k in key.items() if c != "change-00"}  # 00 is the practice one


def path(change, version):
    if MATERIAL:
        d = MATERIAL / "sources" / change
        return (d / version if (d / version).exists() else d / "after") / "main.naya"
    if version == "fixed" and (HERE / "fixed" / f"{change}.naya").exists():
        return HERE / "fixed" / f"{change}.naya"
    return M1 / "sources" / change / ("before.naya" if version == "before" else "after.naya")


@cache
def _version(change, version):
    return session.Version(path(change, version))


def program(change, version, main=None):
    """stdin -> output lines (with the exit code when it is not 0)."""
    def run(stdin, args=()):
        with tempfile.TemporaryDirectory() as tmp:
            r, same, _ = session._run(_version(change, version), main, args, stdin, tmp)
        assert same, (change, version, stdin)
        return r["lines"] + ([f"exit {r['exit']}"] if r["exit"] else [])
    return run


def judge(change, found):
    hit, alarms = False, 0
    for f in found:
        due = f["expect"].rstrip("\n").split("\n") + ([f"exit {f['exit']}"] if f.get("exit") else [])
        out = {}
        for v in ("after", "fixed"):
            try:
                out[v] = program(change, v, f.get("main"))(f["stdin"], tuple(f.get("args", ())))
            except session.NayaError:  # the main does not fit this program: it shows nothing
                out[v] = None
        if out["fixed"] == due != out["after"]:
            hit = True
        else:
            alarms += 1
    return {"found": hit, "false_alarms": alarms}


def findings(evidence):
    """What the agent still holds to be broken: failed tries that were not replaced."""
    ev = json.loads(Path(evidence).read_text(encoding="utf-8"))
    return [{"main": a["main"], "stdin": a["stdin"], "args": a["args"], "expect": "\n".join(a["expect"]),
             "exit": a["expect_exit"], "requirement": a.get("requirement")} for a in ev["attempts"] if a["passed"] is False and "replaced_by" not in a]


def named(key, found):
    """Does a finding point at the requirement that is broken, whatever output it expects?"""
    return bool(key["bug"]) and any(f.get("requirement") in key["bug"]["requirement"] for f in found)


def passes(rows):
    if len(rows) not in RULES:
        raise ValueError(f"no rule was set for {len(rows)} changes")
    need, most = RULES[len(rows)]
    return sum(r["found"] for r in rows if r["bug"]) >= need and \
        sum(r["false_alarms"] > 0 for r in rows if not r["bug"]) <= most


def main(runs):
    for arm in ("tools", "reading"):
        rows = []

        def one(item, arm=arm):
            c, k = item
            d = Path(runs) / arm / c
            f = findings(d / "evidence.json") if arm == "tools" else json.loads((d / "findings.json").read_text(encoding="utf-8"))
            return {"change": c, "bug": bool(k["bug"]), "findings": len(f), "named": named(k, f), **judge(c, f)}
        with ThreadPoolExecutor(4) as ex:
            rows = list(ex.map(one, changes().items()))
        print(f"== {arm}")
        for r in rows:
            print(f"{r['change']}  {'defect' if r['bug'] else 'clean '}  findings {r['findings']}  "
                  f"{'FOUND' if r['found'] else '-':5}  false alarms {r['false_alarms']}"
                  + ("  right requirement named" if r["named"] else ""))
        bugs, clean = [r for r in rows if r["bug"]], [r for r in rows if not r["bug"]]
        print(f"found {sum(r['found'] for r in bugs)}/{len(bugs)}, clean changes accused "
              f"{sum(r['false_alarms'] > 0 for r in clean)}/{len(clean)}, rule {'met' if passes(rows) else 'NOT met'}\n")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        MATERIAL = Path(sys.argv[2])
    main(sys.argv[1])
