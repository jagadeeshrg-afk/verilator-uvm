#!/bin/bash
# Build and run one small self-checking SystemVerilog file with the source-built Verilator.
# usage: wsl_runsv.sh <file.sv> [extra verilator args...]
. "$HOME/vl-deps/env.sh"
export VERILATOR_ROOT="$HOME/verilator"
f="$1"; shift
n="$(basename "${f%.sv}")"
d="$HOME/vl-work/obj_$n"
rm -rf "$d"
start=$(date +%s)
if ! "$VERILATOR_ROOT/bin/verilator" --binary -j 1 --assert --CFLAGS -O0 -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSED \
     --top-module t --Mdir "$d" -o simv "$@" "$f" > "$d.log" 2>&1; then
  echo "BUILD FAILED ($(( $(date +%s) - start ))s):"
  grep -E '^%Error| error: ' "$d.log" | cut -c1-200 | head -8
  exit 1
fi
echo "built in $(( $(date +%s) - start ))s"
"$d/simv" 2>&1 | grep -v -E '^- S i m|^- Verilator:' | cut -c1-200 | head -40
