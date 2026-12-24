#!/bin/bash
# leg.sh SECONDS: one leg of the build. Running out of time is not an error; the next leg goes on.
set -uo pipefail
cd rattle/rattle
timeout -k 60 "$1" bash "$GITHUB_WORKSPACE/maze/stages.sh" > "$RUNNER_TEMP/log" 2>&1
code=$?
pkill -f 'antt|stage[123]/' || true
W=build/stage1/bootstrap.work
count() { find "$1" -maxdepth "${3:-1}" -name "$2" 2> /dev/null | wc -l; }
note() { sed 's/%/%25/g' | awk '{ printf "%s%%0A", $0 }' | { printf '::notice title=%s::' "$1"; cat; echo; }; }
{
  echo "exit $code (124 is out of time); done: $(ls build/done | tr '\n' ' ' | tail -c 700)"
  echo "syntax $(count $W/src 'Syntax*') of $(count $W 'Syntax*.list'), names $(count $W/src 'Crate_*') of $(wc -l < build/stage1/bootstrap.crates 2> /dev/null), MIR $(count $W/src 'Mir*') of about $(grep -oE '[0-9]+' $W/Ends 2> /dev/null | wc -l)"
  du -sh build | cut -f1; df -h / | tail -1; free -g | tail -2; nproc
} 2>&1 | note progress
tail -n 40 "$RUNNER_TEMP/log" | cut -c1-300 | note log
[ $code = 0 ] || [ $code = 124 ] || [ $code = 137 ]
