"""Score the review experiment: bugs found, false alarms and time per condition, and go / no-go.

    python3 score.py RESPONSES.csv ... [--judgements JUDGE.csv]

The criterion is the one in docs/naya-lens.html: with Lens 2 or more of the 5 seeded bugs more, or the same number
of bugs in 30% less review time. One person sees each change once, so the 5 bugs are covered in both conditions by a
pair of people (forms 1+2, or 3+4): the numbers are means per pair.

A finding on the seeded bug's line counts as found. One on another line is decided by a person who does not know the
condition: JUDGE.csv has participant,change,found (yes/no).
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

FIELDS = ["participant", "form", "change", "condition", "seconds", "verdict", "line", "note"]
PAIRS = (("1", "2"), ("3", "4"))
PLANNED_PAIRS = 4
MORE_BUGS, LESS_TIME = 2, 0.30


class NeedsJudgement(Exception):
    pass


def load_key():
    return json.loads((Path(__file__).parent / "key" / "answers.json").read_text(encoding="utf-8"))


def expected(key, form):
    """{change: condition} of a form."""
    return {c: cond for block, cond in key["forms"][form] for c in key["sets"][block]}


def check(rows, key):
    """Every participant answered each change of one form once, and each form pair has as many of one as the other."""
    people = {}
    for r in rows:
        p = people.setdefault(r["participant"], {"form": r["form"], "seen": set()})
        if r["change"] in p["seen"]:
            raise ValueError(f"{r['participant']} answered {r['change']} twice")
        p["seen"].add(r["change"])
        if r["form"] != p["form"] or expected(key, r["form"]).get(r["change"]) != r["condition"]:
            raise ValueError(f"{r['participant']} {r['change']}: condition or form does not match form {p['form']}")
        if r["verdict"] not in ("bug", "ok") or float(r["seconds"]) <= 0:
            raise ValueError(f"{r['participant']} {r['change']}: bad verdict or time")
    for name, p in people.items():
        missing = set(expected(key, p["form"])) - p["seen"]
        if missing:
            raise ValueError(f"{name} has no answer for {sorted(missing)}")
    count = {f: sum(p["form"] == f for p in people.values()) for f in key["forms"]}
    if not people or any(count[a] != count[b] for a, b in PAIRS):
        raise ValueError(f"unbalanced: people per form {count}; forms 1 and 2, and 3 and 4, need the same number")
    return len(people) // 2


def on_line(bug, line):
    spans = [bug["lines"], *bug.get("also", [])]
    return line.strip().isdigit() and any(a <= int(line) <= b for a, b in spans)


def score(rows, key, judged=None):
    pairs = check(rows, key)
    judged = judged or {}
    out = {c: {"found": 0, "false_alarms": 0, "seconds": 0.0, "by_bug": {}} for c in ("lens", "plain")}
    open_items = []
    for r in rows:
        o, bug = out[r["condition"]], key["changes"][r["change"]]["bug"]
        o["seconds"] += float(r["seconds"])
        if r["verdict"] != "bug":
            continue
        if bug is None:
            o["false_alarms"] += 1
            continue
        k = (r["participant"], r["change"])
        found = judged[k] if k in judged else True if on_line(bug, r["line"]) else None
        if found is None:
            open_items.append(f"{k[0]} {k[1]} line {r['line'] or '-'}: {r['note']}")
        elif found:
            o["found"] += 1
            o["by_bug"][r["change"]] = o["by_bug"].get(r["change"], 0) + 1
        else:
            o["false_alarms"] += 1  # a wrong finding, though the change has another bug
    if open_items:
        raise NeedsJudgement("\n".join(open_items))
    a, b = out["lens"], out["plain"]
    extra = (a["found"] - b["found"]) / pairs
    saved = 1 - a["seconds"] / b["seconds"]
    why = "bugs" if extra >= MORE_BUGS else "time" if extra >= 0 and saved >= LESS_TIME - 1e-9 else None
    return {**out, "pairs": pairs, "extra_per_pair": extra, "time_saved": saved, "go": why is not None, "why": why}


def read(paths):
    rows = []
    for p in paths:
        with open(p, newline="", encoding="utf-8-sig") as h:
            rows += [r for r in csv.DictReader(h) if r["change"] != "change-00"]
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("responses", nargs="+")
    ap.add_argument("--judgements")
    a = ap.parse_args(argv)
    judged = {(r["participant"], r["change"]): r["found"].strip().lower() == "yes" for r in read([a.judgements])} \
        if a.judgements else {}
    try:
        r = score(read(a.responses), load_key(), judged)
    except NeedsJudgement as e:
        print(f"판정이 필요한 응답 (조건을 모르는 사람이 participant,change,found=yes/no로 적어 주세요):\n{e}")
        return 2
    except ValueError as e:
        print(f"응답을 쓸 수 없음: {e}")
        return 1
    n = r["pairs"]
    for c, name in (("lens", "Lens 있음"), ("plain", "Lens 없음")):
        o = r[c]
        print(f"{name}: 쌍마다 찾은 버그 {o['found'] / n:.2f}/5, 오경보 {o['false_alarms'] / n:.2f}, "
              f"시간 {o['seconds'] / n / 60:.1f}분  버그별 {dict(sorted(o['by_bug'].items()))}")
    print(f"차이: 버그 {r['extra_per_pair']:+.2f}, 시간 {-r['time_saved']:+.0%}")
    reason = {"bugs": f"버그를 {MORE_BUGS}개 이상 더 찾음", "time": "버그 수가 줄지 않고 시간이 30% 이상 줄어듦"}
    print(f"판정: {'GO, ' + reason[r['why']] if r['go'] else 'NO-GO, 두 기준 모두 못 미침'}"
          + (f"  [예비: {n}쌍, 계획은 {PLANNED_PAIRS}쌍]" if n < PLANNED_PAIRS else f"  [{n}쌍]"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
