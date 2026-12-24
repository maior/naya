#!/bin/bash
# race.sh SECONDS: builds the maze in all three languages on this computer and times them together.
# Running out of time while Rattle's library is being proved is not an error; the next leg goes on from Bazel's cache.
set -uo pipefail
note() { sed 's/%/%25/g' | awk '{ printf "%s%%0A", $0 }' | { printf '::notice title=%s::' "$1"; cat; echo; }; }
log=$RUNNER_TEMP/log
cache=--disk_cache=$PWD/proofs
mkdir -p out proofs
# A subshell, because `set -e` does nothing on the left of `||`.
(
  set -e
  rustc -C opt-level=3 bench/src/main.rs -o out/rust
  rustc -C opt-level=3 -C overflow-checks=on -C panic=abort bench/src/main.rs -o out/rust-checked
  venv/bin/naya exe maze/maze.naya
  cp "$(find . -name 'maze*' -type f -perm -u+x -not -path './venv/*' -not -path './rattle/*' -not -path './proofs/*' | head -1)" out/naya
)
[ $? = 0 ] || exit 1

# As in the build.sh of the public benchmark.
crates="core os access heap global alloc std"
cd bench
timeout "$1" bazel build $cache //:bfs_o3 > "$log" 2>&1
code=$?
if [ $code = 0 ]; then
  cp -L bazel-bin/bfs_o3 ../out/rattle-proved
  timeout 3000 bazel build $cache --output_groups=code $(for c in $crates; do echo @rattle//library/$c; done) >> "$log" 2>&1 &&
    ../rattle/rattle/build/rattle build --unproved -O3 --crate-name bfs --output ../out/rattle-unproved \
      --library-crates core,os,access,heap,global,alloc,std \
      $(for c in $crates; do echo "$c=bazel-bin/external/rattle+/library/$c/$c.rti"; done) bfs=src/main.rs,core,std >> "$log" 2>&1
  code=$?
fi
cd ..
{ echo "exit $code (124 is out of time)"; du -sh proofs | cut -f1; df -h / | tail -1; free -g | tail -2; } 2>&1 | note progress
tr '\r' '\n' < "$log" | grep -v '^\(Loading\|Analyzing\|Computing\|\[\)' | tail -n 40 | cut -c1-300 | note log
[ $code != 124 ] || exit 0
[ -e out/rattle-proved ] || exit 1
python3 maze/bench.py 15 "Rust, Rattle and Naya" out/rust out/rust-checked $(ls out/rattle-*) out/naya || exit 1
touch proofs/timed
exit $code
