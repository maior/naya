#!/bin/sh
# naya.py verify on users.naya + every v0.2 example; ingest each as rev <name>@after; summary to stdout.
cd "$(dirname "$0")" || exit 1
N=../../naya
for f in $N/examples/users.naya $N/examples/v02/*.naya; do
  b=$(basename "$f" .naya)
  python3 $N/naya.py verify "$f" --out "out/all/$b" > /dev/null 2>&1; code=$?
  python3 ../lens.py onto ingest --db out/onto.db --rev "$b@after" "out/all/$b/lens.json" --rustc "out/all/$b/rustc_check.json" > /dev/null
  c=$(python3 ../lens.py onto contradicted --db out/onto.db --rev "$b@after" | head -1 | sed 's/.*: //')
  d=$(python3 -c "import json;print(len(json.load(open('out/all/$b/lens.json'))['decisions']))")
  e=$(python3 -c "import json;print(len(json.load(open('out/all/$b/rustc_check.json'))['errors']))")
  printf '%-14s verify exit %s  decisions %3s  rustc errors %s  contradicted %s\n' "$b" "$code" "$d" "$e" "$c"
done
