"""Mutation demo (Track F stage 1): put bug A back into today's compiler and see where rustc's error lands.

The mutant never dereferences either side of a String comparison (the v0.2 behaviour). Today's compiler records
that choice as a `compare` decision, so the E0277 should be linked to it by line, where v1 left it unattributed.

    python3 mutant_bug_a.py OUTDIR      (needs the Rust env from spike/naya/README.md)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "naya"))
from nayac import codegen, verify

codegen.derefs_of = lambda e: (0, 0)  # the mutation (forms decide the derefs since K2)
check, out = verify.verify(Path(__file__).with_name("bug_a.naya"), sys.argv[1])
print(f"mutant bug_a: ok={check['ok']} errors={[(e['code'], e['match'], e['decisions']) for e in check['errors']]}")
