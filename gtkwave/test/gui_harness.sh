#!/bin/bash
# GUI test of GTKWave with the ODS session on a private virtual display
# (Xvfb :97; nothing shows on your screen).  GTKWave starts the way users
# start it (gtkwave -S session wave.vcd); step.sh drives it, and GTKWave's
# repeat script (-R) runs $OUT/cmd.tcl when it appears.  Runs until
# step.sh stop, GTKWave exits, or 45 minutes pass.
#
#   test/gui_harness.sh &                         the patched GTKWave
#   GTKW=/usr/bin/gtkwave test/gui_harness.sh &   the stock one
#   test/step.sh -f regression.steps
#   test/step.sh stop
#
# Needs the packages of packages-test.txt (build.sh fetch / setup) and the
# traffic controller's UVM waveform and netlist:
#   GTKW_SIM   folder with wave.vcd (make run-trace), default
#              ../nemotron/projects/traffic_controller/sim/verilator
#   GTKW_TREE  its netlist, default ~/.cache/traffic_vl/stems_top_tb/Vsim_top.tree.json
#   GTKW_OUT   work folder, default ~/.cache/traffic_vl/gtkw_test
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
S="$HOME/vl-deps/root"
L="$S/usr/lib/x86_64-linux-gnu"
T="$HOME/vl-deps/gtkw-tools"
OUT="${GTKW_OUT:-$HOME/.cache/traffic_vl/gtkw_test}"
SIM="${GTKW_SIM:-$HERE/../../../nemotron/projects/traffic_controller/sim/verilator}"
J="${GTKW_TREE:-$HOME/.cache/traffic_vl/stems_top_tb/Vsim_top.tree.json}"
ODS="$HERE/../../ods/ods.py"
GTKW="${GTKW:-$HOME/vl-deps/gtkwave/bin/gtkwave}"
D=:97
mkdir -p "$OUT" "$T/lib"
rm -f "$OUT/stop" "$OUT/ready" "$OUT"/*.pid

for f in "$S/usr/bin/Xvfb" "$S/usr/bin/xdotool" "$S/usr/bin/xkbcomp"; do
  [ -x "$f" ] || { echo "missing $f: run build.sh fetch and build.sh setup"; exit 1; }
done
[ -f "$SIM/wave.vcd" ] || { echo "no $SIM/wave.vcd: set GTKW_SIM"; exit 1; }
[ -f "$J" ] || { echo "no netlist $J: set GTKW_TREE"; exit 1; }
gcc -shared -fPIC -O2 -Wall -o "$T/lib/xkbshim.so" "$HERE/xkbshim.c" || { echo "shim build failed"; exit 1; }

pkill -f "Xvfb $D " 2>/dev/null; sleep 0.3
LD_LIBRARY_PATH="$L" LD_PRELOAD="$T/lib/xkbshim.so" XKBCOMP_BIN="$S/usr/bin/xkbcomp" \
  "$S/usr/bin/Xvfb" $D -screen 0 1600x1000x24 -nolisten tcp -noreset >"$OUT/xvfb.log" 2>&1 &
XPID=$!
echo $XPID > "$OUT/xvfb.pid"
ok=0
for i in $(seq 100); do
  if DISPLAY=$D LD_LIBRARY_PATH="$L" "$S/usr/bin/xdotool" getdisplaygeometry >/dev/null 2>&1; then ok=1; break; fi
  kill -0 $XPID 2>/dev/null || break
  sleep 0.1
done
[ $ok = 1 ] || { echo "Xvfb did not start:"; cat "$OUT/xvfb.log"; exit 1; }
echo "Xvfb on $D: $(DISPLAY=$D LD_LIBRARY_PATH="$L" "$S/usr/bin/xdotool" getdisplaygeometry)"

cd "$SIM" || exit 1
python3 "$ODS" gtkwave --tree "$J" --vcd wave.vcd --out "$OUT/ods_session.tcl" \
  --signals sim_top.tb.dut.clk_i sim_top.tb.dut.rst_ni sim_top.tb.dut.state_q \
            sim_top.tb.dut.timer_q sim_top.tb.dut.force_switch_i || exit 1

rm -f "$OUT/cmd.tcl" "$OUT/cmd.tcl.tmp"
cat > "$OUT/rep.tcl" <<EOF
# test control (gtkwave -R): run cmd.tcl once when it appears
set _f {$OUT/cmd.tcl}
if {[file exists \$_f]} {
    set _h [open \$_f]; set _c [read \$_h]; close \$_h
    file delete \$_f
    if {[catch {uplevel #0 \$_c} _r]} { puts "CMD-ERROR: \$_r" } elseif {\$_r ne ""} { puts "CMD: \$_r" }
    puts "CMD-DONE"
}
flush stdout
EOF
GS=""
[ -d "$HOME/vl-deps/gtkwave/share/glib-2.0/schemas" ] && GS="$HOME/vl-deps/gtkwave/share/glib-2.0/schemas"
env -u WAYLAND_DISPLAY DISPLAY=$D GDK_BACKEND=x11 NO_AT_BRIDGE=1 GTK_USE_PORTAL=0 \
    ${GS:+GSETTINGS_SCHEMA_DIR="$GS"} \
    "$GTKW" -S "$OUT/ods_session.tcl" -R "$OUT/rep.tcl" -P 200 wave.vcd \
    </dev/null >"$OUT/gtkwave.out" 2>"$OUT/gtkwave.err" &
GPID=$!
echo $GPID > "$OUT/gtkwave.pid"
for i in $(seq 100); do
  w=$(DISPLAY=$D LD_LIBRARY_PATH="$L" "$S/usr/bin/xdotool" search --name 'GTKWave' 2>/dev/null | head -1)
  [ -n "$w" ] && break
  kill -0 $GPID 2>/dev/null || break
  sleep 0.2
done
echo "GTKWave ($GTKW) pid $GPID window ${w:-none}"
# there is no window manager: size the window for the steps' coordinates
[ -n "${w:-}" ] && DISPLAY=$D LD_LIBRARY_PATH="$L" "$S/usr/bin/xdotool" windowsize "$w" 1560 960
touch "$OUT/ready"

for i in $(seq 2700); do
  [ -e "$OUT/stop" ] && { echo "stop requested"; break; }
  kill -0 $GPID 2>/dev/null || { echo "GTKWave exited"; break; }
  sleep 1
done
kill $GPID 2>/dev/null; sleep 0.5; kill -9 $GPID 2>/dev/null
kill $XPID 2>/dev/null
rm -f "$OUT/ready"
