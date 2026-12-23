#!/bin/sh
# Usage: sh run_demo.sh before|after   (needs the Rust env from spike/naya/README.md)
# Verifies bug_a / bug_c, ingests them into out/onto.db as revs bug_a@$1, bug_c@$1, saves the evidence in out/$1/.
set -u
PHASE=$1
cd "$(dirname "$0")" || exit 1
mkdir -p "out/$PHASE"
for b in bug_a bug_c; do
  python3 ../../naya/naya.py verify "$b.naya" --out "out/$PHASE/$b" > "out/$PHASE/${b}_verify.txt" 2>&1
  echo "exit $?" >> "out/$PHASE/${b}_verify.txt"
  python3 ../lens.py onto ingest --db out/onto.db --rev "$b@$PHASE" "out/$PHASE/$b/lens.json" \
      --rustc "out/$PHASE/$b/rustc_check.json" >> "out/$PHASE/${b}_verify.txt"
  python3 ../lens.py onto contradicted --db out/onto.db --rev "$b@$PHASE" > "out/$PHASE/${b}_contradicted.txt"
  python3 ../lens.py onto export --db out/onto.db --rev "$b@$PHASE" > "out/$PHASE/${b}_graph.json"
done
