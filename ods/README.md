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
| `wave.vcd` | the simulation, run with tracing |
| `*.dat` | coverage runs (`--coverage`), merged and per test |
| simulation logs | the runs (assertion failures, `$error`, UVM reports) |
| UVM testbench sources | for the UVM topology and factory |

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
| UVM: topology, factory, sequences, messages | `uvm --log ... --uvm-src ...` | UVM and Log tabs | |
| Transactions | | Transactions tab, lanes | |
| Checkpoints and replay (time travel, what-if) | `replay-build`, `replay-run` | Time travel tab | |
| Enum names on state signals | | yes | yes (the scripts install them) |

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
- UVM topology and factory come from the sources and the log, not from the
  running testbench (the DPI-free UVM ignores `+UVM_*` tracing options and
  `+uvm_set_config_*`).
- Schematics are block level (processes and instances), not gate level.

## Files

```
ods.py                  command line
odslib/vcd.py           VCD reader
odslib/netlist.py       design model from the --json-only netlist
odslib/evaluate.py      expression and process evaluation; causes of a change
odslib/analysis.py      tracing, cones, cause chains, source lookups
odslib/sva.py           assertion finder, property parser and evaluator
odslib/coverage.py      coverage .dat reader
odslib/uvm.py           UVM log and source reader
odslib/txn.py           transaction streams
odslib/gtkwave.py       GTKWave Tcl scripts: one-shot scripts and the session
odslib/viewer.py        HTML page builder; viewer/ods_viewer.{html,js}
odslib/replay.py        checkpoint replay; replay/ods_replay.cpp.in
tests/test_ods.py       unit tests (python3 -m unittest discover -s tests)
tests/test_gtkwave_session.py   the GTKWave session's Tcl against a stub of GTKWave
tests/tclsh_elem.c      a tclsh with setvar_elem (sets a variable as the stock GTKWave does)
```

The patched GTKWave and its GUI test are in `../gtkwave`.
