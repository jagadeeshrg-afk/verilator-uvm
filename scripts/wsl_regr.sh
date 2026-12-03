#!/bin/bash
# Run named Verilator regression tests one at a time and summarize.
# usage: wsl_regr.sh <label> <test-name-or-glob> ...
. "$HOME/vl-deps/env.sh"
cd "$HOME/verilator" || exit 1
export VERILATOR_ROOT="$PWD"
label="$1"; shift
out="$HOME/vl-work/regr_$label"; mkdir -p "$out"
pass=0; fail=0; skip=0; failed=""
start=$(date +%s)
for pat in "$@"; do
  for f in test_regress/t/$pat.py; do
    [ -e "$f" ] || { echo "no such test: $pat"; continue; }
    n=$(basename "${f%.py}")
    nice -n 19 "$f" > "$out/$n.log" 2>&1
    rc=$?
    if grep -q -E '^%Skip|==SKIP|skipped' "$out/$n.log" && [ $rc -eq 0 ] && ! grep -q 'PASSED' "$out/$n.log"; then
      skip=$((skip+1))
    elif [ $rc -eq 0 ]; then
      pass=$((pass+1))
    else
      fail=$((fail+1)); failed="$failed $n"
    fi
  done
done
echo "[$label] passed=$pass failed=$fail skipped=$skip  elapsed=$(( $(date +%s) - start ))s"
for n in $failed; do
  echo "--- FAILED: $n"
  grep -E '%Error|got=|exp=|mismatch|Missing|FAILED' "$out/$n.log" | cut -c1-200 | head -6
done
