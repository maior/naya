"""Dry check of the whole experiment: run every program, rebuild every packet, look for leaks.

    python3 verify.py        needs rustc on PATH; exit 0 only when everything holds

1. Each seeded bug: `before` gives the right answer on the bug's input, `after` builds, runs and gives the recorded
   wrong one. Rust binary and reference interpreter agree on every run.
2. Shared cases: before and after are both right, so the listed bug is not visible there; clean changes are also
   compared with a separate Python reference on random inputs.
3. packets/ is byte-identical to a fresh build, and no page holds anything from the key but title, request, assume.
"""
from __future__ import annotations

import json
import random
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "frozen"))
import difftest
import naya

import build

KEY = build.KEY


class Program:
    def __init__(self, change, version, tmp):
        self.name = f"{change}/{version}"
        r = naya.compile_source(build.source(change, version), f"{change}.naya")
        self.prog, self.exe = r.program, difftest.build_rust(r.rust, Path(tmp) / change / version)

    def __call__(self, stdin):
        rust, mine = difftest.run_binary(self.exe, [], stdin), difftest.interpret(self.prog, [], stdin)
        assert difftest.compare(rust, mine) is None, (self.name, stdin, rust, mine)
        assert rust.code == 0, (self.name, stdin, rust)
        return rust.stdout


# ---- references for the clean changes, written from the requirements and not from the Naya code
def ref_02(rows):
    days = [d for _, d in rows]
    out = [f"평균 {sum(days) / len(days) if days else 0.0!r}"]
    return "\n".join(out + [f"우수 {n}" for n, d in rows if d >= 20] + [f"최고 {max(days, default=0)}"]) + "\n"


def ref_05(ops):
    stock, out = {"A": 10, "B": 5}, []
    for op, sku, n in ops:
        if op == "in":
            stock[sku] += n
        elif stock[sku] >= n:
            stock[sku] -= n
        else:
            out.append(f"부족 {sku}")
    return "\n".join(out + [f"{k} {v}" for k, v in stock.items()]) + "\n"


def ref_07(lines):
    nums = [x for x in lines if isinstance(x, int)]
    out = [f"최고 {max(nums)}", f"최저 {min(nums)}"] if nums else ["기록 없음"]
    return "\n".join([*out, f"잘못된 줄 {len(lines) - len(nums)}"]) + "\n"


def random_cases(change, rng, n=60):
    for _ in range(n):
        k = rng.randrange(6)
        if change == "change-02":  # whole-number averages: float printing is not under test
            rows = [(f"s{i}", rng.randrange(17, 23)) for i in range(k)]
            if rows and sum(d for _, d in rows) % len(rows):
                rows = [(m, 20) for m, _ in rows]
            yield "".join(f"{m} {d}\n" for m, d in rows), ref_02(rows)
        elif change == "change-05":
            ops = [(rng.choice(["in", "out"]), rng.choice("AB"), rng.randrange(1, 12)) for _ in range(k)]
            yield "".join(f"{o} {s} {q}\n" for o, s, q in ops), ref_05(ops)
        else:
            lines = [rng.choice([rng.randrange(-100, 61), "x"]) for _ in range(k)]
            yield "".join(f"{x}\n" for x in lines), ref_07(lines)


def check_change(change, tmp):
    c, bug, runs = KEY["changes"][change], KEY["changes"][change]["bug"], 0
    before, after = Program(change, "before", tmp), Program(change, "after", tmp)

    def same(program, stdin, want):
        nonlocal runs
        runs += 1
        got = program(stdin)
        assert got == want, f"{program.name} on {stdin!r}: {got!r}, expected {want!r}"

    if bug:
        assert bug["right"] != bug["wrong"]
        same(before, bug["before_input"], bug.get("right_before", bug["right"]))
        same(after, bug["trigger"], bug["wrong"])
        lines = build.source(change, "after").splitlines()
        old = build.source(change, "before").splitlines()
        assert any(x not in old for x in lines[bug["lines"][0] - 1:bug["lines"][1]]), f"{change}: line not in the diff"
        assert bug["lens_help"], change
    for case in c["shared"]:
        stdin, want, stdin2, want2 = case if len(case) == 4 else (case[0], case[1], case[0], case[2])
        if stdin is not None:
            same(before, stdin, want)
        same(after, stdin2, want2)
    if not bug and change != "change-00":
        for stdin, want in random_cases(change, random.Random(change)):
            same(after, stdin, want)
    return change, bool(bug), runs


def leaks(text):
    """Anything in the key that a reviewer must not see."""
    found = [w for w in ("answers.json", "key/", "lens_help", "trigger", "seeded", "심은 버그", str(HERE), "/Users/")
             if w in text]
    for c in KEY["changes"].values():
        b = c["bug"] or {}
        found += [b[k] for k in ("kind", "what", "lens_help") if b.get(k) and b[k] in text]
    return found


def check_packets(tmp):
    lens = build.build(Path(tmp) / "packets")
    for form, blocks in KEY["forms"].items():
        name = f"form-{form}.html"
        page = (HERE / "packets" / name).read_text(encoding="utf-8")
        assert page == (Path(tmp) / "packets" / name).read_text(encoding="utf-8"), f"{name} is stale: run build.py"
        assert leaks(page) == [], (name, leaks(page))
        assert "http://" not in page and "https://" not in page, f"{name} is not offline"
        start = page.index("ITEMS=") + 6
        items = {i["id"]: i for i in json.JSONDecoder().raw_decode(page[start:])[0]}
        for block, cond in blocks:
            for c in KEY["sets"][block]:
                shown = "Lens 출력" in items[c]["html"]
                assert shown == (cond == "lens") and items[c]["cond"] == cond
                for _, text in lens[c]:
                    assert (build.esc(text) in items[c]["html"]) == shown, (name, c)
    assert leaks("x " + next(c["bug"]["what"] for c in KEY["changes"].values() if c["bug"]))  # control: it can find one
    return len(KEY["forms"])


def main():
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
        for change, bug, runs in pool.map(lambda c: check_change(c, tmp), KEY["changes"]):
            print(f"ok {change}: {'bug reproduced' if bug else 'clean'}, {runs} runs")
        print(f"ok packets: {check_packets(tmp)} forms rebuilt identical, no leaks, offline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
