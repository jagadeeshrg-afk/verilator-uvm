# OpenVerify Suite PRD: progress tracker

Last updated: 2026-12-03.

Tracks progress against the OpenVerify Suite PRD (version 1.0, draft):
`C:\Users\Jagadeesh\Documents\features of verilator 1.docx`. OpenVerify
Simulator (OVS) is built on Verilator 5.055 devel and OpenDebug Studio (ODS)
on GTKWave 3.3.126. Details of the Verilator work are in `PROGRESS.md` and
`TOOL_UPDATES.md` in this folder.

**Status legend**
- **Met**: the acceptance criteria are satisfied.
- **Partial**: part of it works, or it exists in upstream Verilator but has
  not been run in our flows yet.
- **Not started**: nothing is available and no work has been done.

To update: change the Status and Evidence cells, the summary counts, and the
date above.

## Summary

| Area | Requirements | Met | Partial | Not started |
|---|---|---|---|---|
| Simulator (OVS) | 18 | 4 | 4 | 10 |
| Debugger (ODS) | 22 | 10 | 10 | 2 |
| Unified verification database | 1 | 0 | 0 | 1 |
| **Total** | **41** | **14** | **14** | **13** |

What exists comes from upstream Verilator and GTKWave, plus our own work:
- **Assertion fixes:** four in Verilator's assertion engine: two goto
  fixes (`ef1f00b`, `08d3db8`, pushed to the fork
  `jagadeeshrg-afk/verilator-uvm`), pass actions on a failing edge
  (`6f35f78`, local branch `sva-same-edge-pass`), and an `or` that fails
  when every operand fails, with one action per attempt under `not`
  (`778ead6`, local branch `sva-or-reject`); the last two are not pushed.
- **FSM coverage fixes:** five, all pushed to the same fork on 2026-12-02:
  active-low resets (`de70449`), arcs from transitions inside `if`/`else` of
  case items (`3fae042`), the same inside the branches of if/else-if chain
  FSMs (`c39fcb1`), arcs through the temporaries that branch coverage makes
  of ternaries (`dca13ad`), and holds in FSMs without an enum (`64573dd`).
- **`json2stems.py`:** a script that lets GTKWave's source browser work with
  Verilator 5.055, wired into the traffic flow as `make browse`.
- **Coverage flow** for the traffic controller, and `wavediff` installed so
  Verilator's waveform-compare tests really compare.
- **ODS toolkit** (`ods/`, 2026-12-02): debug views around GTKWave, built
  from what a Verilator run leaves (the `--json-only` netlist, the VCD,
  coverage data, the log). Driver tracing with cause chains, source-to-wave,
  an assertion evaluator cross-checked against the log, coverage, UVM and
  transaction views, block schematics, and checkpoint replay of the DUT. One
  self-contained HTML debugger page, GTKWave Tcl integration, and a command
  line. See `ods/README.md`.
- **Patched GTKWave** (`gtkwave/`, 2026-12-03): a separate build of GTKWave
  3.3.126 in `~/vl-deps/gtkwave`, with ODS answering inside GTKWave:
  - `t` on a selected signal traces its driver at the marker to the source
    line that drives it, with the decisions on its path;
  - Driver (fan-in) and Load (fan-out) on the signal menu;
  - a source window showing every signal's value at the marker, which
    follows the marker;
  - `z`/`Shift+Z` zoom around the marker, and `f` shows the whole run.

  It also fixes three GTKWave bugs (Tcl callbacks lost under Tcl 8.6.17, the
  `-R` script timer, the tree double-click order). Checked on a virtual
  display: 23 of 23 GUI checks.

The system's `/usr/bin/gtkwave` is unchanged; ODS drives it, and the patched
build, through their Tcl interface.

## Simulator (OVS), on Verilator 5.055 devel

| ID | Requirement | Status | Evidence or gap |
|---|---|---|---|
| OVS-FR-001 | Full SystemVerilog compliance | Partial | 36 of 54 one-feature probes (chosen for hard constructs) accepted; our 4 assertion fixes; no compliance suite run yet |
| OVS-FR-002 | Four-state logic (0, 1, X, Z) | Not started | Verilator is 2-state; `--x-assign` and `--x-initial` only choose values for X |
| OVS-FR-003 | Event scheduler | Partial | `--timing` handles delays, events and fork/join, and our flows use it; not a full event-driven kernel |
| OVS-FR-004 | Cycle-accurate mode | Met | Verilator's native compiled mode (`--no-timing`), a build option; not benchmarked here |
| OVS-UVM-001 | UVM 1.2, 2017, 2020 | Partial | UVM 2020.3.2 runs our two UVM testbenches (traffic controller, bus) without DPI, and the traffic controller testbench also with DPI (`--vpi` and the bundled `uvm_dpi.cc`; 0 UVM warnings, 2026-12-02). 2017-1.0 and 2020-3.1 compile and run without DPI. UVM 1.2 not tried |
| OVS-UVM-002 | Factory debug | Not started | Only UVM's own text printouts |
| OVS-UVM-003 | Topology database | Not started | Only UVM's own text printouts |
| OVS-UVM-004 | Sequence tracking | Not started | |
| OVS-SVA-001 | SystemVerilog assertions | Partial (in progress) | Immediate and concurrent assertions work, including our 2 goto fixes, every attempt's own pass action on a failing edge (`6f35f78`, local), and an `or` of fixed-length or bounded sequences that fails when every operand fails, with one action per attempt under `not` (`778ead6`, local). Open: an `or` with an unbounded operand (such as a goto) or inside a longer sequence never fails; ranged goto `b[->m:n]` never fails; abort counts approximate; a pass action without `else` reports no failure (decision pending). Unsupported: `nexttime`, `eventually [m:n]`, `strong`, multiclock properties, `expect` |
| OVS-SVA-002 | Assertion database | Not started | Failures are only in the simulation log |
| OVS-COV-001 | Code coverage: statement, branch, toggle, FSM | Met | Line, branch, toggle and expression coverage work and are wired into the traffic controller flow (`make coverage`; UVM library excluded via `coverage.vlt`). FSM state and arc coverage work with our five FsmDetect fixes, all pushed: active-low reset (`de70449`), transitions inside `if`/`else` (`3fae042`), the same in if/else-if chain FSMs (`c39fcb1`), through the ternaries that branch coverage (part of `--coverage`) rewrites (`dca13ad`), and with holds in FSMs without an enum (`64573dd`). On the fixed traffic controller (2026-12-02): states 9 of 9, arcs 11 of 32, and every uncovered arc is a real untested transition (emergency choices, reset during operation). Limit found while testing, not investigated: an FSM whose register has an empty reset branch is detected only with branch coverage on. |
| OVS-COV-002 | Functional coverage | Met | Covergroup report produced: `traffic_scoreboard::item_cov` 74.3% (47/331 bins) after the RTL fix (was 64.6%), with coverpoints and crosses; report in `coverage/report.txt`. |
| OVS-COV-003 | Coverage merge | Met | `verilator_coverage --write merged.dat simple.dat uvm.dat` merges both runs; `merged.info` (lcov) also written. Distributed merge not attempted. |
| OVS-TIME-001 | SDF support | Not started | Verilator ignores specify blocks and timing checks |
| OVS-TIME-002 | Gate-level simulation | Not started | No timing models |
| OVS-TIME-003 | Timing violation database | Not started | |
| OVS-PWR-001 | UPF support | Not started | |
| OVS-PWR-002 | Power-aware simulation | Not started | |

## Debugger (ODS), on GTKWave 3.3.126 (the system's, and a patched build since 2026-12-03)

| ID | Requirement | Status | Evidence or gap |
|---|---|---|---|
| ODS-WAVE-001 | Waveform viewer: large data, multi-threaded rendering, fast search | Partial | Stock GTKWave opens our VCD files; no multi-threaded rendering; VCD is the slowest format for large runs. The ODS HTML page has its own canvas waveform view (enum names, x/z, transaction and assertion lanes) but holds the whole run in memory (capped by `--max-changes`), so it is not for large data either |
| ODS-WAVE-002 | Bookmarks, markers, annotations | Met | ODS page: labelled bookmarks kept per waveform, a navigation history (Back/Forward), comment rows; GTKWave: named markers and comment traces, which the ODS scripts also set |
| ODS-WAVE-003 | Signal, value and transition search | Partial | Stock GTKWave signal search, pattern search, next/previous edge; the ODS page adds name search and next/previous change; no value search in the page |
| ODS-SRC-001 | Wave-to-source navigation | Met (2026-12-03) | **Statement level, in GTKWave** (patched build): select a signal in the waves and press `t` (or right-click > Trace Driver at Marker). A source window opens at the line that drives the signal at the marker, with the decisions on its path, and every signal on the screen shows its value at the marker. When the marker moves, the line and the values follow. Driver and Load show where the signal is written or read. This works on the VCD itself and was checked in screenshots on a virtual display (23 of 23 GUI checks); `timer_q` at 2 µs goes to `traffic_controller.sv:391`. Also: the ODS page's Drivers tab links each driver to its line. **Module level in GTKWave's own source browser:** `scripts/json2stems.py` builds GTKWave's "stems" file from Verilator 5.055 `--json-only` output (5.055 no longer writes the XML that GTKWave's `xml2stems` reads). Since 2026-12-02 it is in the traffic flow: `make browse` (or `run.sh --browse`) builds the stems file and an FST copy of `wave.vcd` (GTKWave refuses its source browser on VCD; the copy was approved, simulations still write VCD) and opens GTKWave. Checked: the stems file maps `sim_top.tb.dut` to `rtl/traffic_controller.sv`, the FST copy has no value difference from the VCD (`wavediff`), and Open Source Definition starts rtlbrowse. Not checked: the displayed source (screen access declined). Module-level only. |
| ODS-SRC-002 | Source-to-wave navigation | Met | ODS page: click a name in the source to add that instance's signal (hover shows its value at the cursor); `ods.py src2wave FILE:LINE` lists the signals of a line per instance and writes a GTKWave script; in GTKWave, `ods::src FILE:LINE`. Statement level also for wave to source: drivers and loads link to their lines |
| ODS-DRV-001 | Driver tracing | Met | `ods.py trace` and the page's Drivers tab: every assignment and port connection that writes a signal, grouped by process, with input values at the cursor. Active driver in time: `ods.py why` and the Why tab re-run the driving process with the recorded values and show the assignment that ran, its if/case decisions and the sources, step by step back through time (18,586 changes explained for the traffic run in 1.4 s). In GTKWave: double-click a signal to add it with its drivers' inputs, or `ods::drivers` / `ods::why`; in the patched GTKWave (2026-12-03), `t` gives the active driver at the marker with its source location, decisions and input values (adds and highlights the inputs; tracing again from the source window recurses), and the signal menu's Driver lists the direct drivers |
| ODS-DRV-002 | Fan-in analysis | Met | `ods.py cone` (levels, stops at flip-flops unless asked), the page's fan-in schematic, the GTKWave drivers' inputs groups, and Driver on the patched GTKWave's signal menu |
| ODS-DRV-003 | Fan-out analysis | Met | `ods.py cone --out`, the page's fan-out schematic and Loads list, `ods::loads` in GTKWave, and Load on the patched GTKWave's signal menu (`state_q` drives 16 signals) |
| ODS-UVM-001 | Topology viewer | Partial | Component tree from the testbench sources' `type_id::create(..., this)` calls (base classes included) and the log's reporters, with message counts and TLM `connect()` calls: right for the traffic testbench. Static: components created conditionally or in loops are not resolved; the DPI-free UVM ignores `+UVM_*` tracing, so there is no run-time topology |
| ODS-UVM-002 | Factory viewer | Partial | Registered classes (component, object, sequence, item) with base classes, and override calls, from the sources; not the run-time factory state |
| ODS-UVM-003 | Sequence viewer | Partial | Sequences from the log's `sequencer@@sequence` reporters with start and end times, as a table and a waveform lane; only sequences that report something appear, and no item-level data |
| ODS-UVM-004 | Resource database viewer | Not started | |
| ODS-TRANS-001 | Transaction database viewer | Partial | Transaction lanes and tables from waveform signals (one per interval of constant values; enum state registers get one automatically) and from the UVM sequences. UVM's transaction recorder is not available: the DPI-free UVM ignores `+uvm_set_config_int` |
| ODS-TRANS-002 | Transaction correlation | Not started | |
| ODS-COV-001 | Coverage explorer | Met | ODS page Coverage tab: hit/total per type and per instance, per-test points and points only one test hits (from per-test `.dat` files), files with line coverage, hit counts on the source lines, uncovered points by type with links to the source, FSM states and arcs. Data from Verilator's `coverage.dat` |
| ODS-COV-002 | Coverage hole analysis | Partial | Uncovered points listed by type and linked to their lines, and which test hits what; no automated root-cause suggestions |
| ODS-SVA-001 | Assertion dashboard | Met | `ods.py assertions` and the page's Assertions tab: every concurrent assertion with attempts, passes, failures, vacuous successes, evaluated from the waveform (booleans, `\|->`, `\|=>`, `##N`, `##[m:n]`, `$rose` `$fell` `$past` `$onehot0` and similar) and checked against the log. On the SVA self-test, all 17 failures it provokes were found at the same times as Verilator's log; on `tb_simple` all 29 assertions agree (no failures). Other property forms are listed with their log failures only |
| ODS-SVA-002 | Assertion timeline view | Met | Attempt lanes in the page's waveform: one bar per attempt (green pass, red fail, grey pending) and failure marks; clicking an assertion adds its lane and signals and moves the cursor to the first failure |
| ODS-SCH-001 | RTL schematic viewer | Partial | Block-level schematic per instance in the page (ports, `always`/`assign` processes and child instances, connected by the nets between them; click through to source or into an instance); no operator- or gate-level drawing |
| ODS-SCH-002 | Netlist viewer | Partial | Fan-in and fan-out cone graphs of nets and their driving blocks, with values at the cursor; no flat gate netlist |
| ODS-REV-001 | Checkpointing | Partial | `ods.py replay-build` replays one instance (the DUT) alone with the inputs the run recorded, builds it with Verilator `--savable` and saves checkpoints (15 for the traffic run), and checks the replay against the recorded outputs (0 mismatches). Whole-testbench checkpoints are not possible: Verilator rejects `--savable` with `--timing` |
| ODS-REV-002 | Time-travel debug | Met | Cause chains backward through time (Why tab, `ods.py why`, `ods::why` in GTKWave) with Back/Forward history; `ods.py replay-run --goto T` restores the nearest checkpoint and re-simulates to T with every DUT signal traced (checked: same values as the recording), and `--force PORT=VALUE@TIME` runs what-if variants and reports where the outputs first differ. This also found a testbench race in `tb_simple` (16 register updates, the reset release included, used inputs the testbench changed at the same clock edge), fixed 2026-12-02 with nonblocking writes: the replay of the fixed run matches with inputs applied after the clock edges |

## Unified verification database (PRD section 23)

| Requirement | Status | Evidence or gap |
|---|---|---|
| Common storage layer between simulator and debugger | Not started | Only VCD files and logs |

## Non-functional requirements (PRD section 24, not in the counts above)

| Requirement | Status | Evidence or gap |
|---|---|---|
| RTL simulation performance at or above the Verilator baseline | Met | It is Verilator; our 9 fixes touch only assertion code and FSM coverage extraction; not benchmarked |
| TB-scale databases | Not started | |
| Open a project in under 10 seconds | Not measured | |
| Indexed search in under 1 second | Not measured | |

## PRD roadmap

| Release | Item | Status |
|---|---|---|
| v1.0 | Full SystemVerilog support | Partial |
| v1.0 | Four-state simulation | Not started |
| v1.0 | UVM support | Partial |
| v1.0 | Waveform viewer | Partial (GTKWave, patched with driver tracing, a source window and zoom around the marker; plus the ODS page's waveform view; neither for large data) |
| v1.0 | Source navigation | Met (both directions, statement level: ODS page, `ods.py src2wave`/`wave2src`, GTKWave `ods::src`, and the patched GTKWave's `t` and source window; module level in rtlbrowse) |
| v1.0 | Driver tracing | Met (ODS: static drivers and loads, active driver and cause chain at any time; inside the patched GTKWave: `t`, Driver and Load) |
| v2.0 | SDF, gate-level simulation, coverage debug, UVM debug | Partial (ODS coverage explorer and UVM views from sources and logs; SDF and gate-level not started) |
| v3.0 | Time-travel debug, AI debug assistant, automated root-cause analysis | Partial (time travel through cause chains and checkpoint replay; the cause chain is a mechanical root-cause trace; no AI assistant) |

## Success metrics (PRD section 26)

None can be measured yet. SystemVerilog compliance and UVM compatibility need
a compliance suite and a UVM test set; the 36-of-54 probe result is a sample of
hard features, not a compliance score. Coverage, waveform scale, debug
productivity and workflow replacement have no measurement in place.

## Effort

`PROGRESS.md` ("Roadmap for the wider wish list") estimates the simulator-side
gap alone (four-state, SDF, UPF and the rest) at about 8 to 18 person-years.
The ODS debugger is a large separate effort on top of that.
