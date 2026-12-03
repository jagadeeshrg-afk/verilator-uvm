#!/bin/bash
# Create $HOME/vl-deps/env.sh (tool environment for building Verilator without root) and verify it.
set -u
BASE="$HOME/vl-deps"
ROOT="$BASE/root"

echo "=== what the system itself provides right now"
for t in m4 bison flex autoconf help2man z3; do printf "  %-9s %s\n" "$t" "$(command -v $t || echo '-')"; done
echo "  FlexLexer.h in /usr/include: $([ -e /usr/include/FlexLexer.h ] && echo yes || echo no)"
echo "  package manager busy: $(pgrep -a 'apt|dpkg' | grep -v pgrep | head -2 | tr '\n' ';' ; true)"

# autom4te.cfg carries hard-coded /usr/share/autoconf include paths: make a relocated copy.
sed "s#/usr/share/autoconf#$ROOT/usr/share/autoconf#g" "$ROOT/usr/share/autoconf/autom4te.cfg" > "$BASE/autom4te.cfg"

cat > "$BASE/env.sh" <<'EOF'
# Source this file to get the tools needed to build Verilator.
# Tools the system already has are used as they are; anything missing comes from the
# packages unpacked (without root) under $HOME/vl-deps/root.
VL_DEPS_ROOT="$HOME/vl-deps/root"
_vl_sys() { command -v "$1" >/dev/null 2>&1; }
_vl_need_m4=1;       _vl_sys m4       && _vl_need_m4=0
_vl_need_bison=1;    _vl_sys bison    && _vl_need_bison=0
_vl_need_autoconf=1; _vl_sys autoconf && _vl_need_autoconf=0
case ":$PATH:" in *":$VL_DEPS_ROOT/usr/bin:"*) ;; *) export PATH="$PATH:$VL_DEPS_ROOT/usr/bin" ;; esac
[ "$_vl_need_m4" = 1 ]    && export M4="$VL_DEPS_ROOT/usr/bin/m4"
[ "$_vl_need_bison" = 1 ] && export BISON_PKGDATADIR="$VL_DEPS_ROOT/usr/share/bison"
if [ "$_vl_need_autoconf" = 1 ]; then
  export AUTOM4TE="$VL_DEPS_ROOT/usr/bin/autom4te"
  export autom4te_perllibdir="$VL_DEPS_ROOT/usr/share/autoconf"
  export AC_MACRODIR="$VL_DEPS_ROOT/usr/share/autoconf"
  export AUTOM4TE_CFG="$HOME/vl-deps/autom4te.cfg"
fi
if [ ! -e /usr/include/FlexLexer.h ]; then
  export CPLUS_INCLUDE_PATH="$VL_DEPS_ROOT/usr/include${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
fi
unset _vl_need_m4 _vl_need_bison _vl_need_autoconf
unset -f _vl_sys
EOF

. "$BASE/env.sh"
echo "=== tool versions with the environment loaded"
for t in m4 bison flex autoconf help2man z3 g++ make ccache python3 perl; do
  printf "  %-9s %-34s %s\n" "$t" "$(command -v $t)" "$($t --version 2>&1 | head -1 | cut -c1-60)"
done
echo "=== quick functional checks"
tmp=$(mktemp -d); cd "$tmp" || exit 1
printf 'AC_INIT([x],[1])\nAC_OUTPUT\n' > configure.ac
if autoconf 2>err.txt && [ -s configure ]; then echo "  autoconf: generates a configure script ($(wc -l < configure) lines)"; else echo "  autoconf: FAILED: $(head -3 err.txt)"; fi
printf '%%%%\nstart: ;\n%%%%\n' > g.y
if bison -o g.c g.y 2>err.txt && [ -s g.c ]; then echo "  bison: ok"; else echo "  bison: FAILED: $(head -3 err.txt)"; fi
printf '%%option noyywrap c++\n%%%%\n.|\\n ;\n%%%%\n' > l.l
if flex -o l.cc l.l 2>err.txt && [ -s l.cc ]; then echo "  flex: ok"; else echo "  flex: FAILED: $(head -3 err.txt)"; fi
if echo '#include <FlexLexer.h>' | g++ -x c++ -fsyntax-only - 2>err.txt; then echo "  FlexLexer.h: found by g++"; else echo "  FlexLexer.h: NOT found: $(head -2 err.txt)"; fi
if printf '(declare-const x Int)(assert (> x 41))(check-sat)(get-model)\n' | z3 -in 2>&1 | head -1 | grep -q '^sat'; then echo "  z3: solves"; else echo "  z3: FAILED"; fi
cd /; rm -rf "$tmp"
echo "=== Verilator build targets"
grep -n -E '^(opt|dbg|all|verilator_exe|default)[a-z_]*:' "$HOME/verilator/Makefile.in" "$HOME/verilator/src/Makefile.in" | cut -c1-150
