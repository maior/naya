#!/bin/sh
# Track G (decision completeness) evidence. Needs the Rust env from spike/naya/README.md. Writes out/g/, revs *@g.
# The mutation measurement itself: spike/naya/out/mutation/{baseline,after} (see spike/naya/README.md, Track G).
set -u
cd "$(dirname "$0")" || exit 1
D=out/g; N=../../naya/naya.py
mkdir -p $D
L() { python3 ../lens.py onto "$@"; }
# 1. bug A mutant again: rustc's span now lists every decision on the line; only the closest is contradicted
python3 mutant_bug_a.py $D/bug_a_mutant > $D/bug_a_mutant.txt
L ingest --db out/onto.db --rev bug_a@g $D/bug_a_mutant/lens.json --rustc $D/bug_a_mutant/rustc_check.json > /dev/null
L contradicted --db out/onto.db --rev bug_a@g > $D/bug_a_mutant_contradicted.txt
L export --db out/onto.db --rev bug_a@g > $D/bug_a_g_graph.json
# 2. bank with the new decision kinds (loop, closure, pass, narrow, collect, let / move)
python3 $N verify ../../naya/examples/v11/bank.naya --out $D/bank > $D/bank_verify.txt
L ingest --db out/onto.db --rev bank@g $D/bank/lens.json --rustc $D/bank/rustc_check.json > /dev/null
L export --db out/onto.db --rev bank@g > $D/bank_g_graph.json
L changed --db out/onto.db bank@v11 bank@g > $D/changed_bank_v11_g.txt
# 3. every example: verify + contradictions (expected 0) + clippy -D warnings
for f in ../../naya/examples/users.naya ../../naya/examples/v02/*.naya ../../naya/examples/v11/*.naya bug_a.naya bug_c.naya; do
  b=$(basename "$f" .naya)
  python3 $N verify "$f" --out "$D/all/$b" > /dev/null 2>&1; code=$?
  L ingest --db out/onto.db --rev "$b@g" "$D/all/$b/lens.json" --rustc "$D/all/$b/rustc_check.json" > /dev/null
  c=$(L contradicted --db out/onto.db --rev "$b@g" | head -1 | sed 's/.*: //')
  k=$(cd "$D/all/$b/build" && cargo clippy --quiet -- -D warnings > /dev/null 2>&1 && echo ok || echo FAIL)
  d=$(python3 -c "import json;print(len(json.load(open('$D/all/$b/lens.json'))['decisions']))")
  printf '%-14s verify exit %s  decisions %3s  contradicted %s  clippy %s\n' "$b" "$code" "$d" "$c" "$k"
done > $D/all_examples.txt
