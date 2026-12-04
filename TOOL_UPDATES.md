# Tool updates

Last updated: 2026-12-04. Companion to `PROGRESS.md` in this folder, which has
the full status, open issues and roadmap. How to use the tools is in
`README_TOOL_USAGE.md`.

Verilator has new code. A new script, `json2stems.py`, lets GTKWave's source
browser work with Verilator 5.055, and a new toolkit, ODS (`ods/`,
2026-12-02), adds the debugger features: driver tracing with cause chains,
source-to-wave, assertion and coverage views, UVM and transaction views,
schematics, and checkpoint-based time travel, as an HTML debugger page,
GTKWave Tcl scripts and a command line. Since 2026-12-03 GTKWave also has new
code, in a separate build next to the system's (`gtkwave/`): `t` traces the
selected signal's driver at the marker to its source line, the signal menu
has Driver and Load, a source window shows the values at the marker and
follows it, and `z`/`Shift+Z`/`f` zoom around the marker or to the whole run.
Also since 2026-12-03, `verilator --uvm-debug` records UVM debug data in the
simulator itself (factory overrides, conflicts and replacement chains, the
component tree, sequences with items, arbitration and locks, the config and
resource databases), ODS shows it with a Resources tab and transactions linked
to waveform and source, and `ods.py db` keeps a whole run in one indexed SQLite
database. Since 2026-12-04, `verilator --x-prop` simulates X: each four-state
variable carries a mask of its unknown bits, `if`, `case` and `?:` follow an
optimistic or a pessimistic mode, and ODS reads the masks, so its views show X
and `ods.py xmerge` writes a VCD in which GTKWave shows them.

## Summary

| Tool | Before | Now | What was done |
|---|---|---|---|
| **Verilator** | 5.032 Ubuntu package; could not compile UVM | **5.055 devel**, built from source in `~/verilator` (WSL Ubuntu) without root | Built from source; four assertion-engine fixes and five FSM coverage fixes. All nine commits are pushed to the public fork: seven by 2026-12-02 (the three newest that day: `c39fcb1`, FSM arcs inside if-chain branches; `dca13ad`, ternaries under branch coverage; `64573dd`, holds in FSMs without an enum), then on 2026-12-03 the eighth, `6f35f78` (pass actions on a failing edge), and the ninth, `778ead6` (an `or` that fails, and one action per attempt under `not`). Also on 2026-12-03, a new option `--uvm-debug` (UVM debug capture in the simulator, `7661c4e`) on branch `ovs-uvm-debug` in the worktree `~/vl-ovs`. On 2026-12-04, a new option `--x-prop` (four-state X simulation, optimistic or pessimistic; `c99b9cb`) on branch `four-state` on top of it; both branches pushed to the fork on 2026-12-04 |
| **GTKWave** | 3.3.126 | 3.3.126: the system's unchanged in `/usr/bin`, and a **patched build** in `~/vl-deps/gtkwave` (2026-12-03) | The system's opens the traffic controller's `wave.vcd`. Its source browser (wave to source) works with Verilator 5.055 through `json2stems.py`, and since 2026-12-02 it is part of the traffic flow: `make browse` builds the stems file and an FST copy of `wave.vcd` for browsing only (approved by you; simulations still write VCD). The patched build (section "GTKWave code changes") adds driver tracing in GTKWave itself and fixes three GTKWave bugs; `make ods-gtkwave` and `make browse` use it when it is installed. Checked on a virtual display: 23 of 23 GUI checks |
| **ODS (new)** | No driver tracing, source-to-wave, assertion, coverage, UVM, transaction or schematic views; no time travel | `verilator-uvm/ods`: `ods.py` (Python standard library only), an HTML debugger page, GTKWave session scripts | Reads the `--json-only` netlist, the VCD, coverage `.dat` files and logs. Checked on the traffic controller: 18,586 value changes explained (cause chains) in 1.4 s; found a clock race in `tb_simple`, fixed with your OK; the assertion evaluator finds all 17 self-test failures at Verilator's times; the DUT replay matches the recorded outputs and restores any of 15 checkpoints; GTKWave scripts checked in GTKWave (signals, marker, enum names, double-click tracing, `ods::why`). Since 2026-12-03: `ods.py driver` (the one assignment behind a value, with its decisions and inputs), `ods.py serve` (a helper that answers the GTKWave session in about 1 ms after loading once) and the session's answers to the patched GTKWave. Later that day: `ods.py uvm-debug` (13 text views of a `--uvm-debug` capture), the page's run-time UVM views (factory findings and chains, topology, sequence tree, arbitration, locks), a Resources tab (config DB, resource DB, lookup tracing), transaction correlation (click a transaction: cursor, zoom, its signals, its class and sequence source lines and the driver messages it caused), and `ods.py db` (the unified verification database: one SQLite file with full-text search; a 162 MB database of 2 million value changes and 250,403 UVM records opens in 73 ms and searches in under 8 ms). Since 2026-12-04 it reads the masks of a `--x-prop` run: X in every view, `ods.py xmerge` (a VCD with the masks merged, for GTKWave), and the value a run starts with is explained as that, not blamed on a clock edge. 43 tests (`ods/tests`). Wired into the flow as `make ods`, `ods-gtkwave`, `ods-replay` |
| **wavetools** | Not installed, so waveform-compare tests reported false "VCD miscompares" | `wavediff` and `wavecat` v0.1.3 in `~/vl-deps/root/usr/bin` (no root) | Downloaded 2026-12-02 from the hudson-trading/wavetools GitHub release that Verilator's CI pins (`wavetools-v0.1.3-linux-x86_64.tar.gz`, 1.4 MB, SHA-256 `f2766462…5660`). The three coverage trace tests now pass with a real compare |
| **UVM library** | Not usable with Verilator 5.032 | Accellera UVM 2020.3.2 in `/home/jagadeesh/uvm`; the flows compile Verilator's bundled copy of the same version | Compiles and runs under Verilator 5.055, without DPI (the flows) and with DPI (checked 2026-12-02) |
| **Helper tools** | autoconf, help2man, z3 and LZ4 missing | Unpacked into `~/vl-deps` without root; load with `. ~/vl-deps/env.sh` | autoconf and help2man build Verilator; z3 is needed for constrained `randomize()`; LZ4 enables FST, which is not used |

## Verilator code changes

Public fork: https://github.com/jagadeeshrg-afk/verilator-uvm, branch
`fix-goto-rep-first-cycle` (two commits on upstream `f536f24`, in the
assertion engine, `src/V3AssertNfa.cpp`). The third commit, in the FSM
coverage extractor `src/V3FsmDetect.cpp`, is on branch
`fsm-cov-active-low-reset` on top of those two (pushed 2026-12-02):
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-active-low-reset.
The fourth, also in `src/V3FsmDetect.cpp`, is on branch
`fsm-cov-ifelse-arcs` on top of the third (pushed 2026-12-02), so that
branch has all four:
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-ifelse-arcs.
The fifth, also in `src/V3FsmDetect.cpp`, is on branch `fsm-cov-ifchain-arcs`
on top of the fourth, the sixth on `fsm-cov-branch-ternary` on top of the
fifth, and the seventh on `fsm-cov-nonenum-hold` on top of the sixth (all
three pushed 2026-12-02), so that last branch has all seven:
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-nonenum-hold.
The eighth, in the assertion engine (`src/V3AssertNfa.cpp`), is on branch
`sva-same-edge-pass` on top of the seventh, and the ninth, also in the
assertion engine, on branch `sva-or-reject` on top of the eighth (both pushed
2026-12-03), so that last branch has all nine:
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/sva-or-reject.

| Commit | Fix | Before | After |
|---|---|---|---|
| `ef1f00b` | Goto repetition `b[->N]` can match in its first cycle | Missed `b` when `b` was true in the cycle the check started, so `a \|-> b[->1]` never matched when `b` came with `a`, and `a \|=> b[->1]` skipped `b` in the next cycle | Matches as IEEE 1800-2023 16.9.2 says |
| `08d3db8` | Failures after `b[->N]` are reported | `a \|-> b[->1] ##1 c` with `c` false passed silently | Reported: 4 of 4 should-fail cases fail; should-pass cases still pass |
| `de70449` | FSM coverage works with an active-low reset | An FSM whose register uses `if (!rst_n)` (or `!rst_n ? ... : ...`) got no FSM coverage and no warning, because Verilator rewrites it with the arms swapped before detection | Both arm orders accepted and the reset marked active-low; the traffic controller's FSM is detected |
| `3fae042` | FSM arcs from transitions inside `if`/`else` | Only a case item's first statement was read, so `S_IDLE: if (start) state_d = S_RUN;` and any transition after other statements or under nested `if`, `case` or ternaries gave no arc; a two-process FSM with no first-statement transition was not detected at all | A small dataflow over each case item collects every constant the next state can take; holds add no arc; non-constant targets, part-select writes and task calls still give no arcs. 13 real arcs appear in 6 existing tests (no existing count changes) |
| `c39fcb1` | FSM arcs from transitions inside if-chain branches | An FSM written as an `if`/`else if` chain on the state, not a `case`, was dropped entirely when any branch was not a single simple statement, so `if (state_q == IDLE) begin if (start) state_d = RUN; end` gave no FSM coverage | Branches use the same dataflow as case items, including the nested ternaries of a chain that Verilator folded; every branch still needs a constant target. One existing test FSM is now detected |
| `dca13ad` | FSM arcs through the temporaries of branch coverage | With branch coverage (part of `--coverage`), Verilator rewrites every ternary into an `if`/`else` that sets a temporary, then copies it into the next state; the extractor did not follow the copy, so `state_d = start ? (fast ? RUN : LOAD) : IDLE;` gave no arcs and some FSMs were not detected at all | The extractor tracks the constants that blocking assignments leave in other variables, over all paths; a nonblocking write or a variable not set on every path stays unknown. One more existing test FSM is now detected |
| `64573dd` | Holds in FSMs without an enum | An FSM with localparam, parameter or literal states was dropped with a warning when a case item kept the state (`default: state_d = state_q;`, or a ternary with `state_q` in one arm), with or without branch coverage | Holds add no state and no arc; constants are still checked for conflicting labels, and X/Z or non-constant targets still give the warning. No existing expected output changed |
| `6f35f78` | The pass action of an attempt that passes on a failing edge runs | When one attempt failed on a clock edge, another attempt passing on that edge skipped its pass action (implications with a plain antecedent): 19 attempts gave 17 passes and 1 failure | Every attempt runs its own action (IEEE 1800-2023 16.12): 18 passes and 1 failure. `t_property_nfa_counts` had encoded the skipped pass and now expects 11 |
| `778ead6` | An `or` of fixed-length sequences fails when every operand fails; `not` runs one action per attempt | `a \|-> (##1 x) or (##2 y)` with x and y false passed, as did any `or` of multi-cycle sequences. Under `not`, the pass action ran when the operand matched with no final condition left, and two operand threads failing on one edge ran the fail action, though both attempts passed | When the `or` is the whole consequent or property and its operands flatten to at most 8 fixed-length alternatives, it is a product automaton (at most 256 states) that fails on the edge where its last alternative fails (IEEE 1800-2023 16.9.7). Under `not`, each further failing operand thread replays the pass action (16.12). Two upstream expectations corrected: `t_property_nfa_composites` (1 failure, was 0) and `t_property_nfa_counts` (`neg_chain_fail` 1, was 2) |

- Tests: eight new checks in `test_regress/t/t_assert_goto_rep.v` (goto
  fixes); new test `t_cover_fsm_active_low_reset` (first FSM fix), which covers
  every state and arc plus a reset taken mid-run; new test
  `t_cover_fsm_case_branches` (second FSM fix): two-process, one-block and
  localparam FSMs with transitions under `if`/`else-if` chains, a nested
  `case`, an overridden default target, a nested ternary and a hold, plus
  items that must stay without arcs; new tests `t_cover_fsm_ifchain_branches`
  and `t_cover_fsm_ifchain_branches_fold` (third FSM fix): two-process,
  one-block, localparam, folded and ternary-chain FSMs, with and without line
  coverage, plus four chains that must stay undetected; new test
  `t_cover_fsm_branch_ternary` (fourth FSM fix), compiled with `--coverage`:
  case, if-chain, one-block and localparam FSMs whose transitions are
  ternaries, plus two items that must stay without arcs; new tests
  `t_cover_fsm_nonenum_hold` and `t_cover_fsm_nonenum_hold_cov` (fifth FSM
  fix): localparam, parameter and literal-state FSMs with holds, with FSM
  coverage only and with `--coverage`; new test
  `t_assert_pass_fail_same_edge` (third assertion fix), with and without a
  fail action; new test `t_assert_or_reject` (fourth assertion fix): fixed,
  ranged and repeated operands, `|=>`, a top-level `or`, three operands,
  overlapping attempts, negation and `disable iff`, each checked for its
  number of failures and the time of the last, and the negated ones also for
  their passes. Each new test fails without its fix.
- Regression: 192 of 193 assertion, sequence, property and cover-sequence
  tests pass with the goto fixes, 196 of 197 with the third assertion fix,
  and 197 of 198 with the fourth. The one failure, `t_property_abort_implication`
  (8 where 9 is expected), is a known approximate abort count, documented in
  `PROGRESS.md` and not fixed. With the five FSM fixes, all 236 `t_cover*`
  tests pass, including the three waveform-compare tests, now with a real
  `wavediff`, and so do Verilator's whitespace, C++ style, test style and
  copyright checks.
- All nine commits are saved as patches in `patches\` (apply with `git am`, in order, onto a fresh clone).
- Built binary: `/home/jagadeesh/verilator/bin/verilator`.

### `--uvm-debug`: UVM debug data from the simulator (commit `7661c4e`, pushed 2026-12-04)

Branch `ovs-uvm-debug`, on top of `778ead6`, in a second worktree of the
clone, `~/vl-ovs` (its own build; `~/verilator` is unchanged). Committed
2026-12-03 and saved as
`patches/0010-Add-uvm-debug-record-UVM-factory-topology-sequence-a.patch`;
11 files, +1601 and -72 lines. Pushed 2026-12-04:
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/ovs-uvm-debug.

| File | Change |
|---|---|
| `src/V3Options.cpp` | `--uvm-debug` defines `OVS_UVM_DEBUG` and adds `$VERILATOR_ROOT/include` to the include path |
| `include/ovs_uvm_debug.svh` (new) | The recorder. It writes `ovs_uvm_debug.jsonl` (`+OVS_UVM_DEBUG_FILE=PATH`, `+OVS_UVM_DEBUG=0` turns it off) with 20 record kinds: factory creations with their override chains, overrides with their outcome, conflicts (kept, replaced, identical, duplicate, late, shadowed, unused, chain, loop), the final override tables and registered types; components with category, type and connections, phases, objections, sequencer counters; sequences with parent, items (request, grant, send, done), arbitration decisions with the waiting requests, locks and grabs; config DB sets and gets, the resource pool and lookups; messages with file and line; analysis writes. Prints the factory conflicts at the end of the run |
| `include/ovs_uvm_hooks.svh` (new) | The hook macros; empty without `OVS_UVM_DEBUG`, so a normal build is unchanged |
| `nodist/ovs_uvm_instrument` (new) | Adds the hooks to a single-file UVM package without moving any line |
| `test_regress/t/uvm/uvm_pkg_all_v2020_3_2_dpi.svh`, `..._nodpi.svh` | 36 lines hooked in each, made with `ovs_uvm_instrument` |
| `test_regress/t/t_uvm_ovs_debug.py`, `.v` (new) | A two-step override chain, every conflict kind, a late override, instance overrides, the component tree, four child sequences under strict FIFO arbitration, a lock and a grab, config and resource DB sets, gets and a failed get, driver messages and analysis writes, each checked in the capture |
| `Makefile.in` | `installdata` also installs `include/*.svh` |
| `bin/verilator`, `docs/guide/exe_verilator.rst` | Option summary line and documentation |

- Checks: `t_uvm_ovs_debug` passes (659 records; 4.5 minutes, mostly
  compiling UVM). Verilator's copyright, docs-options, whitespace and
  test-style checks pass, and `installdata` installs both headers.
  `t_dist_lint_py` cannot run here (mypy, pylint and ruff are not installed);
  both new Python files compile.
- The capture of this test is ODS's test fixture (`ods/tests/data`).

### `--x-prop`: four-state simulation (commit `c99b9cb`, pushed 2026-12-04)

Branch `four-state`, on top of `7661c4e` in the worktree `~/vl-ovs`.
Committed 2026-12-04 and saved as
`patches/0011-Add-x-prop-four-state-simulation-with-X-masks.patch`; 14 files,
+1815 and -2 lines. Pushed 2026-12-04:
https://github.com/jagadeeshrg-afk/verilator-uvm/tree/four-state. Usage:
`README_TOOL_USAGE.md` section 3, "Four-state simulation".

| File | Change |
|---|---|
| `src/V3XProp.cpp`, `src/V3XProp.h` (new) | The pass, after V3LiftExpr and before V3Unknown. Each four-state integral variable `v` gets a mask `v__Vxp` (1 = unknown), declared and traced beside it; module ports and instance pins get mask ports and pins. Every assignment also assigns the mask, computed with the IEEE 1800 0/1/X rules for `&`, `\|`, `^`, `~`, reductions, `==`, `!=`, `==?`, `&&`, `\|\|`, `!`, `?:`, `/`, `%`, shifts, selects and concatenation (any other operator is all X when an operand has an X); the value bits of an X are 0. `if`, `case`, loops, `@(v)`, `$isunknown`, `===` and `!==` follow the mode. Variables that are neither initialized nor continuously driven start as X, and so do unconnected inputs and selects past the end of a vector or an array. Counts in `--stats` (`XProp, ...`) |
| `src/V3Const.cpp` | While `--x-prop` has not run yet, an `if` is kept as written: no merge of two assignments into `?:` (its condition would take the two-state type of a constant), no swap of `if (!c)` branches, no `if (c) ; else` turned into `if (!c)`. Each of these changes what an X condition does |
| `src/V3Options.cpp`, `src/Verilator.cpp`, `src/Makefile_obj.in` | The option (`off`, `optimistic`, `pessimistic`; anything else is an error), the pass, the build |
| `bin/verilator`, `docs/guide/exe_verilator.rst` | Option summary line and documentation, including what is not covered yet |
| `test_regress/t/t_xprop.v` with `t_xprop.py`, `t_xprop_pessimistic.py`, `t_xprop_trace.py` (new) | X through operators, `if`, `case`/`casez`/`casex` (with an X selector, `?` items and items that are not constants), `?:`, ports, an unconnected input, functions, registers, selects past the end; `$countones`, `$onehot`; the optimistic and pessimistic results of each; the trace with masks |
| `test_regress/t/t_flag_x_prop_bad.py`, `.out` (new) | A wrong mode is an error |

- Checks: the four new tests pass. Every Verilator `case`, `casez`, `if` and
  X test (84: `t_case*`, `t_casez*`, `t_if*`, `t_x_*`, `t_unknown*`) was run
  with the option in each mode: 67 pass in both. Of the 13 that fail only with
  the option, 6 check `--x-assign` or `--x-initial` values, which `--x-prop`
  replaces for four-state variables; `t_case_unique_overlap` waits for a value
  that stays X; the other 6 check optimizer statistics, except that in
  pessimistic mode one of them is `t_case_cond_item`, where an item with an
  `x` or a `z` constant makes the target X, by that mode's rule. One more,
  `t_iface_capture_debug`, fails here without the option too. Two samples of 100 regression
  tests (random seeds 1 and 7): 97 pass in optimistic mode and 93 in
  pessimistic mode; the failures that happen only with the option check
  statistics or generated code (`t_case_decoder`, `t_case_table_tiny`,
  `t_const_pool`, `t_inst_tree_inl0_pub1`, `t_always_reorder`) or wait for a
  value that stays X (`t_case_unique_overlap`, `t_clk_inp_init`). Verilator's
  whitespace, copyright, docs-options, docs-style, test-style, C++ style and
  untracked-file checks pass.
- Traffic controller, `tb_simple` built with `--x-prop` (in a private folder,
  `~/vl-ovs-tests/traffic_xprop_<mode>`; the project's own builds are
  untouched): PASS in both modes, 970 cycles, 0 errors, 0 assertion failures.
  `--stats`: 130 masks, 248 assignments, 102 conditions, 1 case statement,
  112 temporaries. Of 124 traced signals, 6 are X at some time in optimistic
  mode and 21 in pessimistic mode (there the DUT's lamp outputs too), none at
  the end: the DUT's state and timer registers are X until the reset at 5 ns,
  two testbench flags until Test 6 first sets them. ODS explains such a value
  as the one the run starts with ("no assignment had run yet (X: nothing has
  written it)").
- Found and fixed with those runs: a `z` item bit matched an X selector bit;
  an item that is not a constant, copied into the widened case, left X
  constants where V3Case cannot take them (now computed before the case); the
  mask of a select that may pass the end used the select's narrow index, which
  Verilator's bounds check then cut short (wrong values in `t_inst_slice` and
  `t_const_pool`); widened items reported overlaps that only an X selector can
  hit (they now keep their own location only where an overlap is a real one);
  a `?` inside a `casez` item that is not a constant lost its wildcard (such a
  statement now matches two-state values with `optimistic`, and the `?` is no
  X with `pessimistic`).

## GTKWave code changes

GTKWave 3.3.126 (2026-12-03), Ubuntu's GTK3 source with the Debian patches,
built without root into `~/vl-deps/gtkwave` by `gtkwave/build.sh`. The
system's `/usr/bin/gtkwave` is unchanged. The changed sources are in
`gtkwave/overlay/src`, and `gtkwave/gtkwave-3.3.126-ods.patch` holds them as
one patch: 11 files, +2001 and -7 lines.

| File | Change |
|---|---|
| `srcview.c`, `srcview.h` (new) | **Keys:** `z`/`Shift+Z` zoom around the marker; `f` gives the full view; `t` traces the selected signal. **Signal menu:** handlers for Driver, Load and Trace Driver at Marker. **Source window:** values at the marker on every signal shown, decision lines marked, the driving line highlighted; it follows the marker with a 250 ms debounce. A double-click in it traces that signal; Back and Esc work. **Toolbar:** a message label. **Tcl:** the commands `gtkwave::showSource FILE LINE ?SCOPE? ?NOTE? ?LINES?` and `gtkwave::showStatus TEXT` |
| `menu.c` | Driver, Load and Trace Driver at Marker on the signal popup menu |
| `signalwindow.c` | The keys reach `srcview.c` first. A right-click selects the signal under the pointer before the menu opens; stock GTKWave acted on the old selection |
| `currenttime.c` | Tells the source window when the marker moves |
| `tcl_callbacks.h` | New callback variables, set to `[list MARKER NAME ...]` for the Tcl session: `gtkwave::cbTraceDriver`, `cbTraceDriverView` (marker moved), `cbShowDrivers`, `cbShowLoads` |
| `tcl_commands.c` | Registers `showSource` and `showStatus` |
| `tcl_helper.c` | Bug fixes 1 and 2 below |
| `treesearch.c` | Bug fix 3 below |
| `Makefile.am`, `Makefile.in` | Build `srcview.c` |

GTKWave bugs fixed:

1. **Callback variables lost every second value.** GTKWave sets them with
   `Tcl_SetVar(TCL_LIST_ELEMENT)`. With Tcl 8.6.17, such a set on a variable
   that already has a value leaves it undefined. The traces still fire, but
   without the value, so every second double-click or menu action did
   nothing. The `-R` script's `cbTimerPeriod` also stopped after one tick.
   GTKWave now quotes the value itself (`Tcl_Merge`) and sets it plainly. On
   the stock GTKWave, the ODS session unsets each variable after reading it
   and keeps its traces (`ods::cbval`). A tclsh built from
   `ods/tests/tclsh_elem.c` reproduces the bug in the tests.
2. **The `-R` repeat script stopped for good** when it came due while
   another script was running, for example the `-S` startup script, which
   lets timers run while it updates the display. It now tries again in the
   next period.
3. **A signal-tree double-click told Tcl before adding the signal**, so rows
   a Tcl handler added landed above the signal. It now adds the signal first.

Checked on a private virtual display (Xvfb `:97`, no window manager) with
`gtkwave/test`: 23 of 23 checks pass. The stock GTKWave still runs the ODS
session. Not checked on a real desktop.

## Checked working in this Verilator

These are upstream Verilator features; no code was written for them here.

- UVM 2020.3.2, without DPI, and with DPI (`uvm_pkg_all_v2020_3_2_dpi.svh`,
  `--vpi` and the bundled `uvm_dpi.cc`: 0 UVM warnings on the traffic UVM testbench)
- Assertions with `--assert`, including `$rose` and `##[m:n]`
- DPI-C calls
- Constrained random (`randomize() with`), using z3
- Coverage (`--coverage`): line, branch, toggle and expression coverage,
  covergroups with coverpoints and crosses (traffic controller scoreboard
  covergroup 74.3%, 47 of 331 bins, after the RTL fix), merging runs and
  reports with `verilator_coverage`. FSM state and arc coverage work with our
  five FSM fixes (active-low reset; transitions inside `if`/`else` of `case`
  items; the same inside the branches of if/else-if chain FSMs; ternaries
  that branch coverage rewrites, as under `--coverage`; holds in FSMs without
  an enum): on the traffic controller, states 9 of 9 and arcs 11 of 32.
- VCD waveforms. FST only as a copy for GTKWave's source browser (`make browse`)

## Simulation flow: traffic controller

In `nemotron\projects\traffic_controller\sim\verilator`:

- A Makefile for Verilator 5.055 with assertions on and VCD through `+trace`.
  Targets: `run`, `run-trace` (UVM testbench), `run-simple`,
  `run-simple-trace` (testbench without UVM), `run-sva-selftest`
  (checks the assertions themselves; added 2026-12-01), `coverage`
  (coverage builds of both testbenches, merged, with a summary and
  hierarchy report, annotated sources and an lcov file in `coverage/`;
  `coverage.vlt` leaves the UVM library out), and `browse` (2026-12-02:
  `design.stems` from `json2stems.py` plus an FST copy of `wave.vcd`, then
  GTKWave with its source browser; also `run.sh --browse`), and, since
  2026-12-02, the ODS targets: `ods` (`ods_debug.html`, the debugger page for
  `wave.vcd` with the run log, coverage data and, after `ods-replay`, the
  checkpoints), `ods-gtkwave` (GTKWave with `ods_session.tcl`) and
  `ods-replay` (DUT checkpoints in `~/.cache/traffic_vl/ods_replay_<tb>`).
  Since 2026-12-03, `browse` and `ods-gtkwave` use the patched GTKWave in
  `~/vl-deps/gtkwave` when it is installed. `GTKWAVE=` picks another.
- Builds go to `~/.cache/traffic_vl` (since 2026-12-02): WSL's `/tmp` is a
  2 GB in-memory file system that two UVM builds filled.
- `tb/tb_simple.sv` drives the DUT's inputs and releases reset with
  nonblocking assignments since 2026-12-02 (it raced with the clock edge;
  found by ODS, fixed with your OK; original in `backup_2026-12-02\tb\`).
  It still passes with 0 assertion failures; its stimulus now reaches the
  DUT one cycle later than in the racing run. A new Test 6 (same day, with
  your OK) forces a switch during each of the four yellow phases and checks
  that the next green starts at once; it restores the expression coverage
  the shift had lost (DUT 85 of 114).
- `check_log.sh` decides PASS or FAIL from the log, because the simulator's
  exit code hides assertion failures. `check_sva_selftest.sh` judges the
  assertion self-test.
- `sim_top.sv` writes `wave.vcd`; `run.sh` runs a simulation and opens GTKWave.
- The old Verilator 5.032 flow is kept unchanged in `old_v5032/`.

## Scripts in this folder

| Script | Purpose |
|---|---|
| `scripts/wsl_deps.sh` | Downloads the helper tools as .deb files and unpacks them into `~/vl-deps` (no sudo) |
| `scripts/wsl_env.sh` | Writes `~/vl-deps/env.sh` |
| `scripts/wsl_configure.sh` | Runs `autoconf` and `./configure` in `~/verilator` |
| `scripts/wsl_build.sh` | Builds the optimized Verilator binary |
| `scripts/wsl_regr.sh` | Runs named regression tests |
| `scripts/wsl_runsv.sh` | Builds and runs one small `.sv` file |
| `scripts/wsl_probes.sh` | Runs the 54 one-construct feature probes |
| `scripts/vcd_peek.py` | Prints chosen signals from a VCD file |
| `scripts/json2stems.py` | Builds GTKWave's "stems" file from Verilator 5.055 `--json-only` output, so GTKWave's source browser (rtlbrowse) can map waveform signals to RTL source. Replaces GTKWave's `xml2stems`, which needs the XML output that Verilator 5.046 removed. A copy runs in the traffic flow (`sim/verilator/json2stems.py`) |
| `ods/ods.py` | ODS command line: `trace`, `why`, `src2wave`, `wave2src`, `cone`, `driver`, `serve` (the GTKWave session's helper), `assertions`, `coverage`, `uvm`, `uvm-debug` (views of a `--uvm-debug` capture), `db` (`build`, `info`, `search`, `value`, `query`: the unified verification database), `gtkwave` (session script), `html` (debugger page), `replay-build` and `replay-run` (checkpoints, what-if). Usage in `ods/README.md` |
| `gtkwave/build.sh` | Builds the patched GTKWave without root. `fetch` downloads the source and packages and is the only step that downloads; `setup` unpacks them; with no argument it builds and installs into `~/vl-deps/gtkwave`; `patch` writes `gtkwave-3.3.126-ods.patch` and checks that it applies |
| `gtkwave/test/gui_harness.sh`, `step.sh`, `regression.steps` | The GUI test: GTKWave with the ODS session on Xvfb `:97`, driven with xdotool and Tcl; PASS or FAIL per check |

## Removed

- The offline qwen3.5-14b-a3b model, at your request: the models and the
  8.7 GB GGUF file were deleted.

## Not done

- GTKWave's own source browser (rtlbrowse) is unchanged and still refuses
  VCD files, so `make browse` uses an FST copy. The patched GTKWave's source
  window works on the VCD. The patched build is checked only on a virtual
  display, not on a real desktop. It is not offered upstream: the patch is
  for 3.3.126 and would need porting.
- The debugger features come from ODS. Still missing: protocol decoders for
  transactions (AXI, APB and the rest), live refresh of the UVM views during a
  run, gate-level schematics, a waveform view for large data, and drivers
  written by class code through virtual interfaces. UVM's own transaction
  recorder is still not used; `--uvm-debug` records sequence items instead.
- `--uvm-debug` instruments only the UVM 2020.3.2 package (both variants in
  `test_regress/t/uvm`); `nodist/ovs_uvm_instrument` would need patterns for
  other UVM versions. Not offered upstream.
- `--x-prop` does not cover yet: Z as a value of its own, unpacked arrays,
  class and interface members, variables of functions and tasks, X in
  `$display`, edges to and from X, `case inside` and `case matches`. Not
  offered upstream.
- SDF timing, UPF power, VHDL, AMS and FSDB.
- UVM HDL backdoor access (`uvm_hdl_*`): UVM with DPI now runs, but the
  backdoor also needs signals made visible through VPI; not tried.
- An FSM coverage quirk found while testing, not investigated: an FSM whose
  register block has an empty reset branch is detected only with branch
  coverage on (`PROGRESS.md` open issue 5).
- An upstream pull request to verilator/verilator (needs your OK), and
  `clang-format` on the FSM changes before it (clang-format is not installed
  in WSL).
- Known assertion gaps: an `or` with an operand that waits without bound
  (such as a goto), or an `or` inside a longer sequence, never fails; a
  ranged `b[->m:n]` never fails; without an implication, an edge where
  several attempts succeed runs the pass action once; abort counts are approximate; an assertion with a pass action and no
  `else` reports no failure (your decision whether it should). Other
  unsupported constructs are listed in `PROGRESS.md` under "Known gaps found
  by the probes".
- Coverage features **not** in Verilator (no code, not planned here): UCIS
  compatibility, coverage closure analysis, coverage-to-waveform correlation,
  coverage hole root-cause analysis. The coverage explorer GUI now exists in
  ODS (per type, instance, test and source line).
