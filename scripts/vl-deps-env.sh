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
  export trailer_m4="$VL_DEPS_ROOT/usr/share/autoconf/autoconf/trailer.m4"
fi
if [ ! -e /usr/include/FlexLexer.h ]; then
  export CPLUS_INCLUDE_PATH="$VL_DEPS_ROOT/usr/include${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
fi
unset _vl_need_m4 _vl_need_bison _vl_need_autoconf
unset -f _vl_sys
# LZ4 for Verilator's FST waveform writer (liblz4-dev unpacked under vl-deps), used only when
# the system does not provide lz4.h.
if [ ! -e /usr/include/lz4.h ]; then
  export CPLUS_INCLUDE_PATH="$VL_DEPS_ROOT/usr/include${CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}"
  export LIBRARY_PATH="$VL_DEPS_ROOT/usr/lib/x86_64-linux-gnu${LIBRARY_PATH:+:$LIBRARY_PATH}"
  export LD_LIBRARY_PATH="$VL_DEPS_ROOT/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
