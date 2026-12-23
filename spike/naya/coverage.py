"""Track J1: token coverage of the generated Rust over a corpus.

    python3 coverage.py FILE.naya ...      -> one line per program, totals, the most frequent unattributed tokens

Every token of main.rs is explained by a decision, a fixed rule, or is a direct translation of the Naya text
(structural); the rest is unattributed: a choice that nobody recorded. See nayac/rules.py.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from nayac.errors import NayaError

import naya

KINDS = ("decision", "rule", "structural", "unattributed")


def main(files):
    total, tokens = Counter(), Counter()
    print(f"{'program':48} {'tokens':>7} " + " ".join(f"{k:>12}" for k in KINDS))
    for f in files:
        try:
            c = naya.compile_source(Path(f).read_text(encoding="utf-8"), f).lens["coverage"]
        except NayaError as e:
            print(f"{f:48} skipped: {e}")
            continue
        total.update({k: c[k] for k in ("tokens", *KINDS)})
        tokens.update(s["token"] for s in c["unattributed_samples"])
        print(f"{f[-48:]:48} {c['tokens']:7} " + " ".join(f"{c[k]:12}" for k in KINDS))
    n = total["tokens"] or 1
    print(f"{'(all)':48} {total['tokens']:7} " + " ".join(f"{total[k]:6} ({100 * total[k] / n:3.0f}%)" for k in KINDS))
    if tokens:
        print("most frequent unattributed tokens (from samples):", ", ".join(f"{t!r}×{k}" for t, k in tokens.most_common(25)))


if __name__ == "__main__":
    main(sys.argv[1:])
