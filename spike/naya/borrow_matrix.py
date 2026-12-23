"""Track K3: is the loop-aware borrow check right? Each case is classified three times through fuzz.classify:
with the whole check (Naya's verdict), with only the K3 loop part off (the compiler before K3), and with the
whole check off (what rustc says about the Rust Naya would write).
Naya and rustc should agree: a Naya error exactly where rustc rejects, a build where rustc accepts.

    python3 borrow_matrix.py OUT          (needs the Rust env from README.md)
"""
import collections
import itertools
import json
import sys
from pathlib import Path

import fuzz
from nayac.ownership import Ownership
from nayac.places import Places

HEAD = 'struct User(name: String, age: Int)\n\nfn nameOf(u: User) -> String {\n    return u.name\n}\n\n'
BODIES = {"use, mut": ["print(n)", "kim.age = i"], "mut, use": ["kim.age = i", "print(n)"],
          "use": ["print(n)"], "mut": ["kim.age = i"]}
LOOPS = ["for", "while", "nested"]


def program(bind, body, after, loop):
    ind = "        "
    stmts = list(BODIES[body])
    if bind == "in loop":
        stmts.insert(0, "let n = nameOf(kim)")
    if loop == "nested":  # the mutation, if any, one loop deeper
        stmts = [("for j in 0..2 {\n" + ind + "    kim.age = j\n" + ind + "}") if s == "kim.age = i" else s for s in stmts]
    inner = "".join(f"{ind}{s}\n" for s in stmts)
    if loop == "while":
        loop_text = f"    var i = 0\n    while i < 3 {{\n{inner}{ind}i = i + 1\n    }}\n"
    else:
        loop_text = f"    for i in 0..3 {{\n{inner}    }}\n"
    out = '    var kim = User("kim", 1)\n'
    if bind == "before":
        out += "    let n = nameOf(kim)\n"
    out += loop_text
    if after and bind == "before":
        out += "    print(n)\n"
    out += "    print(kim.age)\n"
    return HEAD + "fn main() {\n" + out + "}\n"


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, tally = [], collections.Counter()
    real, real_check = Places.loop_conflict, Ownership.check_borrows
    for bind, body, after, loop in itertools.product(["before", "in loop"], BODIES, [False, True], LOOPS):
        if after and bind == "in loop":
            continue  # the binding does not exist after the loop
        src = program(bind, body, after, loop)
        on = fuzz.classify(src, out / "work")["category"]
        Places.loop_conflict = lambda self, *a: None
        before = fuzz.classify(src, out / "work")["category"]
        Places.loop_conflict = real
        Ownership.check_borrows = lambda self: None
        off = fuzz.classify(src, out / "work")["category"]
        Ownership.check_borrows = real_check
        verdict = ("right" if (on, off) in (("naya_rejected", "rustc_rejected"), ("agree", "agree"))
                   else "false alarm" if on == "naya_rejected" else "missed" if off == "rustc_rejected"
                   else f"other {on}/{off}")
        rows.append({"bind": bind, "body": body, "use_after": after, "loop": loop, "naya": on, "before_k3": before,
                     "rustc": off, "verdict": verdict})
        tally[verdict] += 1
        if before != on:
            tally["changed by K3"] += 1
        print(f"{bind:8} {body:9} after={after!s:5} {loop:7} naya={on:14} before-K3={before:14} rustc={off:14} "
              f"{verdict}", flush=True)
    (out / "matrix.json").write_text(json.dumps(rows, indent=1))
    summary = f"{len(rows)} cases: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items()))
    (out / "summary.txt").write_text(summary + "\n")
    print(summary)


if __name__ == "__main__":
    main(sys.argv[1])
