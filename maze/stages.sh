#!/bin/bash
# Builds Rattle's compiler with the steps of its own bootstrap.sh, up to stage 3, and goes on where the last run stopped.
# Run it in rattle/rattle.
set -euo pipefail
source bootstrap/steps.sh
mkdir -p build/stage{1..3} build/done
export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache
say() { echo "$(date -u +%H:%M:%S) $*"; }

once() {
  if [ ! -e "build/done/$1" ]; then
    say "begin $1"
    "${@:2}"
    touch "build/done/$1"
    say "end $1"
  fi
}

# Rattle's own step, but one that has ended before is not run again.
eval "$(declare -f step | sed '1s/^step/one_step/')"
step() {
  local mark
  mark=build/done/$(basename "$2").$(name "$3").$4
  if [ ! -e "$mark" ]; then
    one_step "$@"
    touch "$mark"
    say "  $(basename "$mark")" >&2
  fi
}

# As in steps.sh, but with a limit on how many compilers run at once.
compile() {
  local crate job jobs=() other
  for crate in $(crates "$3"); do
    while (($(jobs -rp | wc -l) >= 3)); do sleep 0.5; done
    source_step "$1" "$2" "$crate" "${4:-object}" &
    jobs+=($!)
    source_step "$1" "$2" "$crate" interface &
    other=$!
    source_step "$1" "$2" "$crate" codegen-interface
    wait $other
  done
  for job in "${jobs[@]}"; do wait "$job"; done
}

once antt build_antt
once sources generate_sources
bootstrap/mounts/generate.sh
once stage1 compile_with_antt build/stage1/bootstrap
once stage2-objects compile_with_prover build/stage1/bootstrap build/stage2
once image build_image
once stage2 link build/stage1/bootstrap build/stage2 rattle --image $image
once stage3-objects optimize build/stage2/rattle build/stage3
once stage3 link build/stage2/rattle build/stage3 rattle --image $image
install build/stage3/rattle build/rattle
say "the compiler is ready"
sha256sum build/rattle
