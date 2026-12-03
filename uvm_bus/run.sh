#!/bin/bash
# Verilate, build and run the UVM bus testbench with the Verilator checkout in $HOME/verilator.
# usage: run.sh [uvm-test-name] [extra simulation plusargs...]
. "$HOME/vl-deps/env.sh"
export VERILATOR_ROOT="$HOME/verilator"
UVM="$VERILATOR_ROOT/test_regress/t/uvm"
cd "$(dirname "$0")" || exit 1
TEST="${1:-dut_base_test}"
shift 2>/dev/null

start=$(date +%s)
nice -n 19 "$VERILATOR_ROOT/bin/verilator" --binary -j 1 --assert --CFLAGS -O0 -Wno-fatal \
  --timescale 1ns/1ps --top-module tb_top -o simv \
  +incdir+"$UVM" +incdir+tb \
  "$UVM/uvm_pkg_all_v2020_3_2_nodpi.svh" \
  rtl/dut.sv tb/bus_if.sv tb/bus_agent_pkg.sv tb/dut_env_pkg.sv tb/dut_test_pkg.sv tb/tb_top.sv \
  > verilate.log 2>&1
rc=$?
echo "verilate+build exit=$rc  elapsed=$(( $(date +%s) - start ))s"
echo "--- Verilator errors"
grep -E '^%Error' verilate.log | sed -E 's#(tb|rtl)/##' | cut -c1-230 | sort | uniq -c | sort -rn | head -40
echo "--- warning codes (count)"
grep -o -E '^%Warning-[A-Z0-9_]+' verilate.log | sort | uniq -c | sort -rn | head -20
echo "--- C++ compile errors"
grep -E ' error: ' verilate.log | cut -c1-230 | head -10
if [ $rc -ne 0 ]; then
  echo "--- context of the first error"
  grep -n -m1 -E '^%Error' verilate.log | cut -d: -f1 | { read n; [ -n "$n" ] && sed -n "${n},$((n+7))p" verilate.log | cut -c1-230; }
  exit $rc
fi

start=$(date +%s)
obj_dir/simv +UVM_TESTNAME="$TEST" +UVM_NO_RELNOTES +verilator+error+limit+1000 "$@" > "sim_$TEST.log" 2>&1
rc=$?
echo "simulation exit=$rc  elapsed=$(( $(date +%s) - start ))s"
echo "--- assertion failures by message"
grep 'Assertion failed' "sim_$TEST.log" | sed -E 's/.*Assertion failed in [^:]*: //' | sort | uniq -c | sort -rn | head -10
echo "--- UVM and simulator messages (tail)"
grep -v 'Assertion failed' "sim_$TEST.log" | grep -E 'UVM_(INFO|WARNING|ERROR|FATAL)|TEST (PASSED|FAILED)|checked=|\$finish|\$stop|%Error|%Warning|Aborted|Segmentation|Verilator:' | cut -c1-210 | tail -28
