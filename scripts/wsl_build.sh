#!/bin/bash
# Build the optimized Verilator binary, gently: one job, lowest CPU and I/O priority,
# because this WSL instance is capped at 4 GB and is also running other services.
. "$HOME/vl-deps/env.sh"
cd "$HOME/verilator" || exit 1
export VERILATOR_ROOT="$PWD"
mkdir -p "$HOME/vl-work"
LOG="$HOME/vl-work/build_opt.log"
start=$(date +%s)
nice -n 19 ionice -c3 make -C src opt -j1 > "$LOG" 2>&1
rc=$?
echo "build exit=$rc  elapsed=$(( $(date +%s) - start ))s"
echo "--- last lines of the build log"
tail -6 "$LOG" | cut -c1-200
echo "--- result"
ls -la bin/verilator_bin 2>/dev/null || echo "bin/verilator_bin was not produced"
[ -x bin/verilator_bin ] && bin/verilator --version
free -m | sed -n '2,3p'
