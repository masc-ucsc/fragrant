#!/usr/bin/env bash
# Run the native Pyrope checks in parallel. Arguments select them by name, for example
#   sim/check.sh sim_tap run_ooo
# Set LHD, LHD_SIMRT, WORK and JOBS to override the tools, output directory and parallelism.
set -euo pipefail
cd "$(dirname "$0")/.."
export tool=${LHD:-../../../livehd/bazel-bin/lhd/lhd}
export work=${WORK:-$(mktemp -d)}
jobs=${JOBS:-4}
mkdir -p "$work"
work=$(cd "$work" && pwd)

check() {
  local name=$1 kind=${1%%_*} item=${1#*_} src
  local flags=(--set sim.vcd=false --set sim.init_zero=true --set compile.unknown_zero=true)
  case "$kind" in
    compile) src=$(ls ./*/pyrope/"$item".prp) flags=() ;;
    sim) src=sim/$item.prp ;;
    alu)
      mkdir -p "$work/alu"
      cp backend/pyrope/{Alu,Branch}.prp "$work/alu/"
      python3 -B sim/alu_vectors.py >>"$work/alu/Alu.prp"
      src=$work/alu/Alu.prp ;;
    run)
      # Generated drivers import the design by relative path.
      local tree=$work/$name.src
      mkdir -p "$tree/performance/sim" "$tree/chipyard"
      cp -R backend cache common core frontend mem "$tree/performance/"
      cp -R ../chipyard/pyrope "$tree/chipyard/"
      src=$tree/performance/sim/Boot.prp
      python3 -B sim/programs.py "$item" >"$src" ;;
    ipc)
      python3 -B sim/ipc/prepare.py "$work/ipc"
      src=$work/ipc/performance/sim/ipc/Monitor.prp ;;
  esac
  local verb=sim start=$SECONDS
  [[ $kind == compile ]] && verb=compile
  if "$tool" "$verb" "$src" ${flags[@]+"${flags[@]}"} --workdir "$work/$name" --diag-fmt pretty >"$work/$name.log" 2>&1; then
    echo "ok   $name $((SECONDS - start))s $(grep -c 'PASS ' "$work/$name.log" || true) tests"
  else
    echo "FAIL $name, see $work/$name.log"
    return 1
  fi
}
export -f check

if (($# == 0)); then
  names=(alu_vectors ipc_monitor)
  for p in standard wide base ooo oooSmall ooo256 oooBase oooWait oooNoWake; do names+=("run_$p"); done
  for src in sim/*.prp; do names+=("sim_$(basename "$src" .prp)"); done
  for src in */pyrope/*.prp; do
    if grep -q '^pub mod .*<C=cfg.standard\|^pub mod Alu(' "$src"; then names+=("compile_$(basename "$src" .prp)"); fi
  done
  set -- "${names[@]}"
fi
echo "Logs in $work"
# Assemble guest benchmarks once before the parallel LiveHD jobs start.
for name in "$@"; do
  case "$name" in
    run_*|ipc_*)
      export FRAGRANT_IMAGES="$work/programs"
      python3 -B sim/programs/assemble.py --write --output "$FRAGRANT_IMAGES" >"$work/assemble.log"
      break ;;
  esac
done
printf '%s\n' "$@" | xargs -P "$jobs" -I{} bash -c 'check "$1"' _ {}
