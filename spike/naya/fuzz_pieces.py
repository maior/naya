"""Random programs about cut texts and maps (0.21.0): texts that are split, trimmed, changed, kept, returned and passed on in any order, and maps
that are filled, listed and sometimes printed. A program that Naya accepts must build and give the interpreter's answer.

    python3 fuzz_pieces.py --seed 0 -n 200 --jobs 6        rates of the outcomes, and the programs that disagree
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import random
import tempfile
from pathlib import Path

import fuzz
from nayac import compile_source
from nayac.errors import NayaError

PRELUDE = """struct Rec(name: String, tags: List<String>, n: Int)

fn len(s: String) -> Int = s.length

fn keep(xs: List<String>, s: String) {
    xs.add(s)
}

fn wrap<T>(x: T) -> String = "<${x}>"

fn cut(r: Rec) -> Int {
    r.name = "cut,${r.n}"
    return r.n
}

fn nameOf(r: Rec) -> String {
    return r.name
}

fn orElse(s: String?) -> String = s ?: "none"

fn make(n: Int) -> String = " a${n},b, c${n} "

fn tally(xs: List<String>) -> Map<String, Int> {
    var m: Map<String, Int> = mapOf()
    for x in xs {
        m.put(x, (m.get(x) ?: 0) + 1)
    }
    return m
}

"""


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.k = 0
        self.printed = self.r.random() < 0.25  # does the program print a map as a whole?

    def name(self, p):
        self.k += 1
        return f"{p}{self.k}"

    def pick(self, scope, *kinds):
        return self.r.choice([n for n, k in scope if k in kinds] or [None])

    def text(self, s, deep=0):
        """An expression of type String."""
        r, n = self.r, self.r.random()
        v = self.pick(s, "let", "var", "piece")
        xs = self.pick(s, "list", "lets")
        rec = self.pick(s, "rec")
        if n < 0.45 and v or deep > 1:
            return v or '"q,r"'
        if n < 0.55 and xs:
            return f"{xs}[0]"
        if n < 0.65 and rec:
            return r.choice([f"{rec}.name", f"nameOf({rec})", f"{rec}.tags[0]"])
        if n < 0.75:
            return f"make({r.randrange(3)})"
        if n < 0.85:
            return f"{self.text(s, deep + 1)}.trim()"
        if n < 0.93:
            return f'{self.text(s, deep + 1)}.split(",")[0]'
        return f'"${{{self.text([x for x in s], 2)}}},z"'

    def test(self, s):
        a, b = self.text(s), self.text(s)
        return self.r.choice([f"{a} == {b}", f"{a} != {b}", f"{a}.isEmpty()", f'{a}.contains("a")', f"{a}.startsWith({b})", f"len({a}) > {b}.length",
                              f'{a}.split(",").size > 1'])

    def block(self, s, ind, deep, fn):
        out, s = [], list(s)
        for _ in range(self.r.randint(2, 5 if deep else 7)):
            out += [" " * ind + ln for ln in self.stmt(s, deep, fn)]
        return out

    def stmt(self, s, deep, fn):
        r, n = self.r, self.r.random()
        t = self.text(s)
        if n < 0.10:
            v = self.name("t")
            s.append((v, "let"))
            return [f"let {v} = {t}"]
        if n < 0.17:
            v = self.name("t")
            s.append((v, "let"))
            return [f"let {v} = {t}.trim()"]
        if n < 0.30:
            v = self.name("ps")
            s.append((v, "lets"))
            return [f'let {v} = {t}.split(",")']
        if n < 0.35:
            v = self.name("w")
            s.append((v, "var"))
            return [f"var {v} = {t}"]
        if n < 0.40 and (v := self.pick(s, "var")):
            return [f"{v} = {t}"]
        if n < 0.44 and (v := self.pick(s, "rec")):
            return [r.choice([f"{v}.name = {t}", f"print(cut({v}))", f"{v}.tags.add({t})"])]
        if n < 0.54:
            return [r.choice([f"out.add({t})", f"keep(out, {t})"])]
        if n < 0.60:
            return [f"m.put({t}, (m.get({t}) ?: 0) + 1)"]
        if n < 0.66:
            return [r.choice([f"print({t})", f'print("${{{t}}}!")', f"print(wrap({t}))", f"print(orElse({t}))", f"print(m.containsKey({t}))",
                              f"print({self.test(s)})"])]
        if n < 0.70 and (v := self.pick(s, "lets", "list")):
            return [r.choice([f"print({v}.size)", f"print({v})", f'print({v}.joinToString("+"))', f"print({v}.map {{ it.trim() }})",
                              f"print({v}.filter {{ it != {t} }})", f"print(orElse({v}.getOrNull(1)))"])]
        if n < 0.73:
            return ["print(m)" if self.printed else r.choice(["print(m.keys)", "print(m.size)", "print(tally(out).keys.size)"])]
        if n < 0.76 and fn == "text":
            return [f"if {self.test(s)} {{", f"    return {t}", "}"]
        if deep >= 2:
            return [f"print({t}.length)"]
        if n < 0.84:
            lines = [f"if {self.test(s)} {{", *self.block(s, 4, deep + 1, fn)]
            return [*lines, "} else {", *self.block(s, 4, deep + 1, fn), "}"] if r.random() < 0.3 else [*lines, "}"]
        v = self.name("p")
        over = f'{t}.split(",")' if n < 0.94 else self.pick(s, "lets", "list") or '["x,y"]'
        return [f"for {v} in {over} {{", *self.block([*s, (v, "piece")], 4, deep + 1, fn), "}"]

    def program(self):
        start = ["    var m: Map<String, Int> = mapOf()", "    var out: List<String> = []"]
        f = ["fn work(a: String, r: Rec, xs: List<String>) -> String {", *start, *self.block([("a", "let"), ("r", "rec"), ("xs", "list")], 4, 0, "text"),
             "    print(m.keys)", "    print(out)", f"    return {self.r.choice(['a', 'xs[0].trim()', 'r.name'])}", "}", ""]
        g = ["fn main() {", *start, '    var r = Rec(" n,o ", ["t,u", "v"], 7)', '    var xs = ["g,h", " i"]', '    print(work("a, b,a", r, xs))',
             *self.block([("r", "rec"), ("xs", "list")], 4, 0, "main"), "    print(r)", "    print(xs)", "    print(out)", "}"]
        return PRELUDE + "\n".join(f + g) + "\n"


def one(seed):
    src = Gen(seed).program()
    try:
        r = compile_source(src, "p.naya", fmt=False)
    except NayaError as e:
        return seed, src, {"category": "naya_rejected", "key": str(e)[:90]}, {}
    said = collections.Counter(f"{c['kind']} {c['value']}" for c in r.choices if c["kind"] in ("piece", "map_kind"))
    with tempfile.TemporaryDirectory() as tmp:
        return seed, src, fuzz.classify(src, Path(tmp), ([""], [()])), said


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--show", type=int, default=3)
    a = ap.parse_args()
    counts, said, bad = collections.Counter(), collections.Counter(), []
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        for seed, src, res, s in pool.map(one, range(a.seed, a.seed + a.n)):
            counts[res["category"]] += 1
            said += collections.Counter(s)
            if res["category"] not in ("agree", "naya_rejected"):
                bad.append((seed, src, res))
    print(dict(counts), dict(said))
    for key, n in collections.Counter((r["category"], r["key"]) for _, _, r in bad).most_common():
        print(n, *key)
    for seed, src, res in bad[:a.show]:
        print(f"\n--- seed {seed}: {res['category']} {res['key']}\n{res.get('message', res.get('diff'))}"[:2500], f"\n{src[len(PRELUDE):]}")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
