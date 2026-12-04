# ODS: debug views for Verilator runs, around GTKWave

ODS reads what a Verilator flow already leaves behind and builds the debug
views that GTKWave alone does not have. Python standard library only. GTKWave
is driven through its Tcl interface: the system's GTKWave unchanged, or the
patched build in `../gtkwave` (2026-12-03). The patched build adds the `t`
key, Driver and Load on the signal menu, and a source window, all answered
by ODS ("The GTKWave session" below).

| Input | Made by |
|---|---|
| `V<top>.tree.json`, `.tree.meta.json` | `verilator --json-only` with the build's sources and options (the traffic flow's `make stems`) |
| `wave.vcd` | the simulation, run with tracing (with `verilator --x-prop`, branch `four-state`, it also has each four-state signal's mask of unknown bits) |
| `*.dat` | coverage runs (`--coverage`), merged and per test |
| simulation logs | the runs (assertion failures, `$error`, UVM reports) |
| UVM testbench sources | for the UVM topology and factory, and the source links of classes |
| `ovs_uvm_debug.jsonl` | a run built with `verilator --uvm-debug` (branch `ovs-uvm-debug`): the UVM data captured in the simulator |

## What it does

| Feature | Command line | HTML page | GTKWave |
|---|---|---|---|
| Driver tracing: drivers, loads, values at a time | `trace SIG --time T` | Drivers tab | double-click a signal; `ods::drivers`, `ods::loads`; patched: right-click > Driver / Load |
| Active driver: the one assignment behind a value, its decisions and inputs | `driver SIG --time T [--loads]` | Why tab | patched: select a signal and press `t`; `ods::trace SIG` |
| Cause chain: which assignment set a value, the decisions on its path, and back through time | `why SIG --time T` | Why tab, Back/Forward | `ods::why SIG` (at the marker); patched: trace again from the source window, Back |
| Source to wave | `src2wave FILE:LINE` | click a name in the source | `ods::src FILE:LINE` |
| Wave to source | `wave2src SIG` | double-click a signal; driver links | patched: `t` opens the source window at the driving line, with every signal's value at the marker, following the marker; rtlbrowse (`make browse`, module level) |
| Fan-in / fan-out | `cone SIG [--out]` | Schematic tab (cone modes) | drivers' inputs groups; patched: Driver / Load |
| Schematic | | Schematic tab: ports, processes, instances, nets | |
| Assertions: attempts, pass, fail, vacuous, checked against the log | `assertions` | Assertions tab, attempt lanes | |
| Coverage explorer | `coverage DAT...` | Coverage tab, hit counts on source lines | |
| UVM: topology, factory, sequences, messages (from sources and log) | `uvm --log ... --uvm-src ...` | UVM and Log tabs | |
| UVM from the simulator: factory overrides, conflicts and replacement chains; run-time topology; sequence tree, items, arbitration, locks | `uvm-debug FILE VIEW` | UVM tab, item / sequence / lock / phase lanes | |
| UVM config and resource databases, lookup tracing | `uvm-debug FILE config\|resources\|lookups` | Resources tab | |
| Transactions, linked to waveform and source | | Transactions tab, lanes: click a transaction | |
| Unified verification database: one indexed file per run | `db build\|info\|search\|value\|query` | `html --db` | |
| Checkpoints and replay (time travel, what-if) | `replay-build`, `replay-run` | Time travel tab | |
| Enum names on state signals | | yes | yes (the scripts install them) |
| X values of a four-state (`--x-prop`) run | every command; `xmerge IN OUT` writes a VCD with x bits | yes | open the `xmerge` output |

## Quick start (traffic controller flow)

From `nemotron/projects/traffic_controller/sim/verilator`, after
`make run-simple-trace` (writes `wave.vcd`):

```
make ods            # netlist JSON + ods_debug.html (open it in a browser)
make ods-gtkwave    # GTKWave with the ODS session script
make ods-replay     # checkpoints of the DUT for time travel
```

By hand:

```
ODS=path/to/verilator-uvm/ods/ods.py
J=~/.cache/traffic_vl/stems_tb_simple/Vsim_top.tree.json
python3 $ODS trace    --tree $J --vcd wave.vcd dut.state_q --time 355ns --tcl trace.tcl
python3 $ODS why      --tree $J --vcd wave.vcd dut.state_q --time 355ns
python3 $ODS src2wave --tree $J --vcd wave.vcd traffic_controller.sv:170
python3 $ODS assertions --tree $J --vcd wave.vcd --log run_simple.log
python3 $ODS html     --tree $J --vcd wave.vcd --log run_simple.log \
        --cov coverage/merged.dat coverage/simple.dat coverage/uvm.dat --out ods_debug.html
gtkwave -S trace.tcl wave.vcd
```

Signal names can be full paths or unique suffixes (`dut.state_q`). Times are
waveform units or with a unit (`355ns`, `1.2us`).

## The GTKWave session

`ods.py gtkwave --tree J --vcd wave.vcd --out ods_session.tcl` writes a
startup script (`gtkwave -S ods_session.tcl wave.vcd`; `make ods-gtkwave`).
The script holds the design's fan-in, fan-out and source locations as Tcl
arrays, defines the `ods::` commands, and hooks GTKWave's Tcl callback
variables. A signal-tree double-click adds the inputs of the signal's
drivers, and enum names are installed as signals are added. With the
patched GTKWave it also answers:
- the `t` key: `gtkwave::cbTraceDriver`, which runs `ods::trace`;
- Driver and Load: `cbShowDrivers` and `cbShowLoads`, which run
  `ods::neighbours`;
- a marker move while the source window shows a traced driver:
  `cbTraceDriverView`, which runs `ods::trace ... view`, so only the source
  window and the message change.

Answers go back through `gtkwave::showSource` and `gtkwave::showStatus`.

The answers about a time come from `ods.py serve`, started at the first
question. It loads the netlist and the waveform once (about 2 s on the
traffic run) and then answers each question in about 1 ms. If it cannot
start, each question runs `ods.py driver` instead, which loads both again
(about 3 s). File > Reload stops the helper, so the next answer uses the new
waveform.

The stock GTKWave, with Tcl 8.6.17, loses every second value of its callback
variables. It sets them with `Tcl_SetVar(TCL_LIST_ELEMENT)`, which leaves a
variable that already has a value undefined. So with the stock GTKWave the
session unsets each variable after reading it and keeps its traces
(`ods::cbval`). The patched GTKWave sets them another way.
`tests/test_gtkwave_session.py` runs the session's Tcl against a stub of
GTKWave, in a tclsh built from `tests/tclsh_elem.c` that sets variables the
way the stock GTKWave does.

## How the cause chain works

For a change of a signal at time T, ODS re-runs the process that drives it
with the waveform's values: for a clocked process the values just before the
edge, for combinational logic the values at T. The assignment that executes
last for the signal is the cause; the if/case decisions on its path and the
sources' values are shown, and the chain continues with the source that
changed last. When the values before an edge do not give the new value but
the inputs that changed in the same time step do (with the logic between them
and the flip-flop recomputed), the change is reported as a race between the
code that changed those inputs and the clock edge.

Code with delays and event controls (testbench `initial` blocks, tasks)
cannot be re-run from a time point; its assignments are matched by value and
marked so.

## Assertions

Concurrent assertions are found in the sources and evaluated from the
waveform, attempt by attempt, with values sampled before each clock edge:
`[@(edge clk)] [disable iff (e)] seq [|-> or |=> seq]`, where a sequence is
booleans joined by `##N`, `##[m:n]` or `##[m:$]`, and booleans use
SystemVerilog operators and `$rose`, `$fell`, `$stable`, `$changed`, `$past`,
`$onehot`, `$onehot0`, `$countones`, `$isunknown`. Results are compared with
the failures in the log; other property forms show their log failures only.

## UVM debug data from the simulator

A Verilator built from branch `ovs-uvm-debug` has the option `--uvm-debug`.
The UVM 2020.3.2 package carries hooks that only this option compiles in; the
run then writes `ovs_uvm_debug.jsonl` (`+OVS_UVM_DEBUG_FILE=PATH` to choose
the file, `+OVS_UVM_DEBUG=0` to turn it off): one JSON record per line, with
the kind in `"k"` and the time in ns in `"t"`.

```
verilator --binary --uvm-debug +incdir+$VERILATOR_ROOT/test_regress/t/uvm \
    $VERILATOR_ROOT/test_regress/t/uvm/uvm_pkg_all_v2020_3_2_nodpi.svh tb.sv
obj_dir/Vtb +UVM_TESTNAME=my_test
python3 ods.py uvm-debug ovs_uvm_debug.jsonl factory        # or: summary, trace --name T,
python3 ods.py uvm-debug ovs_uvm_debug.jsonl sequences      #   topology, items, arbitration,
python3 ods.py uvm-debug ovs_uvm_debug.jsonl lookups --name knob   # locks, config, resources,
python3 ods.py html --uvm-debug ovs_uvm_debug.jsonl --uvm-src tb.sv --out uvm.html  # messages, phases
```

`html` takes `--uvm-debug` with or without `--tree`/`--vcd`; with neither, the
page shows only the UVM data, in picoseconds. Message source files that can be
found (next to the capture, the current directory or their parents) are
embedded, so log lines and driver messages link to their lines.

- **Factory:** each override call with its outcome and how often the final
  table used it; findings (kept, replaced, identical, duplicate, late,
  shadowed, unused, chain, loop); every requested type with what was made and
  through which chain of overrides; `trace --name` follows one type or path.
- **Topology:** the component tree at the end of elaboration with ports,
  connections, analysis writes and counters, phases and objections.
- **Sequences:** the tree (parent and children), each item's request, grant,
  send and done, the arbitration decisions with the competing requests, locks
  and grabs. In the waveform, an item lane per sequencer, sequence lanes,
  lock lanes and phase lanes. A driver's messages are attached to the items
  its sequencer had handed out when it printed them.
- **Resources tab:** the config DB (every set and get, failed gets
  optional), the resource pool at the end with readers and writers, and every
  lookup; pick a field, or click a row, to trace it in time order.
- **Transaction correlation:** click a transaction (lane or list): it is
  selected and outlined, the cursor goes to its start and the view zooms to
  it; a signal stream's signals are added and selected; the details list
  links to the item's class and sequence source and to its driver messages.
  "In flight at the cursor" lists every stream's transaction at the cursor.

## The unified verification database

`ods.py db build --out run.vdb` imports a run (any of `--tree`, `--vcd`,
`--log`, `--cov`, `--uvm-debug`, `--uvm-src`) into one SQLite file: scopes,
types, signals, source files and lines, drivers, every value change (indexed by
signal and time), assertions, coverage points, transaction streams, messages,
and the UVM capture (every record, plus tables for components, connections,
sequences, items, overrides, creations, conflicts, config, resources,
lookups and phases). A full-text index (FTS5, trigram tokenizer when SQLite
has it: substring search) covers every name. A missing input file is an
error.

```
python3 ods.py db build --out run.vdb --tree $J --vcd wave.vcd --log run.log --uvm-debug ovs_uvm_debug.jsonl
python3 ods.py db info   run.vdb                 # inputs, tables, build timing
python3 ods.py db search run.vdb seq_item --kind uvm_component
python3 ods.py db value  run.vdb dut.state_q 405ns
python3 ods.py db query  run.vdb "select sqr, count(*) from uvm_items group by sqr"
python3 ods.py html --db run.vdb --out page.html  # inputs recorded in the database
python3 ods.py uvm-debug --db run.vdb sequences
```

Measured (`tests/test_uvm_debug.py`, `ODS_BENCH=1`): 20,000 signals, 2 million
value changes and 250,403 UVM records give a 162 MB database built in 14.7 s,
opened in 73 ms; the slowest of five searches takes 7.3 ms and a value lookup
0.2 ms.

## Four-state runs (`--x-prop`)

A Verilator built from branch `four-state` simulates X with `--x-prop
optimistic` or `--x-prop pessimistic`. Its VCD dumps each four-state signal
`s` twice: the value bits as `s` (an X bit shows 0) and the unknown bits as
`s__Vxp` (1 = X). ODS puts them back together:

- Every command (and so the page, the database and the GTKWave session's
  helper) merges the masks when it loads a VCD (`Wave(path)`;
  `Wave(path, xmerge=False)` keeps them apart), so values show x bits and
  the `__Vxp` signals are not listed. GTKWave itself shows the masks as
  separate signals unless it opens the `xmerge` output.
- `ods.py xmerge wave.vcd wave_x.vcd` writes a merged copy for GTKWave. It
  streams the file, so size is no problem; a mask whose signal is missing is
  kept as it is.
- `why` and `driver` say when a value is the one the run starts with: "no
  assignment had run yet", with "X: nothing has written it" for an X. The
  value a dump starts with is not taken as a clock edge.

```
python3 ods.py xmerge wave.vcd wave_x.vcd     # wrote wave_x.vcd: 68 signals given their x bits
python3 ods.py why --tree $J --vcd wave.vcd dut.state_q --time 3ns
```

## Time travel by checkpoints

Verilator cannot save a model built with `--timing`, which testbenches need.
`replay-build` therefore replays one synthesizable instance (normally the
DUT) on its own: it extracts the instance's inputs from the VCD, builds the
module with `--savable --trace` and a generated harness, replays the run,
saves a checkpoint every `--every`, and checks the replay against the
recorded outputs. Inputs that change at a clock edge are tried both after and
before the edge; the order that reproduces the recording is kept (and if it
is "before", the testbench races with the clock).

`replay-run --goto T` restores the checkpoint before T and re-simulates to T
with every signal of the module traced (`window.vcd`); `--force
PORT=VALUE@TIME` changes an input from a time on (what-if) and reports where
the outputs first differ from the recorded run.

## Limits

- VCD only (as the flow writes); the whole waveform is read into memory.
- One driver statement per assignment; bit-level slices of a signal are traced
  as the whole signal.
- Class-based code (UVM drivers writing through virtual interfaces) is not in
  the netlist model, so such signals show no drivers.
- Without a `--uvm-debug` capture, UVM topology and factory come from the
  sources and the log, not from the running testbench (the DPI-free UVM
  ignores `+UVM_*` tracing options and `+uvm_set_config_*`). The capture needs
  the UVM 2020.3.2 package of branch `ovs-uvm-debug`. The UVM views are built
  after the run; they do not refresh during it.
- Transactions have no protocol decoders (AXI, APB and the rest).
- Schematics are block level (processes and instances), not gate level.

## Files

```
ods.py                  command line
odslib/vcd.py           VCD reader
odslib/xmerge.py        four-state (--x-prop) VCDs: masks merged into x bits, in memory or file to file
odslib/netlist.py       design model from the --json-only netlist
odslib/evaluate.py      expression and process evaluation; causes of a change
odslib/analysis.py      tracing, cones, cause chains, source lookups
odslib/sva.py           assertion finder, property parser and evaluator
odslib/coverage.py      coverage .dat reader
odslib/uvm.py           UVM log and source reader
odslib/uvmdebug.py      the simulator's UVM capture (--uvm-debug): views, streams, text reports
odslib/vdb.py           the unified verification database (SQLite): build, search, values
odslib/txn.py           transaction streams
odslib/gtkwave.py       GTKWave Tcl scripts: one-shot scripts and the session
odslib/viewer.py        HTML page builder; viewer/ods_viewer.{html,js}
odslib/replay.py        checkpoint replay; replay/ods_replay.cpp.in
tests/test_ods.py       unit tests (python3 -m unittest discover -s tests)
tests/test_gtkwave_session.py   the GTKWave session's Tcl against a stub of GTKWave
tests/test_uvm_debug.py the UVM capture, the database (and its scale benchmark: ODS_BENCH=1), the page data
tests/data/             a --uvm-debug capture and the test bench that wrote it
tests/tclsh_elem.c      a tclsh with setvar_elem (sets a variable as the stock GTKWave does)
```

The patched GTKWave and its GUI test are in `../gtkwave`.
