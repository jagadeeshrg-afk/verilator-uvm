# Verilator UVM fork: progress state

Last updated: 2026-12-04.

## Goal

From your requests in this session: use Verilator as the base, add the
missing support (UVM first), and keep the work in a public GitHub fork. A
wider wish list (four-state, SDF, UPF, VHDL, AMS, debug database) is assessed
under "Roadmap" at the end.

**Waveform format: VCD** (your choice). The flows write VCD only. The one
exception, approved on 2026-12-02, is an FST copy of `wave.vcd` that
`make browse` makes for GTKWave's source browser (done item 16).

## Status against the requirements

The six core requirements of the simulator request, measured on the Verilator
built here:

| Requirement | Status | Evidence |
|---|---|---|
| Verilog (IEEE 1364) | Works (two-state; X with `--x-prop` since 2026-12-04) | Traffic controller RTL simulates, also with `--x-prop` (done item 28) |
| SystemVerilog (IEEE 1800) | Mostly works; gaps listed below | 36 of 54 one-construct probes accepted |
| UVM (IEEE 1800.2) | Unmodified Accellera UVM 2020.3.2 runs, with or without DPI | Traffic UVM testbench and UVM bus testbench run; bus tests pass. With DPI (2026-12-02): traffic UVM testbench, 0 UVM warnings |
| VCD waveforms + GTKWave | Works | Traffic flow writes `wave.vcd`; GTKWave 3.3.126 loads it (164 signals, checked 2026-12-01). Source navigation works through `make browse`, on an FST copy made only for browsing (done item 16). Debugger features (driver tracing, cause chains, source to wave, assertion, coverage, UVM and transaction views, schematics, time travel) through ODS: `make ods`, `ods-gtkwave`, `ods-replay` (done item 23). Inside GTKWave since 2026-12-03, with a patched build: `t` traces the selected signal's driver at the marker to its source line, Driver and Load on the signal menu, a source window with the values at the marker that follows it, `z`/`Shift+Z`/`f` zoom (done item 26) |
| DPI-C | Works | `c_add(40, 2)` from SystemVerilog returned 42 |
| Assertions and coverage | Partly | Two goto repetition bugs fixed; every attempt's pass action now runs on an edge where another attempt fails (`6f35f78`, pushed); an `or` of fixed-length sequences now fails when every operand fails, and a negated property runs one action per attempt (`778ead6`, pushed); remaining assertion gaps below. Coverage is wired into the traffic flow (`make coverage`): line, branch, toggle, expression, covergroups, merge and reports work. FSM coverage: our fixes make Verilator detect FSMs with an active-low reset (`de70449`, pushed) and record transitions written inside `if`/`else` (`3fae042`, pushed), also in the branches of FSMs written as an if/else-if chain (`c39fcb1`, pushed), including ternaries that branch coverage rewrites (`dca13ad`, pushed); FSMs without an enum may keep the state in a case item (`64573dd`, pushed). |

Of the wider wish list, SDF, UPF, VHDL and AMS are not started; see
"Roadmap". The debugger features of the wish list exist since 2026-12-02 as
ODS (done item 23). Since 2026-12-03 the simulator records UVM debug data
itself (`--uvm-debug`: factory, topology, sequences, config and resource
databases), and ODS shows it and keeps a whole run in one indexed database
(done item 27). Since 2026-12-04 it simulates X with `--x-prop`, optimistic
or pessimistic, and ODS shows the X (done item 28); Z is not yet a value of
its own.

## Where everything is

The work is a set of git branches plus files in these places:

| What | Path |
|---|---|
| GitHub fork (public) | https://github.com/jagadeeshrg-afk/verilator-uvm |
| Pushed branch: assertion fixes | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fix-goto-rep-first-cycle (head `08d3db8`, two commits on upstream `f536f24`) |
| Pushed branch: FSM coverage fix | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-active-low-reset (head `de70449`, one commit on top of `08d3db8`; pushed 2026-12-02) |
| Pushed branch: FSM arcs inside `if`/`else` | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-ifelse-arcs (head `3fae042`, one commit on top of `de70449`; pushed 2026-12-02; has all four fixes) |
| Pushed branches: FSM fixes 5 to 7 | Each on top of the one before, pushed 2026-12-02: https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-ifchain-arcs (head `c39fcb1`, FSM arcs inside if-chain branches, on top of `3fae042`), https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-branch-ternary (head `dca13ad`, ternaries under branch coverage) and https://github.com/jagadeeshrg-afk/verilator-uvm/tree/fsm-cov-nonenum-hold (head `64573dd`, holds in FSMs without an enum; has all seven fixes) |
| Pushed branch: assertion fix 8 | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/sva-same-edge-pass (head `6f35f78`, pass actions on a failing edge, on top of `64573dd`; pushed 2026-12-03; has the first eight fixes) |
| Pushed branch: assertion fix 9 | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/sva-or-reject (head `778ead6`, an `or` that fails, on top of `6f35f78`; pushed 2026-12-03; has all nine fixes) |
| Pushed branch: UVM debug capture | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/ovs-uvm-debug (head `7661c4e`, `--uvm-debug`, on top of `778ead6`; committed 2026-12-03, pushed 2026-12-04) |
| Pushed branch: four-state simulation | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/four-state (head `c99b9cb`, `--x-prop`, on top of `7661c4e`; committed and pushed 2026-12-04; has all eleven commits), checked out in the worktree below |
| Verilator worktree for the new work (WSL) | `/home/jagadeesh/vl-ovs`: a git worktree of the clone with its own build (`export VERILATOR_ROOT=~/vl-ovs`); test logs in `~/vl-ovs-tests` |
| Verilator source clone (WSL) | `/home/jagadeesh/verilator`, from Windows `\\wsl.localhost\Ubuntu\home\jagadeesh\verilator` |
| Remotes in the clone | `origin` = the fork, `upstream` = verilator/verilator |
| Built Verilator (with all nine fixes) | `/home/jagadeesh/verilator/bin/verilator` (5.055 devel) |
| Build tools installed without sudo | `/home/jagadeesh/vl-deps` (load with `. ~/vl-deps/env.sh`) |
| Accellera UVM 2020.3.2 kit | `/home/jagadeesh/uvm` (not `/root/uvm`) |
| Work area (WSL) | `/home/jagadeesh/vl-work` (probes, UVM bus testbench, test logs) |
| This folder (durable copy) | `C:\Users\Jagadeesh\Documents\Default Project\verilator-uvm` |
| This folder in git (first pushed 2026-12-03, last 2026-12-04) | https://github.com/jagadeeshrg-afk/verilator-uvm/tree/tools: branch `tools`, its own history apart from Verilator's. The folder is the working copy: commit here and push with Windows git (Python caches and editor swap files are ignored). |
| Traffic controller project | `C:\Users\Jagadeesh\Documents\Default Project\nemotron\projects\traffic_controller` (moved here on 17 Nov) |
| Traffic controller Verilator flow | `...\nemotron\projects\traffic_controller\sim\verilator` |
| ODS debugger toolkit | `C:\Users\Jagadeesh\Documents\Default Project\verilator-uvm\ods` (`ods.py`, `README.md`) |
| ODS outputs in the traffic flow | `sim/verilator/ods_debug.html` (tb_simple run, from `make ods`), `sim/verilator/ods_debug_uvm.html` (UVM run traced in `~/vl-work/ods_uvm`), DUT replay in `~/.cache/traffic_vl/ods_replay_dut` (and `ods_replay_tb_simple` from `make ods-replay`) |
| Page server for the app's browser pane | `nemotron\.claude\launch.json` (`ods-viewer`: Python `http.server` on 127.0.0.1:8765 serving `sim/verilator`) |
| Patched GTKWave (done item 26) | Installed in `/home/jagadeesh/vl-deps/gtkwave` (`bin/gtkwave`); sources edited in `verilator-uvm\gtkwave\overlay\src`, built in `~/vl-deps/src/gtkwave/work` (upstream copy beside it in `gtkwave-gtk3-3.3.126`); downloads in `~/vl-deps/downloads/gtkwave` and `~/vl-deps/debs/gtkwave`; unpacked packages in `~/vl-deps/root` |
| GTKWave GUI test | `verilator-uvm\gtkwave\test` (Xvfb `:97`); work files and screenshots in `~/.cache/traffic_vl/gtkw_test` |
| Guideline skills and reference PDFs | `C:\Users\Jagadeesh\Documents\Default Project\vlsi_dv_guidelines` |
| This conversation's history | `C:\Users\Jagadeesh\.claude\projects\C--Users-Jagadeesh-Documents-Default-Project-nemotron\d9a68de8-41eb-48ec-b259-60de37772d45.jsonl` |

### Contents of this folder

| Item | Purpose |
|---|---|
| `TOOL_UPDATES.md` | List of the tool updates done: Verilator, GTKWave, UVM, helper tools, flow and scripts |
| `README_TOOL_USAGE.md` | How to use the tools: shell setup, Verilator options and scripts, the traffic flow's targets, GTKWave and the ODS session, ODS commands and the debugger page, time travel, UVM, coverage, helper tools, pitfalls |
| `PRD_PROGRESS.md` | Progress tracker against the OpenVerify Suite PRD (`features of verilator 1.docx`): status of all 41 requirements |
| `patches/0001-Fix-goto-repetition-never-matching-in-its-first-cycl.patch` | First pushed commit as a git patch |
| `patches/0002-Fix-missed-failures-after-a-goto-repetition.patch` | Second pushed commit as a git patch |
| `patches/0003-FsmDetect-recognize-active-low-reset-in-two-process-.patch` | Third pushed commit, the FSM coverage fix (`de70449`), as a git patch |
| `patches/0004-FsmDetect-extract-arcs-from-transitions-inside-case-.patch` | Fourth pushed commit, FSM arcs inside `if`/`else` (`3fae042`), as a git patch |
| `patches/0005-FsmDetect-extract-arcs-from-transitions-inside-if-ch.patch` | Fifth pushed commit, FSM arcs inside if-chain branches (`c39fcb1`), as a git patch |
| `patches/0006-FsmDetect-follow-temporaries-into-the-next-state-var.patch` | Sixth pushed commit, ternaries under branch coverage (`dca13ad`), as a git patch |
| `patches/0007-FsmDetect-accept-holds-in-non-enum-FSMs.patch` | Seventh pushed commit, holds in FSMs without an enum (`64573dd`), as a git patch |
| `patches/0008-Run-the-pass-action-of-an-attempt-that-passes-on-a-f.patch` | The local commit `6f35f78` (pass actions on a failing edge) as a git patch |
| `patches/0009-Reject-an-or-of-fixed-length-sequences-when-every-op.patch` | The pushed commit `778ead6` (an `or` that fails) as a git patch |
| `patches/0010-Add-uvm-debug-record-UVM-factory-topology-sequence-a.patch` | The pushed commit `7661c4e` (`--uvm-debug`) as a git patch |
| `patches/0011-Add-x-prop-four-state-simulation-with-X-masks.patch` | The pushed commit `c99b9cb` (`--x-prop`) as a git patch (`git am` all eleven, in order, onto a fresh clone) |
| `scripts/json2stems.py` | Builds GTKWave's "stems" file (for its source browser) from Verilator 5.055 `--json-only` output |
| `ods/` | ODS debugger toolkit: `ods.py` command line, `odslib/` modules, `viewer/` (HTML page template), `replay/` (checkpoint harness template), `tests/` (with `tests/data`, a `--uvm-debug` capture and its testbench), `README.md` |
| `gtkwave/` | The patched GTKWave (done item 26): `overlay/src/` (changed and new GTKWave sources), `gtkwave-3.3.126-ods.patch` (the same as one patch), `build.sh` (fetch, setup, build, patch), `packages-build.txt`, `packages-test.txt`, `test/` (GUI test: `gui_harness.sh`, `step.sh`, `regression.steps`, `xkbshim.c`), `README.md` |
| `tests/goto_sem2.sv` | Experiment: goto repetition first-cycle bug |
| `tests/goto_fail.sv` | Experiment: failures after a goto repetition |
| `tests/goto_not.sv` | Experiment: goto inside `not`, `or`, `and` |
| `tests/abort_goto.sv` | Experiment: `sync_reject_on` failure counts with goto |
| `tests/sametick.sv` | Experiment: a failure and a pass on the same clock edge |
| `tests/or_scope.sv` | Experiment: `or` of multi-cycle sequences, and a pass action without `else` |
| `tests/or_negated.sv` | Experiment: `not` of a multi-cycle `or`, with pass and fail counts per attempt |
| `tests/goto_range.sv` | Experiment: ranged goto `b[->M:N]` followed by a check |
| `uvm_bus/` | UVM testbench built from the skill templates (working copy: `~/vl-work/uvm_bus`) |
| `scripts/wsl_deps.sh` | Downloads autoconf, help2man, z3 and friends as .deb files and unpacks them into `~/vl-deps` (no sudo) |
| `scripts/wsl_env.sh` | Writes `~/vl-deps/env.sh` |
| `scripts/wsl_configure.sh` | Runs `autoconf` and `./configure` in `~/verilator` |
| `scripts/wsl_build.sh` | Builds the optimized Verilator binary (`make -C src opt`) |
| `scripts/wsl_regr.sh` | Runs named regression tests, e.g. `wsl_regr.sh mylabel t_assert_goto_rep 't_sequence_*'` |
| `scripts/wsl_runsv.sh` | Builds and runs one small `.sv` file whose top module is `t` |
| `scripts/wsl_probes.sh` | Lints the 54 one-construct feature probes and lists accepted / rejected |
| `scripts/vcd_peek.py` | Prints value changes of chosen signals from a VCD file |
| `scripts/vl-deps-env.sh` | Copy of `~/vl-deps/env.sh` |

## Done (with measurements)

1. **Verilator built from source** in WSL without root: 5.055 devel, 22 minutes
   single-threaded under WSL's 4 GB memory cap.
2. **UVM runs on it** (unmodified Accellera UVM 2020.3.2):
   - Traffic controller UVM testbench: runs to `$finish`; scoreboard 646
     checks, 0 errors; 0 UVM errors. Since the RTL fix of 2026-12-02 it
     passes with 0 assertion failures (before that, 2 assertions caught real
     design issues; see "Traffic controller").
   - UVM bus testbench: no Verilator errors; `dut_base_test` and
     `dut_rand_test` (seeds 1 and 7) pass with 0 UVM errors and 0 assertion
     failures.
3. **Feature probes**: 54 one-construct files linted, 36 accepted, 18 rejected.
4. **Fix 1 (commit `ef1f00b`): goto repetition first cycle.** `b[->N]` ignored
   an occurrence of `b` in the cycle the repetition starts, so
   `a |-> b[->1]` never matched when `b` was true with `a`, and
   `a |=> b[->1]` skipped `b` in the cycle after `a`. Directed test cases fail
   without the fix and pass with it.
5. **Fix 2 (commit `08d3db8`): missed failures after a goto repetition.**
   `a |-> b[->1] ##1 c` with `c` false was never reported, nor was an `and`
   operand containing such a sequence. Now 4 of 4 should-fail cases in
   `tests/goto_fail.sv` report their failure and should-pass cases still
   pass. New test cases fail without the fix and pass with it. The ranged
   form `b[->M:N]` is deliberately unchanged (see open issues).
6. **Regression**: 192 of 193 assertion, sequence, property and cover-sequence
   tests pass with both fixes. The one failure is explained in open issue 1.
7. **Pushed** both commits to the fork (head `08d3db8`), from Windows git with
   Git Credential Manager. Use Windows git for pushes; a push from WSL git
   hung in its network step.
8. **Waveforms**: VCD works and GTKWave 3.3.126 loads the traffic controller's
   `wave.vcd` (164 signals). FST also works after adding LZ4; it is used only
   for the browse copy of item 16.
9. **DPI-C** verified (2026-12-01).
10. **Coverage pipeline wired into the traffic controller flow** (`make coverage`: cov-simple, cov-uvm, cov-report; `--coverage` all six types, `coverage.vlt` excludes the UVM library; `make run` untouched). Pipeline proven on the simple testbench, then the 7-minute UVM build, merged into `coverage/merged.dat` with `report.txt`, `annotated/` and `merged.info`.
11. **Fix 3 (commit `de70449`, branch `fsm-cov-active-low-reset`, pushed 2026-12-02):
    FSM coverage with an active-low reset** (`src/V3FsmDetect.cpp`). Verilator
    turns `if (!rst_n) <reset> else <commit>` into `if (rst_n) <commit> else
    <reset>` before FSM detection, and the detector only looked for the reset
    in the first arm, so such FSMs silently got no FSM coverage. Now both arm
    orders (and the active-low ternary) are accepted and the reset is marked
    active-low. Test `t_cover_fsm_active_low_reset` covers all states and arcs
    and a reset taken in RUN (the reset arc counts exactly once); it fails
    without the fix. All 230 `t_cover*` tests pass (3 trace tests report
    "VCD miscompares" only because the `wavediff` tool is not installed here;
    their VCDs match the expected files signal by signal). Saved as
    `patches/0003-...`. Traffic controller at the time: FSM states 7 of 9
    (the RTL then never entered WE) and arcs 1 of 9 (most transitions were
    not extracted until fix 4); now 9 of 9 and 11 of 32 (item 17).
12. **UVM 2020.3.2 with DPI** (2026-12-02): the traffic controller UVM
    testbench built with `uvm_pkg_all_v2020_3_2_dpi.svh`, `--vpi` and
    `test_regress/t/uvm/v2020_3_2/dpi/uvm_dpi.cc` (404 s build) runs to
    `$finish` with 0 UVM warnings (the two `NO_DPI` warnings are gone), 0 UVM
    errors, scoreboard 646 checks and 0 errors. Scratch build only; the
    project flow still uses the no-DPI package.
13. **GTKWave source navigation** (2026-12-02): GTKWave's `xml2stems` needs
    Verilator XML, which 5.055 no longer writes, so `scripts/json2stems.py`
    builds the same "stems" file from `--json-only` output. It matches
    `xml2stems` on modules, instances and named blocks, and adds the
    interface module and real line ranges. With it, GTKWave's Search > Open
    Source Definition on `sim_top.tb.dut.state_q` started the source browser
    (rtlbrowse) without errors (driven by a Tcl script; the displayed source
    was not inspected). GTKWave refuses its source browser on VCD
    ("Unsupported dumpfile type for rtlbrowse"), so this needs an FST copy of
    the waveform (`vcd2fst`); you approved that copy on 2026-12-02 (item 16).
14. **Fix 4 (commit `3fae042`, branch `fsm-cov-ifelse-arcs`, pushed
    2026-12-02): FSM arcs from transitions inside `if`/`else`**
    (`src/V3FsmDetect.cpp`). The extractor read only a case item's first
    statement, so `S_IDLE: if (start) state_d = S_RUN;` gave no arc. A small
    dataflow over each case item now collects every constant the next state
    can take, through `if`/`else`, nested `case` and ternaries; holds add no
    arc; non-constant targets, part-select writes and task calls still give
    no arcs. New test `t_cover_fsm_case_branches` fails without the fix; 6
    existing tests gain 13 real arcs (goldens updated, no existing count
    changed); all 231 `t_cover*` tests pass. Saved as `patches/0004-...`.
15. **`wavediff` installed** (2026-12-02, with your OK): wavetools v0.1.3, the
    release Verilator's CI pins, unpacked into `~/vl-deps/root/usr/bin`
    without root. The three waveform-compare coverage tests now pass with a
    real compare.
16. **GTKWave source browsing in the traffic flow** (2026-12-02, FST copy
    approved by you): `make browse` / `run.sh --browse` build `design.stems`
    with `json2stems.py` and `wave_browse.fst` from `wave.vcd`, then open
    GTKWave with the source browser. On `tb_simple`, `wavediff` found no value
    difference between the VCD and the FST copy (6,828 lines differ only in
    number formatting), and Open Source Definition started `rtlbrowse`. The
    stems for the UVM testbench (`STEMS_TB=top_tb`, the `run.sh --browse`
    default) also build (6 s of JSON output; `sim_top.tb` is `top_tb`, `dut`
    maps to `rtl/traffic_controller.sv`). The browser window itself was not
    inspected (screen access was declined).
17. **Traffic controller passes** (2026-12-02): after the RTL fix (see
    "Traffic controller" below), the assertion self-test, `tb_simple` and the
    UVM testbench all PASS with 0 assertion failures, and `make coverage`
    gives meaningful FSM coverage with fixes 3 and 4 (states 9 of 9, arcs 11
    of 32; the uncovered arcs are untested emergency choices and reset during
    operation). Builds moved to `~/.cache/traffic_vl` because WSL's `/tmp` is
    a 2 GB in-memory file system that two UVM builds filled.
18. **Fix 5 (commit `c39fcb1`, branch `fsm-cov-ifchain-arcs`, pushed
    2026-12-02): FSM arcs inside if-chain branches** (`src/V3FsmDetect.cpp`,
    2026-12-02). An FSM written as an `if`/`else if` chain on the state, not a
    `case`, was dropped entirely when any branch was not a single simple
    statement, so `if (state_q == IDLE) begin if (start) state_d = RUN; end`
    gave no FSM coverage. Branches now use fix 4's dataflow, including every
    leaf of a nested ternary in a chain that V3Const folded; every branch
    still needs a constant target. New tests `t_cover_fsm_ifchain_branches`
    (with line coverage) and `t_cover_fsm_ifchain_branches_fold` (without, so
    chains ending in `else` are folded) fail without the fix and give the same
    34 arcs; four chains that must stay undetected still are. One existing
    test FSM (`t_cover_fsm_two_proc_multi`) is now detected. All 233
    `t_cover*` tests pass, and so do Verilator's whitespace, C++ style, test
    style and copyright checks. Saved as `patches/0005-...`. Ternaries under
    branch coverage were still missed; fix 6 (item 19) covers them.
19. **Fix 6 (commit `dca13ad`, branch `fsm-cov-branch-ternary`, pushed
    2026-12-02): FSM arcs through the temporaries of branch coverage**
    (`src/V3FsmDetect.cpp`, 2026-12-02). With branch coverage (part of
    `--coverage`), Verilator rewrites every ternary into an `if`/`else` that
    sets a temporary (`__VlemCond_*`) and then copies it into the next state,
    so `state_d = start ? (fast ? RUN : LOAD) : IDLE;` gave no arcs, and an
    if-chain, or a case with no other supported item, was not detected at
    all. The dataflow now tracks the constants that blocking assignments
    leave in other variables, joined over all paths; a variable written by a
    nonblocking assignment or not set on every path stays unknown. New test
    `t_cover_fsm_branch_ternary` (compiled with `--coverage`) fails without
    the fix: there, the case, if-chain and one-block FSMs got no coverage at
    all. With it, all five of its FSMs get every arc, and its two items that
    must stay without arcs still have none. `inline_u` in
    `t_cover_fsm_empty_reset` is now detected. All 234 `t_cover*` tests and
    the style checks pass. The traffic controller is unaffected: its next
    states are plain constants. Saved as `patches/0006-...`.
20. **Fix 7 (commit `64573dd`, branch `fsm-cov-nonenum-hold`, pushed
    2026-12-02): holds in FSMs without an enum** (`src/V3FsmDetect.cpp`,
    2026-12-02). An FSM with localparam, parameter or literal states infers
    its states from its transition values, and a case item that keeps the
    state (`default: state_d = state_q;`, `RUN: state_d = done ? DONE :
    state_q;`) counted as a non-constant target, so the whole FSM was dropped
    with a COVERIGN warning, with or without branch coverage. A single
    assignment is now read leaf by leaf: constants are states, holds add
    nothing, and every constant is still checked for conflicting labels; an
    X/Z constant or a non-constant expression still gives the warning. New
    tests `t_cover_fsm_nonenum_hold` (FSM coverage only) and
    `t_cover_fsm_nonenum_hold_cov` (`--coverage`) fail without the fix and give
    the same arcs; `t_cover_fsm_nonenum_unsupported_bad` keeps its two
    warnings. All 236 `t_cover*` tests and the style checks pass, with no
    existing expected output changed. Saved as `patches/0007-...`.
21. **Fix 8 (commit `6f35f78`, branch `sva-same-edge-pass`, pushed
    2026-12-03): the pass action of an attempt that passes on a failing edge**
    (`src/V3AssertNfa.cpp`, 2026-12-02). When one attempt failed on a clock
    edge, another attempt passing on that edge skipped its pass action
    (implications with a plain antecedent): 19 attempts gave 17 passes and 1
    failure. Every attempt now runs its own action (IEEE 1800-2023 16.12): 18
    passes and 1 failure (`tests/sametick.sv`). New test
    `t_assert_pass_fail_same_edge`, with and without a fail action, fails
    without the fix; `t_property_nfa_counts` had encoded the skipped pass and
    now expects 11 passes. 196 of 197 assertion tests pass, the failure being
    issue 1. Saved as `patches/0008-...`.
22. **Fix 9 (commit `778ead6`, branch `sva-or-reject`, pushed 2026-12-03): an
    `or` that fails** (`src/V3AssertNfa.cpp`, 2026-12-02). An `or` of
    multi-cycle sequences was built as a merge that could match but never
    fail, so `a |-> (##1 x) or (##2 y)` with x and y false passed. When the
    `or` is the whole consequent of an implication or the whole property, and
    its operands flatten to at most 8 fixed-length alternatives (booleans,
    fixed delays, one per delay of a bounded range, bounded consecutive
    repetition of a boolean, nested `or`), it is now a product automaton of
    at most 256 states: it matches where its first alternative completes and
    fails on the edge where its last alternative fails (IEEE 1800-2023
    16.9.7). The failing `or` exposed two faults in negated properties, fixed
    in the same commit: the pass action of `not P` ran when P matched with no
    final condition left to check, and when several threads of P failed on
    one edge, the fail action of `not P` was replayed although those attempts
    passed; the pass action is now replayed instead (16.12). New test
    `t_assert_or_reject` (15 properties, each checked for its number of
    failures and the time of the last, and the negated ones also for their
    passes) fails without the fix. Two upstream expectations change: in
    `t_property_nfa_composites`, an `or` whose operands both fail now fails
    once (was 0), and in `t_property_nfa_counts`, `neg_chain_fail` is 1 (was
    2; on that edge one attempt's operand matched and two failed). 197 of 198
    assertion tests pass, the failure being issue 1, and the style checks
    pass. The experiments give the standard's counts: `tests/or_scope.sv` O1
    to O6 and `tests/or_negated.sv` N1 to N4. Saved as `patches/0009-...`.
23. **ODS debugger toolkit** (2026-12-02), in `ods/` (usage in
    `ods/README.md`). Python standard library only; GTKWave unchanged and
    driven through its Tcl interface. It reads the `--json-only` netlist, the
    VCD, coverage `.dat` files and logs, and provides:
    - **Driver tracing and cause chains**: drivers and loads of any signal;
      for any value change, the process is re-run with the recorded values to
      find the assignment that ran, its if/case decisions and its sources,
      step by step back through time. Traffic run: 16,876 changes explained
      in 1.3 s; `state_q` at 355 ns traces to `timer_q == 0` through line 173.
    - **Source to wave** and statement-level wave to source.
    - **Assertions**: every concurrent assertion found in the sources and
      evaluated attempt by attempt from the waveform. On the SVA self-test
      all 17 failures it provokes are found at Verilator's times; on
      `tb_simple` all 29 assertions agree with the log.
    - **Coverage explorer**, **UVM views** (topology, connections, factory,
      sequences, messages; from sources and the log), **transaction
      streams**, **block schematics** and fan-in/fan-out cones.
    - **Time travel**: the DUT replayed alone with its recorded inputs,
      built with `--savable` (not possible for the whole testbench:
      `--timing` excludes `--savable`), 15 checkpoints, replay identical to
      the recording; restore and re-simulate to any time, and what-if runs
      (`force_switch_i=1` at 4400 ns: outputs differ from 4405 ns).
    - **GTKWave**: one-shot trace scripts, and a session script (enum names,
      double-click a signal to add its drivers' inputs, `ods::why`,
      `ods::src`), checked by running GTKWave on them.
    - **HTML debugger page** (`make ods`): waveform, source with coverage
      counts, Drivers, Why, Schematic, Log and Time-travel tabs, checked in a
      browser. 10 tests in `ods/tests` pass.
    Finding: the replay matched the recording only when inputs that change
    at a clock edge were applied before it: `tb_simple` raced with the clock
    (fixed, done item 24).
24. **`tb_simple` clock race fixed** (2026-12-02, with your OK). The
    testbench set the DUT's inputs, and released reset, with blocking
    assignments right after `@(posedge clk_i)`, racing the DUT's `always_ff`
    at that same edge (the standard leaves the order open; Verilator ran the
    testbench first). It now drives them with nonblocking assignments, as the
    UVM driver does; the original is in `backup_2026-12-02\tb\`. Checked:
    `tb_simple` passes (0 assertion failures, 827 cycles, all 29 assertions
    agree with ODS's evaluation); ODS finds no register update that needs a
    race (new test `test_no_clock_races`; 11 ODS tests pass), and the DUT
    replay matches the run with inputs applied after the clock edges. The
    old testbench, rebuilt from the backup in a scratch directory, still
    replays only with inputs before the edge (16 racing updates, the reset
    release included). Stimulus now reaches the DUT one cycle later than in
    the racing run, so coverage moved: line, branch, toggle and FSM (9 of 9
    states, 11 of 32 arcs) unchanged; DUT expression coverage 75% to 71%
    (merged 130 to 126 of 218), because the force-switch pulses no longer
    landed on a yellow phase (restored by Test 6, done item 25). The check
    also found an ODS bug, fixed: the replay and the cause analysis treated
    the asynchronous reset as a clock (a sensitivity signal the block tests
    is an asynchronous control, applied and sampled like data).
25. **`tb_simple` Test 6: force switch during each yellow phase**
    (2026-12-02, with your OK). Four times in a row it waits for a yellow
    to start, pulses `force_switch_i` (seen by the DUT in the yellow's second
    cycle) and checks that the next green of the rotation (EW, WE, NS, SN)
    is on in the cycle after the forced edge, with no yellow (message
    `TB_FORCE_YELLOW`). `tb_simple` passes: 970 cycles, 0 errors, 0
    assertion failures; in the waveform each forced yellow lasts 2 cycles
    instead of 6. Mutation check: without the pulse the test fails 4 times.
    Coverage: the `force_switch_i` terms of the four yellow states (lines
    186, 239, 291, 343) are hit again, DUT expression coverage back to 85 of
    114 (75%); merged: expressions 137 of 234, lines 127 of 266, toggles 321
    of 464 (the test adds its own points), branch, FSM (9 of 9, 11 of 32)
    and covergroups (74.3%) unchanged. ODS: no races, DUT replay matches
    with inputs after the clock edges (16 checkpoints).
26. **GTKWave patched for driver tracing** (2026-12-03), in `gtkwave/`
    (usage: `README_TOOL_USAGE.md` section 5; details: `gtkwave/README.md`).
    GTKWave 3.3.126 (Ubuntu's GTK3 source with the Debian patches; about
    33 MB of source and `-dev` packages fetched with your OK) is built
    without root into `~/vl-deps/gtkwave`. `/usr/bin/gtkwave` is untouched,
    and the new binary uses no library that the system's GTKWave does not.
    The change is 11 files, +2001 and -7 lines; 1825 of them are the new
    `srcview.c`. It is kept as an overlay of the changed sources and as
    `gtkwave-3.3.126-ods.patch`. `build.sh` fetches, unpacks and builds, and
    writes the patch again. With the ODS session answering, GTKWave now has:
    - **Zoom:** `z` and `Shift+Z` zoom in and out around the marker, one step
      at a time; `f` shows the whole run.
    - **`t` on a selected signal** traces its driver at the marker. The
      signal and the driver's inputs are added and highlighted, and a source
      window opens at the driving line with the decisions on its path. At
      2 µs, `timer_q` gives `traffic_controller.sv:391 timer_q = 14 (was 15),
      set at 1995000ps by always_ff @ traffic_controller.sv:385, on the
      clk_i edge`.
    - **Right-click a signal: Driver and Load.** Driver adds the fan-in and
      Load the fan-out, and the source window shows where the signal is
      written or read. `state_q` is driven by `state_d`, `rst_ni` and
      `clk_i`, and drives 16 signals.
    - **Source window values:** every signal shows its value at the marker,
      with enum names. When the marker moves, the values follow and the
      traced driver is traced again, with no rows added: `timer_d` goes from
      line 334 at 2735 ns to line 230 at 615 ns. Double-click a signal there
      for its driver; Back and Esc also work.
    - **Speed:** the session's helper (`ods.py serve`) loads the design and
      the waveform once (1.9 s), then answers in 0.6 ms (median of 59, at
      most 2.3 ms). A separate `ods.py driver` run takes 2.7 s each time.

    Three GTKWave bugs were fixed on the way:
    - With Tcl 8.6.17 its callback variables lost every second value. A
      `TCL_LIST_ELEMENT` set on a variable that has a value leaves it
      undefined. For the stock GTKWave, the session script has a workaround.
    - The `-R` repeat script stopped for good if it came due while another
      script ran.
    - A signal-tree double-click told Tcl before adding the signal.

    Checked:
    - The GUI regression passes 23 of 23 checks on a private virtual
      display (Xvfb; nothing on your screen). It covers a tree double-click
      without duplicate rows, `f`/`z`/`Shift+Z` centred on the marker,
      Driver, Load, `t`, the marker follow, a source double-click, Back and
      Esc.
    - ODS tests pass 15 of 15. The 4 new ones run the session's Tcl against
      a stub of GTKWave, including in a tclsh that has Tcl's bug.
    - The stock GTKWave still runs the session, with repeated tree
      double-clicks.

    Not checked: a real desktop. You declined screen access, so every GUI
    check ran on the virtual display, which has no window manager.
27. **UVM debug in the simulator, resource and transaction views, unified
    database** (2026-12-03; usage: `README_TOOL_USAGE.md` section 7 and
    `ods/README.md`; Verilator details: `TOOL_UPDATES.md`).
    - **Simulator:** `verilator --uvm-debug` (commit `7661c4e` on branch
      `ovs-uvm-debug`, worktree `~/vl-ovs`, pushed 2026-12-04; patch 0010). The
      bundled UVM 2020.3.2 package carries hooks that only this option
      compiles in, placed without moving any line. The run writes
      `ovs_uvm_debug.jsonl`: every factory creation with the override chain
      behind it, every override with its outcome, conflicts (kept, replaced,
      identical, duplicate, late, shadowed, unused, chain, loop), the
      component tree with ports and connections, phases, objections, the
      sequence tree with item requests, grants, sends and completions,
      arbitration decisions with the waiting requests, locks and grabs, config
      DB sets and gets, the resource pool, lookups, messages with file and
      line, and analysis writes. New test `t_uvm_ovs_debug` checks each kind
      (659 records); it passes, as do Verilator's copyright, docs-options,
      whitespace and test-style checks.
    - **ODS:** `ods.py uvm-debug` (13 text views, for example `factory`,
      `sequences`, `lookups --name knob`, `trace --name T`); on the page, the
      factory findings and chains, topology, sequence tree, arbitration and
      lock lanes, a **Resources tab** (config DB, resource pool with readers
      and writers, lookup tracing in time order), and **transaction
      correlation**: click a transaction to move the cursor to it, zoom, add
      its signals and open its class and sequence source and the driver
      messages it caused; "In flight at the cursor" lists every stream.
    - **Unified verification database:** `ods.py db build` keeps a run's
      netlist, value changes, assertions, coverage, transactions, messages and
      UVM capture in one SQLite file with a full-text index; `db info`,
      `search`, `value` and `query` read it, and `html --db` makes the page
      from it. Measured: 2 million value changes and 250,403 UVM records give
      162 MB, built in 14.7 s, opened in 73 ms, searched in at most 7.3 ms,
      a value found in 0.2 ms. The traffic design's database (3.6 MB) opens
      in 96 ms.
    - Checked: 39 ODS tests pass (24 new). In the browser pane: the Resources
      tab, field tracing, the log's source links, sequence-tree zoom,
      transaction clicks, the in-flight list and outlines, with no console
      errors. Found and fixed on the way: a narrow window hid the left panel,
      "read 0x" counts read like hex, `db build` accepted missing files, and a
      database made from a VCD alone had no signal names to search.
28. **Four-state X simulation, `--x-prop`** (2026-12-04; commit `c99b9cb` on
    branch `four-state`, on top of `7661c4e`, pushed the same day; patch 0011; usage:
    `README_TOOL_USAGE.md` section 3; details: `TOOL_UPDATES.md`).
    - **Simulator:** a new pass, V3XProp, gives every four-state variable a
      mask of its unknown bits (`v__Vxp`, traced beside it) and carries it
      through every assignment, operator (IEEE 1800 rules for 0, 1 and X),
      port and instance pin. Uninitialized, undriven and unconnected
      signals start X, and a select past the end reads X. `--x-prop
      optimistic`: an X `if` condition takes the else branch and `case`
      matches as `===`. `--x-prop pessimistic`: an X condition, selector or
      item makes every target X, and an X `?:` condition gives all X.
      `$isunknown`, `===` and `!==` read the masks. V3Const keeps `if`
      statements whole until the pass has run.
    - **ODS:** reads the masks (`Wave` merges them; `ods.py xmerge` writes a
      VCD in which GTKWave shows the x bits), and explains the value a run
      starts with as that ("no assignment had run yet (X: nothing has written
      it)") instead of blaming the first clock edge. 43 ODS tests pass.
    - **Checked:** the four new Verilator tests; every `case`, `casez`, `if`
      and X test in both modes (67 of 84 pass; the 13 that fail only with
      the option check statistics or `--x-assign` values, or wait for an X
      that never leaves, except one in pessimistic mode that follows that
      mode's rule); two samples of 100
      regression tests (97 and 93 pass, failures only of those kinds);
      Verilator's dist checks; the traffic controller's `tb_simple` in both
      modes (PASS, 0 assertion failures; the DUT registers are X until the
      reset at 5 ns, nothing is X at the end). The runs found five bugs in
      the pass, all fixed (`TOOL_UPDATES.md` lists them).

## Open issues (next work)

**In progress (2026-12-02, assertion gaps).** Fixes 8 and 9 (done items 21
and 22) are pushed (2026-12-03, on your OK): `6f35f78` on branch
`sva-same-edge-pass`, and `778ead6` on `sva-or-reject` on top of it
(patches 0008 and 0009). The clone's source and binary are at `778ead6`. Still open: abort counts (issue 1), an `or` with an
unbounded operand (issue 2), ranged goto (issue 3), and whether a pass
action without `else` should get the default `$error` (your decision;
`tests/or_scope.sv`, case P1). Also seen, not changed: without an
implication, an edge where several attempts succeed runs the pass action
once (`t_property_nfa_counts` expects this for `range_a ##[1:2] range_b`),
and under `not` several matching attempts give one failure. Experiments:
`tests/or_scope.sv`, `tests/or_negated.sv`, `tests/goto_range.sv`.

1. **Abort failure counts with goto repetition are approximate** (older than
   the fixes). `sync_reject_on` failure counts: abort at clock edge 7 gives 4
   (should be 7), at edge 8 gives 7 (should be 8), at edge 9 gave 9 before
   fix 1 and 8 after it. Attempts merge in the one-bit wait state, and a
   thread can be counted at both ends of a same-tick link. Because of this,
   `t_property_abort_implication` fails on the pushed branch (8 where 9 is
   expected); the first commit's message says so.
2. **An `or` with an operand that waits without bound never fails.** Fix 9
   (`778ead6`, pushed) makes an `or` of fixed-length or bounded operands fail
   when every operand fails (`tests/or_scope.sv`, O1 to O6), if the `or` is
   the whole consequent of an implication or the whole property. An operand
   that waits without bound, such as a goto, still never fails
   (`tests/goto_not.sv`, case O2); that needs per-attempt tracking. An `or`
   inside a longer sequence, under `throughout` or an abort operator, or with
   more than 8 alternatives or 256 product states keeps the old merge too,
   which cannot fail.
3. **Ranged goto `b[->M:N]` followed by a check never fails** (still weak
   everywhere), because a later occurrence could still match; needs proper
   per-thread rejection for ranges.
4. **One outcome per clock edge**: fixed by fix 8 (`6f35f78`, pushed): 19
   attempts now give 18 passes and 1 failure, as the standard says
   (`tests/sametick.sv`).
5. **An FSM whose register block has an empty reset branch**
   (`if (rst) begin end else state <= state_next;`) is detected only with
   branch coverage on: `two_proc_u` in `t_cover_fsm_empty_reset` has FSM
   coverage with `--coverage-line --coverage-branch` but not with
   `--coverage-line` alone. Seen while testing fix 5, which does not touch
   this path; not investigated.
6. **Before an upstream pull request:** run `clang-format` on
   `V3FsmDetect.cpp` (not installed in WSL; the code was formatted by hand to
   the 99-column limit). All seven commits are on the fork (fixes 5 to 7
   pushed 2026-12-02); opening a pull request to verilator/verilator needs
   your OK.
7. The remaining gaps in the next table.
8. Resolved: `tb_simple` raced with the clock (fixed, done item 24) and,
   after the fix, no longer tested a force switch during a yellow (Test 6,
   done item 25).
9. **ODS gaps**: the UVM views are made after the run, not refreshed while it
   runs; no protocol decoders (AXI, APB, AHB, PCIe, USB, Ethernet);
   `--uvm-debug` hooks only the bundled UVM 2020.3.2 package (another
   single-file package can be prepared with `nodist/ovs_uvm_instrument`);
   UVM's own transaction recorder is still not used; class code writing
   through virtual interfaces is not in the netlist model (no drivers shown
   for such signals); schematics are block level; the page holds the whole
   waveform in memory (the database does not).
10. **Patched GTKWave (done item 26), not done:**
    - It is not checked on a real desktop (WSLg), only on the virtual display.
    - `t`, Driver, Load and the source window need the patched build. The
      stock GTKWave keeps only the tree double-click and the `ods::` commands.
    - GTKWave shows the last part of each name, so a comment line names the
      scope when drivers come from another instance.
    - Values are in the waves' radix (hex by default).
    - The patch is for 3.3.126 (GTK3). Upstream GTKWave has since moved on,
      so it would need porting before it could be offered there.
    - The Tcl 8.6.17 behaviour could be reported to Tcl and to GTKWave.
      Reporting needs your OK.
11. **`--uvm-debug` (done item 27)** is pushed (`7661c4e` on
    `ovs-uvm-debug`, 2026-12-04, on your OK). `t_dist_lint_py` was not run,
    because mypy, pylint and ruff are not installed.
12. **`--x-prop` (done item 28)** is pushed (`c99b9cb` on `four-state`, on
    top of `7661c4e`, 2026-12-04, on your OK). Not covered
    yet: Z as a value of its own (it reads as X, so Z propagation, bus
    resolution and strengths are missing), unpacked arrays, class and
    interface members, variables of functions and tasks (a call returns X
    when an argument has an X bit), X in `$display` (prints 0), edges to and
    from X, `case inside` and `case matches`, and with `optimistic` a `casex`
    item that is not a constant or a `casez` one holding a `z` (an X selector
    bit reads as 0 there). With the option, Verilator does not report
    CASEINCOMPLETE, nor CASEOVERLAP for `casex` or items with X: lint without
    it. Speed and memory on large designs are not measured.

## Known gaps found by the probes

| Construct | Verilator 5.055 devel result |
|---|---|
| `a \|-> b[=2] ##1 c` (nonconsecutive repetition followed by more sequence) | Internal errors: duplicate declaration, "Unexpected Call", or a wrong "requires default clocking" error |
| `b[=1:2]` nonconsecutive range | Unsupported |
| `nexttime`, `s_nexttime`, `nexttime [n]` | Unsupported |
| `eventually [m:n]`, `s_eventually [m:n]` | Unsupported |
| `strong(sequence)` | Syntax error |
| Multiclock property, e.g. `a \|=> @(posedge clk2) b` | Syntax error |
| `expect` | Unsupported |
| `sequence.triggered` | Rejected |
| Assertion items inside a clocking block | Unsupported |
| `wait_order` | Unsupported |
| `bind` to an instance path | Unsupported (bind to a module name works) |
| Checker with a clocking-event argument | Syntax error |
| Module declared inside a module | Unsupported |
| Covergroup transition with repetition `(4 [*2])` | Rejected |
| Covergroup transition with goto `(1 [-> 2])` | Rejected |

## Coverage features not supported (Verilator side)

These are **not** part of Verilator and would require separate tooling (mostly ODS/GTKWave debugger-side work); none is started:

| Feature | Status | Gap |
|---|---|---|
| UCIS compatibility (Unified Coverage Interoperability Standard) | Not supported | Verilator has no UCIS reader/writer; uses its own `.dat` format plus lcov `.info` export. |
| Coverage-driven debugging GUI | Not supported | Verilator is a CLI tool; `verilator_coverage` is a Perl CLI; GTKWave is unchanged with no coverage integration. |
| Coverage closure analysis | Not supported | `--rank` shows test importance, but no formal closure/gap analysis. |
| Coverage-to-waveform correlation | Not supported | VCD and coverage are separate outputs with no linkage. |
| Coverage hole root-cause analysis | Not supported | `--annotate` flags uncovered lines (`%` markers); no automated root-cause suggestions. |

## Traffic controller: the nemotron verification report, checked

Checked on 2026-12-01 against `nemotron\projects\traffic_controller`:

| Report item | Actual state |
|---|---|
| 1. Install UVM 2020.3.2 on WSL (`~/uvm`) | Done: `~/uvm` holds "Accellera:1800.2:UVM:2020.3.2". The flow compiles the same version from Verilator's bundled copy |
| 2. Fix the SVA assertions | **Done 2026-12-01.** SVA_A13 to SVA_A16 are now `$fell(green) \|-> yellow`. SVA_A17 to SVA_A20: a lone emergency gets green within 7 cycles and keeps it while active. Added SVA_A21 to SVA_A28 (phase length caps) and SVA_A29 (one yellow, all pairs). New self-test `make run-sva-selftest` passes: each check fires once on bad input, never on good. UVM sequences now pass directed values as inline constraints (`randomize() with`), the item has legal-mode and hold constraints, and `tb_simple` Test 3 now raises the NS emergency it claimed. Added Test 5 (force switch in weightage mode). Originals are in `backup_2026-12-01\` |
| 3. `make run` with 0 errors | **Done 2026-12-02**, after the RTL fix you approved: `make run` PASS (scoreboard 646 checks, 0 errors; UVM 0 errors; 0 assertion failures); `make run-simple` PASS (0 assertion failures). Before the fix it was blocked by design issues D1 to D3 (2 and 6 assertion failures) |
| 4. `tb_simple` compiles and runs without UVM | Done: `make run-simple` builds and runs, `TB_RESULT: PASS - 827 cycles`; assertion failures as in item 3 |
| 5. `wave.vcd` opens in GTKWave | Done: GTKWave loads it, 164 signals |
| 6. `filelist.f` paths | Done: all 12 entries resolve from the project's `sim` folder (the UVM library itself is left for the user's simulator, as the file's comment says) |
| 7. `run.sh` one-command script | Done: `sim/verilator/run.sh` exists since 11 Nov (UVM run with VCD, then GTKWave) |

`uvm_macros.svh` in `sim/verilator` is a deliberate stub: the bundled UVM
file already defines every UVM macro.

**RTL fixed on 2026-12-02, with your go-ahead.** `rtl/traffic_controller.sv`
had been edited on 2026-12-01 at 20:36 (not by this work), which broke the
rotation (WE never served), let EW emergencies jump from green to green with
no yellow, lit the EW yellow lamp in `WE_YELLOW` and gave a 2-cycle EW
yellow, on top of the earlier design issues D1 to D3. The RTL now follows the
testplan: rotation EW, WE, NS, SN; every green ends through its own yellow of
normal length; the weighted green is loaded once when the green starts (D1,
D2); in emergency mode a lone emergency gets its green back after every
yellow (D3). The project's `testplan.md` lists these as D1 to D7. The version
before the fix is in `backup_2026-12-02/rtl/`. Results: assertion self-test,
`tb_simple` and the UVM testbench all PASS with 0 assertion failures.
Coverage of the DUT: branch 96.7%, expression 74.6%, toggle 69.0%, line
52.6%, FSM states 9 of 9 (was 7 of 9), FSM arcs 11 of 32 (was 1 of 9),
scoreboard covergroup 74.3% (was 64.6%).

## Roadmap for the wider wish list

Effort figures are my estimates in person-months for one engineer who
already knows the Verilator code base. Together the list is roughly 8 to 18
person-years: it is the gap between Verilator and VCS, Xcelium or Questa.

| Item | Verilator today (checked in the source or docs) | What it takes | Effort | Recommendation |
|---|---|---|---|---|
| Full UVM compatibility | Unmodified UVM 2017-1.0, 2020-3.1 and 2020-3.2 compile and run; our two UVM testbenches run | Run large testbenches (UVM Cookbook, register layer, sequence libraries) and fix what breaks, including the SVA and covergroup gaps above | 6-18 for most production testbenches; open-ended for "all" | **Continue now**: in progress, best value per effort |
| Four-state simulation | Upstream: "mostly a two-state simulator" (docs); X only randomized via `--x-assign` / `--x-initial`. Our branch `four-state` (2026-12-04, done item 28): `--x-prop` keeps a mask of unknown bits beside every four-state variable through operators, assignments, ports and pins, with optimistic or pessimistic `if`, `case` and `?:` | Still missing: Z as a value of its own, with bus resolution and strengths (`highz`, `pullup` strengths and `trireg` are unsupported); unpacked arrays, class and interface members, function and task variables; X in `$display`; edges to and from X; speed measured on large designs; agreeing the design with upstream | 20-40 more | Continue: Z next, then unpacked arrays and X edges. It is opt-in already (one option for the whole design); per module is still to do |
| SDF timing annotation | `$sdf_annotate` is parsed and ignored with a SPECIFYIGN warning; specify blocks and timing checks are ignored | SDF reader, specify path delays, timing checks with notifiers (need X, so four-state first), interconnect delays, fast scheduling for gate-level netlists | 12-24 after four-state | After four-state. Meanwhile do timing signoff with static timing analysis (for example OpenSTA) |
| Power-aware UPF | None | UPF (Tcl) reader, power domains and supply nets, corruption to X on power-down (needs four-state), isolation, retention, power state tables | 18-36 after four-state | Defer |
| Mixed-language VHDL | None | A full VHDL front end into Verilator's AST | 24-60 | Use GHDL instead: `ghdl --synth --out=verilog` turns synthesizable VHDL into Verilog that Verilator compiles. Days of setup; RTL only, no VHDL testbenches |
| AMS | Small Verilog-AMS subset (`wreal`, math functions); user-defined `nettype` unsupported | `nettype` with resolution functions for real-number modelling (3-9); true analog solving is out of scope, so co-simulate with ngspice or Xyce over DPI-C (2-4) | 5-13 | `nettype` first, if real-number modelling matters |
| Debug database | VCD, FST and SAIF output; save/restore of model state (`--savable`, which excludes `--timing`); ODS builds its debug views from VCD, the netlist JSON, coverage data and logs, and does time travel with `--savable` checkpoints of the DUT (done item 23). Since 2026-12-03, `ods.py db build` keeps a run (netlist, value changes, assertions, coverage, transactions, messages, the `--uvm-debug` capture) in one indexed SQLite file (done item 27) | FSDB is Synopsys's proprietary format and needs their licensed writer library, so an open-source fork cannot produce it. Still missing: writing the database during the run (it is built afterwards from the VCD and the capture; 2 million value changes take 15 s to import) and a more compact value store for much larger runs | 2-4 more | Use VCD with GTKWave and ODS; build a database for large runs |

## How to resume

In a WSL Ubuntu shell:

```bash
. ~/vl-deps/env.sh
cd ~/verilator
export VERILATOR_ROOT=$PWD
git status                              # on sva-or-reject (778ead6, pushed)
make -C src opt                         # rebuild after a source change (about 20-35 s incremental)
test_regress/t/t_assert_goto_rep.py     # run one regression test
```

The new work (`--uvm-debug`, and `--x-prop` on top of it) is in a second
worktree with its own build:

```bash
. ~/vl-deps/env.sh
cd ~/vl-ovs && export VERILATOR_ROOT=$PWD
git status                              # on four-state (pushed), on top of ovs-uvm-debug
nice -n 19 ionice -c3 make -C src opt -j2   # WSL has 4 GB: keep -j2
cd test_regress && t/t_uvm_ovs_debug.py # about 4.5 minutes
t/t_xprop.py && t/t_xprop_pessimistic.py && t/t_xprop_trace.py
./driver.py -j 2 --vlt --x-prop optimistic t/t_case_x.py   # any test with --x-prop
```

`driver.py` passes options it does not know (`--x-prop MODE`) on to
Verilator, so any regression test can run four-state. Tests that check
optimizer statistics, generated code, or `--x-assign`/`--x-initial` values
fail with it by design.

Push from Windows (Git Bash), not from WSL:

```bash
git -C "//wsl.localhost/Ubuntu/home/jagadeesh/verilator" -c safe.directory='*' push
```

Windows git cannot read executable bits or symlinks over `\\wsl.localhost`,
so its `git status` lists about 4,800 files as modified (mode `100755 =>
100644`, plus the symlink `t_sys_file_basic_cover_expr.out`). These are not
real changes: check the tree with WSL's `git status`, and commit only from
WSL.

Debug views (ODS), from the traffic flow directory after `make run-simple-trace`:

```bash
make ods            # ods_debug.html
make ods-gtkwave    # GTKWave with the tracing session (the patched one when installed)
make ods-replay     # DUT checkpoints; then: python3 $ODS replay-run --dir DIR --goto 4355ns
cd "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/ods" && python3 -m unittest discover -s tests
```

The patched GTKWave (done item 26), after editing `gtkwave/overlay/src`:

```bash
cd "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/gtkwave"
./build.sh && ./build.sh patch          # rebuild, install, write the patch
test/gui_harness.sh &                   # GUI test on Xvfb :97 (needs make run-trace's wave.vcd)
test/step.sh -f regression.steps        # expect "== checks: 23 passed, 0 failed"
test/step.sh stop
```

Re-run an experiment:

```bash
bash "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/scripts/wsl_runsv.sh" \
     "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/tests/goto_fail.sv"
```

Restore the fixes on a fresh clone:

```bash
git am "/mnt/c/Users/Jagadeesh/Documents/Default Project/verilator-uvm/patches/"000*.patch
```

To continue in a new Claude session, open this folder and ask it to read
`PROGRESS.md` and carry on from "Open issues".
