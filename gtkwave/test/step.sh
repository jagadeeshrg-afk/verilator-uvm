#!/bin/bash
# Steps against a running gui_harness.sh.  Each argument is one step, or
# -f FILE takes them from FILE (one per line, # comments; FILE is looked up
# here too).  Steps:
#   tcl 'TCL' [S]       run Tcl in GTKWave, wait S s (0.5), print its output
#   check 'TCL' 'RE'    run Tcl: PASS if its result matches the regex RE
#   expect 'RE'         PASS if GTKWave's output since the last tcl / check /
#                       new / expect step matches RE
#   new                 GTKWave's output since the last such step
#   haswin 'RE' / nowin 'RE'   PASS if a visible window's name matches / none does
#   xd ARGS...          xdotool on the virtual display
#   focus               keyboard focus to the main window
#   mainwin / srcwin    window id of the main / source window
#   shot NAME           screenshot -> $GTKW_SHOTS/NAME.png ($OUT/shots)
#   wins                visible windows with their geometry
#   log [N]             tail of GTKWave's stdout and stderr
#   pause S             sleep
#   stop                end the harness
# Exit status: 1 when a check failed.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
S="$HOME/vl-deps/root"
L="$S/usr/lib/x86_64-linux-gnu"
OUT="${GTKW_OUT:-$HOME/.cache/traffic_vl/gtkw_test}"
SHOTS="${GTKW_SHOTS:-$OUT/shots}"
D=:97
PASSES=0
FAILS=0

xd() { DISPLAY=$D LD_LIBRARY_PATH="$L" "$S/usr/bin/xdotool" "$@"; }
shot() { mkdir -p "$SHOTS"; DISPLAY=$D import -window root "$SHOTS/$1.png" && echo "shot: $SHOTS/$1.png"; }
tcl() {
  local n i; n=$(wc -l < "$OUT/gtkwave.out")
  printf '%s\n' "$1" > "$OUT/cmd.tcl.tmp" && mv "$OUT/cmd.tcl.tmp" "$OUT/cmd.tcl"
  for i in $(seq 150); do [ -e "$OUT/cmd.tcl" ] || break; sleep 0.1; done
  [ -e "$OUT/cmd.tcl" ] && echo "(the -R script did not take the command)"
  sleep "${2:-0.5}"
  tail -n +$((n + 1)) "$OUT/gtkwave.out"
  wc -l < "$OUT/gtkwave.out" > "$OUT/mark"
}
new() {
  local n; n=$(cat "$OUT/mark" 2>/dev/null || echo 0)
  sleep 0.4
  tail -n +$((n + 1)) "$OUT/gtkwave.out"
  wc -l < "$OUT/gtkwave.out" > "$OUT/mark"
}
pass() { echo "PASS: $1"; PASSES=$((PASSES + 1)); }
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
check() {
  local r; r=$(tcl "$1" 0.3 | grep -E '^CMD(-ERROR)?:' | head -1)
  if printf '%s\n' "$r" | grep -Eq -- "^CMD: .*$2"; then pass "$r"; else fail "${r:-no result} (want $2)"; fi
}
expect() {
  local out; out=$(new)
  [ -n "$out" ] && printf '%s\n' "$out"
  if printf '%s\n' "$out" | grep -Eq -- "$1"; then pass "output has: $1"; else fail "no output matching: $1"; fi
}
mainwin() { xd search --onlyvisible --name '^GTKWave - ' 2>/dev/null | head -1; }
srcwin() { xd search --onlyvisible --name '^GTKWave source' 2>/dev/null | head -1; }
haswin() { if [ -n "$(xd search --onlyvisible --name "$1" 2>/dev/null)" ]; then pass "window $1"; else fail "no window $1"; fi; }
nowin() { if [ -z "$(xd search --onlyvisible --name "$1" 2>/dev/null)" ]; then pass "no window $1"; else fail "window $1 still open"; fi; }
focus() { local w; w=$(mainwin); [ -n "$w" ] && xd windowfocus --sync "$w" && echo "focus: $w"; }
wins() {
  local w
  for w in $(xd search --onlyvisible --name '.' 2>/dev/null); do
    echo "$w '$(xd getwindowname "$w")' $(xd getwindowgeometry "$w" | sed -n 's/^ *//; 2,3p' | tr '\n' ' ')"
  done
}
log() { tail -n "${1:-30}" "$OUT/gtkwave.out"; echo "--- stderr"; tail -n "${1:-30}" "$OUT/gtkwave.err"; }
pause() { sleep "$1"; }
stop() { touch "$OUT/stop"; echo "stop requested"; }

steps=("$@")
if [ "${1:-}" = -f ]; then
  f="$2"; [ -f "$f" ] || f="$HERE/$2"
  mapfile -t steps < <(grep -v -E '^\s*(#|$)' "$f" | tr -d '\r')
fi
if [ "${steps[*]:-}" != stop ]; then
  for _i in $(seq 120); do [ -e "$OUT/ready" ] && break; sleep 0.5; done
  [ -e "$OUT/ready" ] || { echo "harness not ready (start test/gui_harness.sh)"; exit 1; }
fi
for step in "${steps[@]}"; do
  echo "== $step"
  eval "$step"
done
if [ $((PASSES + FAILS)) -gt 0 ]; then
  echo "== checks: $PASSES passed, $FAILS failed"
fi
[ $FAILS -eq 0 ]
