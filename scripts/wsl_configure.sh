#!/bin/bash
# Fix the autoconf relocation, then generate and run Verilator's configure script.
set -u
BASE="$HOME/vl-deps"
# autoconf also needs the location of its trailer file when it is not installed under /usr.
if ! grep -q 'trailer_m4' "$BASE/env.sh"; then
  sed -i 's#^  export AUTOM4TE_CFG="$HOME/vl-deps/autom4te.cfg"#&\n  export trailer_m4="$VL_DEPS_ROOT/usr/share/autoconf/autoconf/trailer.m4"#' "$BASE/env.sh"
fi
. "$BASE/env.sh"
echo "trailer_m4=${trailer_m4:-<unset>}"

mkdir -p "$HOME/vl-work"
cd "$HOME/verilator" || exit 1
export VERILATOR_ROOT="$PWD"

echo "=== autoconf"
if autoconf 2> "$HOME/vl-work/autoconf.err" && [ -s configure ]; then
  echo "  configure generated ($(wc -l < configure) lines)"
else
  echo "  autoconf FAILED:"; head -8 "$HOME/vl-work/autoconf.err"; exit 1
fi

echo "=== configure"
./configure > "$HOME/vl-work/configure.log" 2>&1
rc=$?
echo "  exit code: $rc"
grep -i -E 'checking for (flex|bison|ccache|help2man|python3|perl|g\+\+)|coroutine|checking whether .* (accepts|supports) -std|Verilator .* configured|result|warning|error' "$HOME/vl-work/configure.log" | cut -c1-150 | tail -30
echo "=== contributor guidance present in the repository"
ls AGENTS.md CLAUDE.md .claude docs/CONTRIBUTING.rst docs/internals.rst 2>/dev/null
echo "=== memory"
free -m | sed -n '2p'
