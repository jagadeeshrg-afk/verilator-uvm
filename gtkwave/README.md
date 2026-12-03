# Patched GTKWave for driver tracing

GTKWave 3.3.126 (GTK3, Ubuntu's source with the Debian patches) with debug
navigation for the ODS session (`ods/ods.py gtkwave`). It is built without
root into `~/vl-deps/gtkwave`; the system's `/usr/bin/gtkwave` is not touched.

## What it adds

| Where | Action | What happens |
|---|---|---|
| Waves | `z` / `Shift+Z` | Zoom in / out one step, centred on the primary marker |
| Waves | `f` | Full view: the whole dump in the window |
| Waves | `t` (with a signal name selected) | Traces that signal's driver at the marker. Adds the signal and a `-- driver of X` comment with the driver's inputs, and highlights the inputs. Opens the source window at the line that drives the signal at that time |
| Signal popup (right-click a name) | **Driver** | Adds the signals that drive it (fan-in) under `-- drivers of X`, highlighted. Shows where it is written in the source window |
| Signal popup | **Load** | Adds the signals it drives (fan-out) under `-- driven from X`, highlighted. Shows where it is read |
| Signal popup | **Trace Driver at Marker** | The same as `t` |
| Signal tree (SST) | Double-click a signal | Adds the signal, then a `-- inputs of X's drivers` comment with those inputs |
| Source window | Shows the source | Every signal on the screen shows its value at the primary marker, in the waves' radix with enum names. Decision lines on the path are marked and the driving line is highlighted |
| Source window | Move the marker | The values follow the marker. A traced driver is traced again at the new time: the line, decisions and note change, and no rows are added |
| Source window | Double-click a signal | Traces its driver at the marker (as `t`) |
| Source window | `Backspace` / Back, `Esc` | Back to the previous place, close |
| Toolbar | Message label | The latest message (the GTK3 toolbar interface has no status bar) |

GTKWave knows the waveforms, not the design. The keys and menu items set Tcl
callback variables to `[list MARKER NAME ...]`: `gtkwave::cbTraceDriver`,
`gtkwave::cbTraceDriverView` (a marker move), `gtkwave::cbShowDrivers` and
`gtkwave::cbShowLoads`. The ODS session answers by adding signals and calling
the new commands `gtkwave::showSource FILE LINE ?SCOPE? ?NOTE? ?LINES?` and
`gtkwave::showStatus TEXT`. Without a session, `t`, Driver and Load say how
to start one.

With the stock GTKWave the ODS session still gives the tree double-click
(the inputs land before the signal there) and the `ods::` Tcl commands.

## Fixes to GTKWave itself

- **Callback variables lost every second value.** GTKWave sets them with
  `Tcl_SetVar(TCL_LIST_ELEMENT)`. With Tcl 8.6.17 such a set on a variable
  that has a value leaves it undefined. The traces still fire, but the value
  is gone, so every second event had none. `-R`'s `cbTimerPeriod` also
  stopped after one tick. `tcl_helper.c` now quotes the value itself
  (`Tcl_Merge`) and sets it without `TCL_LIST_ELEMENT`; the value is the
  same. On the stock GTKWave the ODS session unsets the variable after each
  read and keeps its traces (`ods::cbval`). `ods/tests/test_gtkwave_session.py`
  reproduces the bug with a tclsh built from `ods/tests/tclsh_elem.c`.
- **The `-R` repeat script stopped for good if it came due while another
  script ran** (the `-S` startup script lets timers run while it updates the
  display). It now waits for the next period.
- **Signal-tree double-click told Tcl before adding the signal**, so rows a
  handler added landed before the signal. The signal is now added first.

## Build

```sh
./build.sh fetch      # once: GTKWave source and Ubuntu packages (apt-get download, no root), ~33 MB
./build.sh setup      # once: unpack into ~/vl-deps/root and ~/vl-deps/src/gtkwave
./build.sh            # copy overlay/src into the work tree, build, install into ~/vl-deps/gtkwave
./build.sh patch      # write gtkwave-3.3.126-ods.patch and check that it applies
```

`fetch` is the only step that downloads anything. Headers come from the
unpacked `-dev` packages (`packages-build.txt`); the runtime libraries are
the system's, so the new binary needs no library that `/usr/bin/gtkwave`
does not use. Edit the files in `overlay/src`, never the work tree, then run
`./build.sh` again.

## Use

In `nemotron/projects/traffic_controller/sim/verilator`, `make ods-gtkwave`
writes `ods_session.tcl` and starts the patched GTKWave if it is installed
(`GTKWAVE=...` picks another). By hand:

```sh
python3 ods/ods.py gtkwave --tree Vsim_top.tree.json --vcd wave.vcd --out session.tcl
~/vl-deps/gtkwave/bin/gtkwave -S session.tcl wave.vcd
```

Click in the waves to set the marker, click a signal name, then press `t`.

## Files

- `overlay/src/`: the changed and new GTKWave sources: `srcview.c`,
  `srcview.h` (new); `signalwindow.c`, `menu.c`, `currenttime.c`,
  `tcl_callbacks.h`, `tcl_commands.c`, `tcl_helper.c`, `treesearch.c`,
  `Makefile.am`, `Makefile.in`.
- `gtkwave-3.3.126-ods.patch`: the same changes as one patch
  (`patch -p1` in the source tree).
- `build.sh`, `packages-build.txt`, `packages-test.txt`.
- `test/`: the GUI test.

## GUI test

The test runs on a private virtual display (Xvfb `:97`), so nothing shows on
your screen. It needs the packages in `packages-test.txt`, the traffic
controller's UVM waveform (`make run-trace`) and its netlist (`GTKW_SIM` and
`GTKW_TREE` override the defaults).

```sh
test/gui_harness.sh &                 # GTKWave with the ODS session
test/step.sh -f regression.steps      # PASS / FAIL per check; exit 1 on a failure
test/step.sh stop
```

`regression.steps` covers:
- a signal-tree double-click (no duplicate rows);
- `f`, `z`, `z` and `Shift+Z` around the marker;
- Driver and Load;
- `t`, followed by a marker move (re-traced, no new rows);
- a double-click in the source window, then another marker move;
- Back and `Esc`.

`GTKW=/usr/bin/gtkwave test/gui_harness.sh &` runs the stock GTKWave
instead. `step.sh` also takes single steps, for example
`test/step.sh "tcl 'gtkwave::getMarker'" "shot now"`; its header lists them.
