# Tool usage guide

Last updated: 2026-12-04.

How to use the tools set up in this work: Verilator 5.055 devel (built from
source), GTKWave 3.3.126 (the system's, and a patched build with driver
tracing) with the ODS debug views, UVM 2020.3.2, the helper tools and
scripts, and the traffic controller flow that ties them together.
What was changed and why is in `TOOL_UPDATES.md`; status, open issues and the
Verilator branches are in `PROGRESS.md`.

1. [Where the tools are](#1-where-the-tools-are)
2. [Shell setup](#2-shell-setup)
3. [Verilator](#3-verilator)
4. [The traffic controller flow](#4-the-traffic-controller-flow)
5. [GTKWave](#5-gtkwave)
6. [ODS debug views](#6-ods-debug-views)
7. [UVM](#7-uvm)
8. [Coverage](#8-coverage)
9. [Helper tools and scripts](#9-helper-tools-and-scripts)
10. [Common tasks](#10-common-tasks)
11. [Pitfalls](#11-pitfalls)

## 1. Where the tools are

Everything runs in WSL Ubuntu, without root.

| Tool | Version | Location |
|---|---|---|
| Verilator | 5.055 devel, with our fixes (branch `sva-or-reject`) | `~/verilator`, run in place: `~/verilator/bin/verilator`, `~/verilator/bin/verilator_coverage` |
| Verilator with `--uvm-debug` and `--x-prop` | The same plus `--uvm-debug` (branch `ovs-uvm-debug`) and four-state simulation, `--x-prop` (branch `four-state` on top of it); both pushed to the fork | `~/vl-ovs`, a second worktree of the clone with its own build: `~/vl-ovs/bin/verilator` with `VERILATOR_ROOT=~/vl-ovs` (sections 3 and 7) |
| Old Verilator (do not use) | 5.032 Ubuntu package | `/usr/bin/verilator`, `/usr/bin/verilator_coverage`: this is what plain `verilator` runs (see section 2) |
| Build helpers | autoconf, help2man, m4, bison, z3, LZ4 | `~/vl-deps` (load with `. ~/vl-deps/env.sh`); binaries in `~/vl-deps/root/usr/bin` |
| GTKWave | 3.3.126 Ubuntu package, unchanged | `/usr/bin/gtkwave`, with `rtlbrowse`, `vcd2fst`, `fst2vcd`, `twinwave` |
| GTKWave, patched | 3.3.126 with driver tracing: `z`/`f`/`t` keys, Driver and Load, a source window with values (section 5) | `~/vl-deps/gtkwave/bin/gtkwave`, built by `verilator-uvm/gtkwave/build.sh`; `make ods-gtkwave` and `make browse` use it when it is there |
| UVM | Accellera 2020.3.2 | Flattened packages shipped with Verilator in `~/verilator/test_regress/t/uvm/` (`uvm_pkg_all_v2020_3_2_nodpi.svh` used by the flows, `..._dpi.svh` with `v2020_3_2/dpi/uvm_dpi.cc`); full kit in `/home/jagadeesh/uvm` |
| wavetools | 0.1.3 (`wavediff`, `wavecat`) | `~/vl-deps/root/usr/bin` |
| ODS | 0.1.0 | `verilator-uvm/ods/ods.py` (Python 3 standard library only) |
| Scripts | | `verilator-uvm/scripts/` |
| Traffic controller flow | | `nemotron/projects/traffic_controller/sim/verilator` |

Paths from WSL: this folder is
`/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm`, and the
traffic flow is
`/mnt/c/Users/Jagadeesh/Documents/Default Project/nemotron/projects/traffic_controller/sim/verilator`.

## 2. Shell setup

In a WSL shell:

```bash
. ~/vl-deps/env.sh                            # helpers (adds ~/vl-deps/root/usr/bin to PATH)
export VERILATOR_ROOT=~/verilator
export PATH="$VERILATOR_ROOT/bin:$PATH"       # put 5.055 before the old /usr/bin/verilator
verilator --version                           # must say 5.055 devel
```

The Makefiles and scripts here set this up themselves; the `PATH` line matters
only when you type `verilator` or `verilator_coverage` by hand. Without it,
`verilator` is the packaged 5.032, which cannot compile UVM.

From Windows, run a command in WSL with

```powershell
wsl -d Ubuntu -- bash -c 'cd "/mnt/c/Users/Jagadeesh/Documents/Default Project/nemotron/projects/traffic_controller/sim/verilator" && make run-simple'
```

For anything longer, write the commands to a script file and run
`wsl.exe -d Ubuntu -- bash /home/jagadeesh/vl-work/script.sh`: quoting through
PowerShell is fragile, and Git Bash rewrites `/home/...` arguments into
Windows paths.

## 3. Verilator

### Compiling and running a design

```bash
$VERILATOR_ROOT/bin/verilator --binary --assert --trace --timescale 1ns/1ps \
    --top-module top -o simv --Mdir obj  pkg.sv rtl.sv tb.sv
obj/simv +trace
```

Options used in our flows:

| Option | Meaning |
|---|---|
| `--binary` | Build a complete simulator, no C++ `main` needed; implies `--timing` |
| `--timing` | Delays, event controls, `fork`/`join` (testbenches need it) |
| `--assert` | Compile assertions in; **without it every assertion is silently ignored** |
| `--trace` | Allow VCD dumping (written only when the design calls `$dumpvars`; our `sim_top.sv` does so with `+trace`) |
| `--coverage` | All coverage: line, branch, toggle, expression, FSM, covergroups (`--coverage-line` and so on for one kind) |
| `--json-only` | Write the elaborated design as JSON (`V<top>.tree.json`, `.tree.meta.json`) and stop; used by `json2stems.py` and ODS |
| `--savable` | Generate save/restore of the model state; **not allowed with `--timing` or `--coverage`**, so only for designs without testbench timing (ODS uses it for the DUT replay) |
| `--top-module`, `-o`, `--Mdir`, `-j N` | Top module, executable name, build directory, parallel compile jobs |
| `+define+NAME=V`, `+incdir+DIR`, `-GPARAM=V` | Defines, include directories, top-level parameter values |
| `-Wno-fatal`, `--CFLAGS -O0` | Warnings do not stop the build; unoptimized C++ (much faster to compile, dominates UVM builds) |

Run-time plusargs:

| Plusarg | Meaning |
|---|---|
| `+trace` | Write `wave.vcd` (our `sim_top.sv`) |
| `+verilator+error+limit+N` | Stop after N `$error`/assertion failures (the flows use 100000, so every failure is counted) |
| `+verilator+coverage+file+F` | Where to write coverage data |
| `+UVM_TESTNAME=`, `+UVM_VERBOSITY=`, `+UVM_NO_RELNOTES` | UVM test, verbosity, no release notes |

Note: with assertions on, the simulator exits with 0 even when assertions fail
(below the error limit). Judge a run by its log (`check_log.sh` in the traffic
flow), not by the exit code.

### One small test file

```bash
bash "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/scripts/wsl_runsv.sh" file.sv [extra verilator args]
```

Builds `file.sv` (top module `t`) with `--binary --assert` in
`~/vl-work/obj_<name>` and runs it. The experiments in `tests/` are run this
way.

### Four-state simulation (`--x-prop`)

The Verilator in `~/vl-ovs` (branch `four-state`) simulates X:

```bash
export VERILATOR_ROOT=~/vl-ovs
$VERILATOR_ROOT/bin/verilator --binary --trace --x-prop optimistic ... tb.sv
```

| `--x-prop` | An X `if` condition | An X `case` selector | An X `?:` condition |
|---|---|---|---|
| `off` (default) | two-state, as before | | |
| `optimistic` | takes the else branch (IEEE 1800) | items match as with `===`; `casez`/`casex` keep the wildcards of constant items; in a plain `case` a `z` item bit matches nothing | bits on which both arms agree keep their value, the others are X |
| `pessimistic` | everything the `if` assigns becomes X | everything the `case` assigns becomes X (also when an item that is not a constant has an X; a `?` in a `casez` item is no X) | all X |

An `if` or `case` that assigns no four-state variable (one that only calls
`$display`, say) behaves as with `optimistic` in both modes.

- What is X: variables that are neither initialized nor continuously
  driven, until their first write; unconnected inputs; a select past the end
  of a vector or an array. Top-level inputs driven from C++ are known.
- `$isunknown`, `===` and `!==` see X; `--stats` counts what was added
  (`XProp, mask variables` and so on).
- `--x-assign` no longer applies to four-state variables: an assigned X
  stays X, and its value bits (what C++ and `$display` read) are 0.
- With `--trace`, each four-state signal `s` is dumped as its value `s` (an X
  bit shows 0) and a mask `s__Vxp` (1 = unknown). Merge them before opening
  the VCD in GTKWave; the ODS commands merge them themselves:

  ```bash
  python3 "$ODS" xmerge wave.vcd wave_x.vcd    # each s__Vxp becomes x bits of s
  gtkwave wave_x.vcd
  ```

- Not yet covered: Z as a value of its own (it reads as X), unpacked array
  elements, class and interface members, variables inside functions and
  tasks (a call returns X when an argument has an X bit), X in `$display`
  (prints 0), edges to and from X (an X-to-0 change is no `negedge`),
  `case inside` and `case matches`, and a `casex` item that is not a
  constant or a `casez` one holding a `z` (with `optimistic`, an X selector
  bit reads as 0 in that statement).
- Lint without `--x-prop`: with it, Verilator does not report incompletely
  covered `case` statements (CASEINCOMPLETE) whose selector can be X, nor
  overlapping items (CASEOVERLAP) of a `casex` or of a statement with an X
  item.

### Rebuilding Verilator after a source change

```bash
. ~/vl-deps/env.sh && cd ~/verilator && export VERILATOR_ROOT=$PWD
make -C src opt                               # incremental, about 20-35 s
# or, gently (one job, low priority; log in ~/vl-work/build_opt.log):
bash "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/scripts/wsl_build.sh"
```

A first build from scratch: `scripts/wsl_deps.sh` (download and unpack the
helper packages), `scripts/wsl_env.sh` (write `~/vl-deps/env.sh`),
`scripts/wsl_configure.sh` (`autoconf` and `./configure`), then
`scripts/wsl_build.sh` (about 22 minutes single-threaded).

### Regression tests

```bash
cd ~/verilator && export VERILATOR_ROOT=$PWD
test_regress/t/t_assert_goto_rep.py                     # one test
HARNESS_UPDATE_GOLDEN=1 test_regress/t/t_cover_fsm_two_proc_multi.py  # rewrite its golden .out
bash ".../verilator-uvm/scripts/wsl_regr.sh" mylabel 't_assert_*' 't_property_*'
```

`wsl_regr.sh LABEL TEST-OR-GLOB...` runs the tests one by one, prints passed,
failed and skipped counts and the first lines of each failure; logs go to
`~/vl-work/regr_LABEL`. Before committing Verilator changes run the style
checks (`t_dist_*`); a new file must be known to git first (`git add -N`).
Source lines are limited to 99 columns (`.clang-format`; clang-format itself
is not installed in WSL).

### Branches, patches, pushing

The clone is on `sva-or-reject` (all nine fixes). The worktree `~/vl-ovs` is
on `four-state` (`--x-prop`), on top of `ovs-uvm-debug` (`--uvm-debug`), on
top of the nine; both are pushed (2026-12-04). Rebuild it with
`nice -n 19 ionice -c3 make -C src opt -j2` (WSL has 4 GB). `PROGRESS.md`
lists every branch, which are pushed, and how to restore the fixes on a fresh
clone (`git am` the files in `patches/` in order). Commit from WSL git; push
from Windows git, which has the credentials (a push from WSL hangs):

```bash
git -C "//wsl.localhost/Ubuntu/home/jagadeesh/verilator" -c safe.directory='*' push
```

Windows git's `status` over `\\wsl.localhost` lists thousands of files with
mode changes (it cannot read executable bits): these are not real changes.

### Feature probes

`scripts/wsl_probes.sh` lints 54 one-construct SystemVerilog files in
`~/vl-work/probes` and lists which constructs are accepted.

## 4. The traffic controller flow

`nemotron/projects/traffic_controller/sim/verilator`, Linux/WSL `make`.
Builds go to `~/.cache/traffic_vl` (outside the project: `make` cannot handle
the space in `Default Project`).

### Make targets

| Target | What it does | Writes |
|---|---|---|
| `make run` | UVM testbench (`top_tb`), assertions on | `run_uvm.log` |
| `make run-trace` | Same, with a waveform | `run_uvm.log`, `wave.vcd` |
| `make run-simple` | Testbench without UVM (`tb_simple`, tests 1 to 6) | `run_simple.log` |
| `make run-simple-trace` | Same, with a waveform | `run_simple.log`, `wave.vcd` |
| `make run-sva-selftest` | Checks the assertions themselves, without the DUT: each of SVA_A13 to SVA_A29 must fail exactly once, on its bad input | `run_sva_selftest.log` |
| `make coverage` | Coverage builds and runs of both testbenches, merged, with reports | `coverage/` (see section 8) |
| `make cov-simple`, `make cov-uvm`, `make cov-report` | The three steps of `coverage` one by one | |
| `make stems` | `--json-only` netlist and `design.stems` (for `browse` and ODS) | `design.stems`, `~/.cache/traffic_vl/stems_<tb>/` |
| `make browse` | GTKWave with its source browser, on an FST copy of `wave.vcd` | `design.stems`, `wave_browse.fst` |
| `make ods` | The ODS debugger page for `wave.vcd` (section 6) | `ods_debug.html` |
| `make ods-gtkwave` | GTKWave with the ODS tracing session (the patched GTKWave when it is installed; section 5) | `ods_session.tcl` |
| `make ods-replay` | DUT checkpoints for time travel | `~/.cache/traffic_vl/ods_replay_<tb>/` |
| `make clean` | Remove `~/.cache/traffic_vl` | |
| `make help` | List the targets | |

Variables: `VERILATOR_ROOT` (default `~/verilator`), `UVM_TEST` (default
`traffic_test`), `UVM_VERB` (default `UVM_LOW`), `JOBS` (parallel compile
jobs, default 1), `ERROR_LIMIT` (default 100000), `BUILD_ROOT` (default
`~/.cache/traffic_vl`), `STEMS_TB` (`tb_simple`, the default, or `top_tb`:
the testbench that wrote `wave.vcd`, for `browse` and the `ods` targets),
`ODS` (path of `ods.py`).

`wave.vcd` is whichever traced run was last: after `make run-trace` use
`STEMS_TB=top_tb` with `browse` and the `ods` targets.

### run.sh

```bash
./run.sh                # UVM testbench with tracing, then open GTKWave
./run.sh --no-gui       # same, without GTKWave
./run.sh --simple       # tb_simple instead of the UVM testbench
./run.sh --browse       # open GTKWave with its source browser (FST copy)
```

### Pass or fail

Every run is judged by `check_log.sh` from its log: PASS only if it reached
`$finish`, no assertion failed, UVM reported no `UVM_ERROR` or `UVM_FATAL`,
there was no other simulator error, and `tb_simple` did not print
`TB_RESULT: FAIL`. The summary at the end of each `make run*` shows the counts.
Expected now: `run-simple` PASS with `TB_RESULT: PASS - 970 cycles, 0 errors`;
`run` PASS with the scoreboard at 646 checks, 0 errors and two expected UVM
warnings (`NO_DPI_USED`, `NO_VISIT_CHECK`); `run-sva-selftest` PASS with 17
expected failures.

## 5. GTKWave

```bash
gtkwave wave.vcd                       # open a waveform
gtkwave -S script.tcl wave.vcd         # run a Tcl script after loading
gtkwave -S script.tcl -W wave.vcd      # same, plus a Tcl command line on the terminal
gtkwave -t design.stems wave_browse.fst  # with the source browser (make browse)
```

Options: `-S FILE` runs a Tcl script after loading, `-T FILE` loads one at
startup, `-W` gives a Tcl command line on the terminal, `-R FILE` runs a
timer-driven script, `-t FILE` gives the stems file for the source browser,
`-a FILE` a save file, `-o` converts a VCD to FST on loading. A script can
also be run from the menu: File > Read Tcl Script File.

### Source browser (wave to source)

`make browse` (or `./run.sh --browse`) builds `design.stems` with
`json2stems.py` and an FST copy of `wave.vcd` (`wave_browse.fst`), because the
source browser refuses VCD. Then in GTKWave: select a signal, Search > Open
Source Definition, which starts `rtlbrowse` at the module. The simulations
still write VCD; the FST copy is for browsing only.

### Driver tracing in GTKWave (the ODS session)

`make ods-gtkwave` writes `ods_session.tcl` and opens GTKWave with it: the
patched build (`~/vl-deps/gtkwave/bin/gtkwave`) when it is installed, else
the `gtkwave` on the PATH (`GTKWAVE=/usr/bin/gtkwave` picks one). By hand:

```bash
python3 "$ODS" gtkwave --tree $J --vcd wave.vcd --out ods_session.tcl   # $ODS, $J: section 6
~/vl-deps/gtkwave/bin/gtkwave -S ods_session.tcl wave.vcd             # add -W for a Tcl command line
```

With the patched GTKWave (click in the waves first: that sets the marker):

| Where | Action | What happens |
|---|---|---|
| Waves | `z` / `Shift+Z` | Zoom in / out one step, centred on the marker |
| Waves | `f` | Full view: the whole run in the window |
| Waves | `t`, with a signal name selected | Traces that signal's driver at the marker: adds the signal and, under `-- driver of X`, the driver's inputs (highlighted), and opens the source window at the line that drives it at that time |
| Right-click a signal name | Driver | Adds the signals that drive it (fan-in) under `-- drivers of X`, highlighted; the source window shows where it is written |
| Right-click a signal name | Load | Adds the signals it drives (fan-out) under `-- driven from X`, highlighted; the source window shows where it is read |
| Right-click a signal name | Trace Driver at Marker | The same as `t` |
| Source window | (shows the source) | Every signal on the screen shows its value at the marker, in the waves' radix with enum names; the decisions on the path are marked and the driving line is highlighted |
| Source window | Move the marker | The values follow; a traced driver is traced again at the new time (line, decisions, note), with no rows added |
| Source window | Double-click a signal | Its driver at the marker, as `t` |
| Source window | `Backspace` (Back), `Esc` | The previous place; close |

Each answer also goes to the message label on the toolbar and the terminal,
for example `ods: traffic_controller.sv:391  timer_q = 14 (was 15), set at
1995000ps by always_ff @ traffic_controller.sv:385, on the clk_i edge`. The
answers come from `ods.py serve`, a helper process that loads the netlist and
the waveform once; `ods.py driver SIG --time T [--loads]` gives the same answer
on the command line.

With either GTKWave:

- **Double-click a signal** in the signal tree (bottom left): it is added to
  the waveform with the inputs of its drivers under a comment line (above the
  signal with the stock GTKWave, below it with the patched one).
- **Enum names**: state registers show `STATE_EW_GREEN` and so on instead of
  numbers, for every enum signal as it is added.
- **Tcl commands** (on the `-W` command line, or in a script):

| Command | Does |
|---|---|
| `ods::trace SIG [time]` | SIG's driver at the marker (or `time`): adds SIG and the driver's inputs and prints the source line, the decisions and the values (the patched GTKWave also shows the source window) |
| `ods::drivers SIG` | Add SIG and its drivers' inputs |
| `ods::loads SIG` | Add SIG and the signals it drives |
| `ods::why SIG [depth]` | Print the cause chain of SIG's value at the primary marker (runs `ods.py why`) |
| `ods::src FILE:LINE` | Add the signals of a source line, e.g. `ods::src traffic_controller.sv:170` |
| `ods::add "comment" {SIG ...}` | Add signals by name, without their `[msb:lsb]` |
| `ods::show TIME [span]` | Put the marker at TIME and zoom around it |

Names are full paths such as `sim_top.tb.dut.state_q`. GTKWave shows only
the last part of each name, so a comment line names the scope when the
added signals come from another instance.

The patched GTKWave: what it changes, the fixes to GTKWave itself, how to
build it (`verilator-uvm/gtkwave/build.sh`, no root) and its GUI test on a
virtual display are in `verilator-uvm/gtkwave/README.md`.

### One-shot scripts

`ods.py trace ... --tcl trace.tcl` and `ods.py src2wave ... --tcl src.tcl`
write scripts that add a signal with its drivers' inputs and loads (or the
signals of a source line), put the marker on `--time`, and show enum names:
`gtkwave -S trace.tcl wave.vcd`.

## 6. ODS debug views

ODS reads what the flow already writes: the `--json-only` netlist (from
`make stems`), `wave.vcd`, the run log, the coverage data and, for UVM, the
testbench sources. Details of how it works and its limits are in
`ods/README.md`.

In WSL, with the flow's files (after `make run-simple-trace` and `make stems`):

```bash
ODS="/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/ods/ods.py"
J=~/.cache/traffic_vl/stems_tb_simple/Vsim_top.tree.json     # stems_top_tb for the UVM run
cd ".../traffic_controller/sim/verilator"
```

### Commands

| Command | Example | Gives |
|---|---|---|
| `trace SIG` | `python3 "$ODS" trace --tree $J --vcd wave.vcd dut.state_q --time 355ns --tcl t.tcl` | Every assignment and port connection that writes SIG (grouped by process) and every block that reads it, with values at `--time`; `--tcl` also writes a GTKWave script |
| `why SIG` | `python3 "$ODS" why --tree $J --vcd wave.vcd dut.state_q --time 355ns --depth 6` | The cause chain: the assignment that gave SIG its value at that time, the if/case decisions on the way (with values), the sources, and back through earlier causes; a flip-flop that used inputs changed at the same clock edge is reported as a race |
| `src2wave FILE:LINE` | `python3 "$ODS" src2wave --tree $J --vcd wave.vcd traffic_controller.sv:170 --tcl s.tcl` | The signals of a source line in each instance (`--names` prints just the names) |
| `wave2src SIG` | `python3 "$ODS" wave2src --tree $J dut.timer_q` | Where SIG is declared, written and read |
| `cone SIG` | `python3 "$ODS" cone --tree $J dut.state_d --depth 3 [--out] [--through-flops]` | Fan-in (or fan-out) by levels |
| `driver SIG` | `python3 "$ODS" driver --tree $J --vcd wave.vcd dut.timer_q --time 2us [--loads]` | The one assignment behind SIG's value at that time: file and line, the value and the one before, when and by which process it was set, the decisions on its path with their values, and the inputs; `--loads`: where SIG is read. What the GTKWave session's `t` shows (`--tcl` gives it as a Tcl dict) |
| `serve` | `python3 "$ODS" serve --tree $J --vcd wave.vcd` | Answers `driver` requests on stdin, one per line, with the design and waveform loaded once; the GTKWave session starts it |
| `assertions` | `python3 "$ODS" assertions --tree $J --vcd wave.vcd --log run_simple.log` | Each concurrent assertion with attempts, passes, failures and vacuous successes evaluated from the waveform, and whether that matches the log |
| `coverage DAT...` | `python3 "$ODS" coverage coverage/merged.dat coverage/simple.dat coverage/uvm.dat --uncovered` | Hit/total per type, per instance and per file; `--uncovered` lists the points not hit |
| `uvm` | `python3 "$ODS" uvm --log run_uvm.log --uvm-src ../../uvm/*.sv ../../tb/top_tb.sv` | UVM component tree, TLM connections, sequences with start and end times, factory classes |
| `uvm-debug FILE VIEW` | `python3 "$ODS" uvm-debug ovs_uvm_debug.jsonl factory` | Views of the UVM data a `--uvm-debug` run captured (section 7): `summary`, `factory`, `trace --name TYPE_OR_PATH`, `topology`, `sequences`, `items`, `arbitration`, `locks`, `config`, `resources`, `lookups --name FIELD`, `messages`, `phases`; `--db RUN.vdb` reads it from a database |
| `db build` | `python3 "$ODS" db build --out run.vdb --tree $J --vcd wave.vcd --log run.log --cov coverage/merged.dat --uvm-debug ovs_uvm_debug.jsonl` | The unified verification database: the whole run in one SQLite file with a full-text index; a missing input is an error |
| `db info\|search\|value\|query` | `python3 "$ODS" db search run.vdb state_q` / `db value run.vdb dut.state_q 405ns` / `db query run.vdb "select ..."` | Inputs, tables and build timing; substring search over every name (`--kind signal`, `uvm_component`, ...); a signal's value at a time; any SQL |
| `gtkwave` | `python3 "$ODS" gtkwave --tree $J --vcd wave.vcd --out ods_session.tcl` | The GTKWave session script (section 5) |
| `html` | `make ods` | The debugger page (below) |
| `replay-build` | `make ods-replay` | DUT checkpoints (below) |
| `replay-run` | `python3 "$ODS" replay-run --dir DIR --goto 4355ns` | Restore a checkpoint and re-simulate (below) |
| `xmerge IN OUT` | `python3 "$ODS" xmerge wave.vcd wave_x.vcd` | For a `--x-prop` run (section 3): a VCD in which each `s__Vxp` mask has become the x bits of `s`, for GTKWave |

Every command takes `--json` for machine-readable output and `-h` for its
options. Signal names can be full paths or unique endings (`dut.state_q`).
Times are in waveform units (`355000`) or with a unit (`355ns`, `1.2us`).

Four-state waveforms (`--x-prop`): every command reads the masks itself, so
values show x bits. `why` and `driver` say when a value is the one the run
starts with ("no assignment had run yet", and "X: nothing has written it"
for an X), instead of naming an assignment that did not run.

### The debugger page

`make ods` writes `ods_debug.html`: one self-contained file (no network
access needed) for any browser. Options of `ods.py html` beyond the netlist
and waveform: `--log` (simulation logs), `--cov` (coverage files: the merged
one first, then one per test), `--uvm-src` (UVM sources), `--txn
NAME=SIG,SIG...[:idle=VALUE]` (transaction streams), `--checkpoints DIR`
(after `make ods-replay`), `--uvm-debug FILE` (a `--uvm-debug` capture; with
it, `--tree` and `--vcd` may be left out for a UVM-only page), `--db RUN.vdb`
(take the inputs recorded in a database).

| Area | Use |
|---|---|
| Waveform | Click: cursor (snaps to a nearby change). Click a name: select it. Double-click a name: its declaration. Ctrl+wheel: zoom; Shift+wheel or drag the time axis: pan; buttons for zoom, fit, previous and next change, radix, move and remove rows |
| Design tab | Instance tree; the selected instance's signals (double-click to add); run information |
| Assertions tab | Each assertion with its counts; click one to add its attempt lane (green pass, red fail, grey pending, red marks at failures) and its signals, and to jump to its first failure |
| Coverage tab | Per type, per test (points only that test hits), per file, per instance, FSM states and arcs, uncovered points by type; the Source view shows hit counts per line |
| UVM tab | Report counts, component tree, TLM connections, sequences (click: cursor to its start), factory classes. With a `--uvm-debug` capture: factory findings, overrides (outcome, use count, source), creations with their override chains, the run-time component tree with ports and counters, the sequence tree (click: zoom to it), arbitration per sequencer, locks, phases and objections |
| Resources tab | (needs a capture) Config DB sets and gets (failed gets optional), the resource pool with readers and writers, lookups; pick a field or click a row to trace that field in time order |
| Transactions tab | Streams (enum state registers automatically, `--txn` streams, UVM sequences, and with a capture the item, sequence, lock, write and phase lanes); click a stream for its lane and table; click a transaction, here or on its lane, to select it, move the cursor to its start and zoom to it, with its details (signals, class and sequence source, driver messages as `file:line` links); "In flight at the cursor" follows the cursor |
| Source | Click a name to add that instance's signal (hover shows its value); assertion lines are marked |
| Drivers | Drivers grouped by process with input values at the cursor, loads, buttons to add drivers' inputs or loads, fan-in schematic |
| Why | The assignment that set the selected signal's value at the cursor, the decisions, the sources; "why" on a source steps back to its cause |
| Schematic | Block diagram of the selected instance, or the fan-in or fan-out of the selected signal; drag to pan, wheel to zoom, click to go to source or select |
| Log | Simulation and UVM messages; filter by text and severity; click: cursor to that time; a `file:line` link (shown when that source is in the page) or a double-click opens the source |
| Time travel | Navigation history, bookmarks, checkpoints with the replay command for the cursor time |

Keys: Left and Right go to the previous and next change of the selected
signal; Up and Down select rows; `+`, `-` and `F` zoom in, out and to the whole
run; Delete removes a row; Alt+Left and Alt+Right go back and forward through
the navigation history. The page remembers your signal list and bookmarks per
waveform (browser storage).

To view the page inside the Claude desktop app's browser pane, which will not
open local files, serve the flow directory: the configuration `ods-viewer` in
`nemotron\.claude\launch.json` runs Python's `http.server` on
`127.0.0.1:8765`; open `http://localhost:8765/ods_debug.html`.

### Time travel by checkpoints

```bash
make ods-replay                                  # build the DUT replay and its checkpoints
R=~/.cache/traffic_vl/ods_replay_tb_simple
python3 "$ODS" replay-run --dir $R --goto 4355ns                  # values of every DUT signal there
python3 "$ODS" replay-run --dir $R --goto 4500ns --vcd window.vcd # window waveform from the checkpoint
python3 "$ODS" replay-run --dir $R --goto 4500ns \
    --force force_switch_i=1@4400ns --vcd whatif.vcd              # what-if: changed input
gtkwave whatif.vcd
```

`replay-build` takes the DUT's inputs from `wave.vcd`, builds the DUT alone
with `--savable`, replays the run, saves a checkpoint every `--every` (default
1000 ns) and checks the replay against the recorded outputs (it prints whether
inputs are applied after or before the clock edges; "before" means the
testbench races with the clock). `replay-run` restores the checkpoint before
`--goto`, re-simulates to `--until` (default `--goto`) with every DUT signal
traced, and with `--force PORT=VALUE@TIME` reports where the outputs first
differ from the recorded run. The whole testbench cannot be checkpointed:
Verilator rejects `--savable` together with `--timing`.

### ODS tests

```bash
cd "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/ods"
python3 -m unittest discover -s tests          # 39 tests
ODS_BENCH=1 python3 -m unittest tests.test_uvm_debug.VdbScaleTest -v   # large database benchmark
```

`tests/test_uvm_debug.py` (24 tests) checks the views of a `--uvm-debug`
capture (`tests/data`), the database built from it and the page data; its
scale test builds a synthetic database and checks that it opens in under
10 s and searches in under 1 s (small by default; `ODS_BENCH=1`: 2 million
value changes and 250,403 UVM records, 162 MB, built in 14.7 s, opened in
73 ms, searched in at most 7.3 ms).

Four tests use the traffic flow's `tb_simple` waveform and log (skipped, with
the reason, when `wave.vcd` is the UVM run's; `ODS_TRAFFIC_DIR` names another
folder with them). Four test the GTKWave session's Tcl in a tclsh against a
stub of GTKWave: they build one from `tests/tclsh_elem.c` (gcc and `tcl.h`,
from `tcl8.6-dev` or `~/vl-deps/root`), or take `ODS_TCLSH` or the `tclsh` on
the PATH. The GUI test of the patched GTKWave is separate:
`verilator-uvm/gtkwave/test` (23 checks on a virtual display).

## 7. UVM

- Run a test: `make run UVM_TEST=traffic_test UVM_VERB=UVM_MEDIUM` (traffic
  flow), or for the UVM bus testbench,
  `bash ~/vl-work/uvm_bus/run.sh [test-name] [plusargs]` (the copy in this
  folder is `uvm_bus/`; default test `dut_base_test`).
- The flows use the package without DPI (`uvm_pkg_all_v2020_3_2_nodpi.svh`).
  It runs every test, with two expected warnings (`NO_DPI_USED`,
  `NO_VISIT_CHECK`), but cannot read arbitrary command-line arguments:
  `+UVM_TESTNAME` and `+UVM_VERBOSITY` work, while `+uvm_set_config_int`,
  `+uvm_set_type_override`, `+UVM_PHASE_TRACE`, `+UVM_OBJECTION_TRACE` and
  `+UVM_CONFIG_DB_TRACE` are ignored (checked 2026-12-02).
- With DPI: compile `uvm_pkg_all_v2020_3_2_dpi.svh` instead, add `--vpi` and
  `$VERILATOR_ROOT/test_regress/t/uvm/v2020_3_2/dpi/uvm_dpi.cc` to the
  Verilator command (a scratch build on 2026-12-02 took 404 s and ran with 0
  UVM warnings). The command-line options above should then work; not tried.
- Constrained `randomize()` needs the z3 solver at run time; the traffic
  Makefile adds `~/vl-deps/root/usr/bin`, where it is, to `PATH`.
- UVM views without DPI: `ods.py uvm` and the page's UVM tab (section 6),
  from the log and the testbench sources.
- **UVM debug data from the simulator** (2026-12-03): a Verilator built from
  branch `ovs-uvm-debug` (worktree `~/vl-ovs`) has `--uvm-debug`. Compile the
  bundled UVM 2020.3.2 package (with or without DPI) with it, and the run
  writes `ovs_uvm_debug.jsonl`: factory overrides with their outcome and use
  counts, conflicts (late, shadowed, unused and the rest, also printed as
  `[OVS] factory ...` at the end), every creation with its override chain,
  the component tree with ports and connections, phases and objections,
  sequences with items, arbitration decisions with the waiting requests,
  locks and grabs, config/resource database sets, gets and lookups, messages
  and analysis writes. `+OVS_UVM_DEBUG_FILE=PATH` names the file and
  `+OVS_UVM_DEBUG=0` turns it off; without the option the hooks are compiled
  out. View it with `ods.py uvm-debug` or `ods.py html --uvm-debug` (section
  6). Example:

  ```bash
  . ~/vl-deps/env.sh && export VERILATOR_ROOT=~/vl-ovs
  $VERILATOR_ROOT/bin/verilator --binary --uvm-debug -Wno-fatal +incdir+$VERILATOR_ROOT/test_regress/t/uvm \
      $VERILATOR_ROOT/test_regress/t/uvm/uvm_pkg_all_v2020_3_2_nodpi.svh my_tb.sv
  obj_dir/Vmy_tb +UVM_TESTNAME=my_test
  python3 "$ODS" uvm-debug ovs_uvm_debug.jsonl summary
  ```

## 8. Coverage

`make coverage` (or `cov-simple`, `cov-uvm`, then `cov-report`) builds both
testbenches with `--coverage` (`coverage.vlt` leaves the UVM library out),
runs them and writes into `coverage/`:

| File | Content |
|---|---|
| `simple.dat`, `uvm.dat` | Coverage data per testbench |
| `merged.dat` | Both merged |
| `report.txt` | Summary per coverage type and per instance |
| `annotated/` | Sources with hit counts on each line |
| `merged.info` | The same data in lcov format |
| `run_simple.log`, `run_uvm.log` | The coverage runs' logs |

By hand, always with the 5.055 tool (plain `verilator_coverage` is 5.032):

```bash
VC=$VERILATOR_ROOT/bin/verilator_coverage
$VC --write merged.dat simple.dat uvm.dat        # merge
$VC --report summary,hier merged.dat              # summary and per instance
$VC --annotate annotated merged.dat               # annotated sources
$VC --write-info merged.info merged.dat           # lcov
$VC --rank simple.dat uvm.dat                     # how much each test adds (points, rank)
```

Interactive: the Coverage tab of the ODS page, or
`ods.py coverage coverage/merged.dat coverage/simple.dat coverage/uvm.dat --uncovered`.

## 9. Helper tools and scripts

| Tool | Use |
|---|---|
| `wavediff A B` | Compare two waveforms (VCD or FST) by signal name and value; exit 0 identical, 1 different. `--start`/`--end` limit the time range |
| `wavecat FILE` | Print or export a waveform; `--names --sort` lists the signals |
| `vcd2fst IN.vcd OUT.fst`, `fst2vcd` | Convert between VCD and FST (GTKWave's tools) |
| `scripts/vcd_peek.py FILE T0 T1 SCOPE SIG...` | Value changes of chosen signals between two times, as a table |
| `scripts/json2stems.py TREE.json META.json OUT.stems` | GTKWave stems file from Verilator's `--json-only` output (a copy runs in the traffic flow) |
| `scripts/wsl_runsv.sh`, `wsl_regr.sh`, `wsl_build.sh`, `wsl_probes.sh` | Section 3 |
| `scripts/wsl_deps.sh`, `wsl_env.sh`, `wsl_configure.sh` | Set up the build helpers and configure Verilator (first build only) |

## 10. Common tasks

| Task | Steps |
|---|---|
| Run the simple testbench and debug it | `make run-simple-trace`, `make ods`, open `ods_debug.html` |
| Why does a signal have a value at some time | Page: select it, put the cursor there, Why tab; or `ods.py why ... --time T` |
| Who drives a signal | Page: Drivers tab; patched GTKWave: select it, `t` (the driver at the marker, with its source line), or right-click > Driver / Load; any GTKWave session: double-click it in the signal tree; or `ods.py trace` / `ods.py driver SIG --time T` |
| Which assertion failed, when, and on what values | Page: Assertions tab (lane and signals); log: `check_log.sh` summary; `ods.py assertions` |
| What is not covered | `make coverage`, then the page's Coverage tab or `ods.py coverage ... --uncovered` |
| Look at the UVM run | `make run-trace`, then `make ods STEMS_TB=top_tb`; or `ods.py uvm --log run_uvm.log --uvm-src ...` |
| Re-simulate the DUT from a point with a changed input | `make ods-replay`, then `ods.py replay-run --dir ... --goto T --force PORT=VALUE@T2 --vcd whatif.vcd` |
| Compare two waveforms | `wavediff a.vcd b.vcd` |
| Try a new SystemVerilog construct | Write a small `module t`, run `scripts/wsl_runsv.sh file.sv` |

## 11. Pitfalls

- **`verilator` on `PATH` is the old 5.032.** Use `$VERILATOR_ROOT/bin/...`
  or put `~/verilator/bin` first (section 2).
- **Without `--assert`, assertions are ignored** with no message.
- **Exit code 0 does not mean the run passed** when assertions fail; read
  the log.
- **Spaces in paths:** `make` cannot use `.../Default Project/...` for build
  directories, so builds live in `~/.cache/traffic_vl`.
- **WSL `/tmp` is a 2 GB in-memory file system**; build large things under
  `~`. `/tmp/traffic_vl` is owned by root and cannot be removed without sudo;
  leave it.
- **Editing WSL files from Windows** (`\\wsl.localhost\...`) drops the
  executable bit: `chmod +x` test scripts afterwards.
- **A comment starting with the word `verilator`** is read as a directive
  (`BADVLTPRAGMA`).
- **Testbenches should drive the DUT with nonblocking assignments** (`<=`) at
  clock edges. A blocking write right after `@(posedge clk)` races with the
  DUT's `always_ff` at the same edge (`tb_simple` did this until 2026-12-02;
  ODS reports such updates as races).
- **Waveforms are VCD**; FST only as the copy for GTKWave's source browser.
- **GTKWave's Tcl callback variables lose every second value with Tcl
  8.6.17** (`Tcl_SetVar` with `TCL_LIST_ELEMENT` on a set variable leaves it
  undefined). The patched GTKWave sets them another way; a script for the
  stock GTKWave must unset the variable after reading it (the ODS session's
  `ods::cbval` does).
- **`t` and the source window's values need the marker:** click in the
  waves first. Without a marker `t` says so, and `z` zooms around the middle
  of the window instead.
- **`--savable`** excludes `--timing` and `--coverage`.
- **The page and ODS hold the whole waveform in memory**; fine for these
  runs, not for very large ones.
