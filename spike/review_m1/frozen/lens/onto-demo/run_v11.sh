#!/bin/sh
# Track F (ontology v1.1) evidence. Needs the Rust env from spike/naya/README.md. Writes out/v11/, revs *@v11.
set -u
cd "$(dirname "$0")" || exit 1
D=out/v11; N=../../naya/naya.py
mkdir -p $D
L() { python3 ../lens.py onto "$@"; }
# 1. bug A: mutant (v0.2 comparison) vs today's compiler
python3 mutant_bug_a.py $D/bug_a_mutant > $D/bug_a_mutant.txt
python3 $N verify bug_a.naya --out $D/bug_a_fixed > /dev/null
L ingest --db out/onto.db --rev bug_a@mutant $D/bug_a_mutant/lens.json --rustc $D/bug_a_mutant/rustc_check.json
L ingest --db out/onto.db --rev bug_a@v11 $D/bug_a_fixed/lens.json --rustc $D/bug_a_fixed/rustc_check.json
L contradicted --db out/onto.db --rev bug_a@mutant > $D/bug_a_mutant_contradicted.txt
L changed --db out/onto.db bug_a@mutant bug_a@v11 > $D/changed_bug_a_mutant_v11.txt
L export --db out/onto.db --rev bug_a@mutant > $D/bug_a_mutant_graph.json
L export --db out/onto.db --rev bug_a@v11 > $D/bug_a_v11_graph.json
# 2. requirements and tests: bank (passes), bank_wrongtest (T2 expects a wrong line), bank_renamed (param renamed)
cp ../../naya/examples/v11/bank.naya bank.naya
sed 's|// test T2 R1: 김 70, 이 80|// test T2 R1: 김 60, 이 90|' bank.naya > bank_wrongtest.naya
sed -e 's|accounts: List<Account>, from|accts: List<Account>, from|' -e '/^fn transfer/,/^}/s|for a in accounts {|for a in accts {|' bank.naya > bank_renamed.naya
for b in bank bank_wrongtest bank_renamed; do
  python3 $N verify $b.naya --out $D/$b > $D/${b}_verify.txt; echo "exit $?" >> $D/${b}_verify.txt
  L ingest --db out/onto.db --rev $b@v11 $D/$b/lens.json --rustc $D/$b/rustc_check.json > /dev/null
done
L failing --db out/onto.db --rev bank_wrongtest@v11 > $D/failing_bank_wrongtest.txt
L explain --db out/onto.db --rev bank@v11 decision:param:transfer.accounts > $D/explain_transfer_accounts.txt
L changed --db out/onto.db bank@v11 bank_renamed@v11 > $D/changed_bank_renamed.txt
L export --db out/onto.db --rev bank@v11 > $D/bank_graph.json
L export --db out/onto.db --rev bank_wrongtest@v11 > $D/bank_wrongtest_graph.json
# 3. every example: verify + contradictions (expected 0) + clippy -D warnings
for f in ../../naya/examples/users.naya ../../naya/examples/v02/*.naya ../../naya/examples/v11/*.naya; do
  b=$(basename "$f" .naya)
  python3 $N verify "$f" --out "$D/all/$b" > /dev/null 2>&1; code=$?
  L ingest --db out/onto.db --rev "$b@v11" "$D/all/$b/lens.json" --rustc "$D/all/$b/rustc_check.json" > /dev/null
  c=$(L contradicted --db out/onto.db --rev "$b@v11" | head -1 | sed 's/.*: //')
  k=$(cd "$D/all/$b/build" && cargo clippy --quiet -- -D warnings > /dev/null 2>&1 && echo ok || echo FAIL)
  d=$(python3 -c "import json;print(len(json.load(open('$D/all/$b/lens.json'))['decisions']))")
  printf '%-14s verify exit %s  decisions %3s  contradicted %s  clippy %s\n' "$b" "$code" "$d" "$c" "$k"
done > $D/all_examples.txt
