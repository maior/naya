"""Track K4: does every expression keep its meaning in every operator context? Each (expression, context) pair is
one program through fuzz.classify: Naya and the reference interpreter must agree with rustc's build of it.

Brackets are what a Naya expression loses on the way to Rust: Naya's `(n + 1) * 2` is a tree, and the Rust text
must re-create the grouping. A wrong decision either fails to build (`n as i64 < 3` parses as generics) or,
worse, builds with another meaning.

    python3 paren_matrix.py OUT          (needs the Rust env from README.md)
"""
import collections
import json
import sys
from pathlib import Path

import fuzz

SETUP = """fn pick(n: Int) -> Int {
    return n + 1
}

fn main() {
    let xs = [1, 2, 3]
    let s = " ab "
    let f = 2.5
    let n = 3
    let m: Int? = none
    let b = true
    let c = false
    let o: Int? = 4
    if o != none {
        print(o)
    }
STMT
}
"""

EXPRS = {
    "Int": ["xs.size", "s.length", "f.toInt()", "xs.count { it > 1 }", "xs.sumOf { it }", "-n", "n + 1", "n - 1",
            "n * 2", "n / 2", "n % 2", "m ?: 4", "xs[1]", "pick(n)", "7",
            "n.and(6)", "n.or(4)", "n.xor(1)", "n.shl(1)", "n.shr(1)"],
    "Float": ["n.toFloat()", "7.toFloat()", "f * 2.0", "-f", "f - 1.0", "f.pow(2.0)", "f.roundTo(1)"],
    "Bool": ["n > 1", "s == \"\"", "m == none", "!b", "xs.any { it > 1 }", "b && c", "b || c", "n == 3"],
}
CONTEXTS = {
    "Int": ["print(E + 1)", "print(1 + E)", "print(E * 2)", "print(2 * E)", "print(E - 1)", "print(10 - E)",
            "print(E / 2)", "print(100 / E)", "print(E % 2)", "print(E < 3)", "print(3 < E)", "print(E == 3)",
            "print(-E)", "print(E.toFloat())", "print(xs[E % 3])", "if E > 1 {\n        print(1)\n    }",
            "print(E)", "print(E.and(3))", "print(5.and(E))", "print(E.or(8))", "print(E.xor(E))", "print(n.shl(E % 8))"],
    "Float": ["print(E + 1.0)", "print(E < 2.0)", "print(-E)", "print(E.toInt())", "print(E * E)", "print(E.round())", "print(E.pow(E))"],
    "Bool": ["print(!E)", "print(E && true)", "print(false || E)", "print(E == false)",
             "if E {\n        print(1)\n    }", "print(E != b)"],
}


def program(ctx, expr):
    # a context that writes the operand itself is given Naya parentheses: the tree is what Naya means
    return SETUP.replace("STMT", "    " + ctx.replace("E", f"({expr})"))


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, tally = [], collections.Counter()
    for t, exprs in EXPRS.items():
        for e in exprs:
            for ctx in CONTEXTS[t]:
                c = fuzz.classify(program(ctx, e), out / "work")
                rows.append({"type": t, "expr": e, "context": ctx.split("\n")[0], "category": c["category"],
                             "key": c.get("key") or ""})
                tally[c["category"]] += 1
                if c["category"] != "agree":
                    print(f"{t:6} {e:22} in {ctx.splitlines()[0]:22} {c['category']:15} {(c.get('key') or '')[:70]}",
                          flush=True)
    (out / "matrix.json").write_text(json.dumps(rows, indent=1))
    summary = f"{len(rows)} programs: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items()))
    (out / "summary.txt").write_text(summary + "\n")
    print(summary)


if __name__ == "__main__":
    main(sys.argv[1])
