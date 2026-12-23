"""Track K2: every pair of operand kinds compared with ==, for five non-Copy types, through fuzz.classify.

Each program puts L == R inside `xs.any { }` and `xs.count { }` inside `for x in xs`, so a literal, a local, a
param, a loop item, the lambda's `it` (one and two references), a field and a call result are all in scope.

    python3 forms_matrix.py OUT          (needs the Rust env from README.md)
"""
import collections
import json
import sys
from pathlib import Path

import fuzz

TYPES = {  # type: (literal, a second literal)
    "String": ('"a"', '"b"'),
    "List<Int>": ("[1]", "[2]"),
    "List<String>": ('["a"]', '["b"]'),
    "P": ("P(1)", "P(2)"),
    "E": ("A(1)", "B"),
}
KINDS = ["lit", "a", "p", "x", "it", "w.v", "mk()"]


def program(t, left, right):
    lit, lit2 = TYPES[t]
    def expr(k):
        return lit if k == "lit" else k
    cmp_ = f"{expr(left)} == {expr(right)}"
    return f"""struct P(x: Int)

enum E {{
    A(n: Int),
    B
}}

struct W(v: {t})

fn mk() -> {t} {{
    return {lit}
}}

fn check(p: {t}, xs: List<{t}>, w: W) -> Int {{
    let a: {t} = {lit}
    var n = 0
    for x in xs {{
        if xs.any {{ {cmp_} }} {{
            n = n + 1
        }}
        n = n + xs.count {{ {cmp_} }}
    }}
    return n
}}

fn main() {{
    print(check({lit}, [{lit}, {lit2}], W({lit})))
}}
"""


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, tally = [], collections.Counter()
    for t in TYPES:
        for left in KINDS:
            for right in KINDS:
                c = fuzz.classify(program(t, left, right), out / "work")
                key = c.get("key") or ""
                rows.append({"type": t, "left": left, "right": right, "category": c["category"], "key": key})
                tally[(t, c["category"])] += 1
                if c["category"] != "agree":
                    print(f"{t:13} {left:5} == {right:5} {c['category']:15} {key[:80]}", flush=True)
    (out / "matrix.json").write_text(json.dumps(rows, indent=1))
    lines = [f"{t:13} " + "  ".join(f"{cat} {n}" for (tt, cat), n in sorted(tally.items()) if tt == t) for t in TYPES]
    total = collections.Counter(r["category"] for r in rows)
    lines.append(f"(all {len(rows)})    " + "  ".join(f"{k} {v}" for k, v in sorted(total.items())))
    (out / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1])
