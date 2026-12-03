#!/bin/bash
# The patched GTKWave 3.3.126 (GTK3) for the ODS tracing session, built
# without root into ~/vl-deps/gtkwave.  /usr/bin/gtkwave is not touched.
#
#   ./build.sh fetch      download the GTKWave source (Ubuntu's 3.3.126-1)
#                         and the packages in packages-build.txt and
#                         packages-test.txt (apt-get download, no root)
#                         into ~/vl-deps; only this step downloads
#   ./build.sh setup      unpack them: the packages into ~/vl-deps/root, the
#                         source with Debian's patches into ~/vl-deps/src/gtkwave
#   ./build.sh            copy overlay/src into the work tree, configure (the
#                         first time), make, install into ~/vl-deps/gtkwave
#   ./build.sh configure  the same, running configure again
#   ./build.sh patch      write gtkwave-3.3.126-ods.patch (the overlay against
#                         the upstream source) and check that it applies
#
# Headers come from the unpacked -dev packages; the runtime libraries are
# the system's, so the new binary needs no library /usr/bin/gtkwave does not.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VER=3.3.126
S="$HOME/vl-deps/root"
L="$S/usr/lib/x86_64-linux-gnu"
T="$HOME/vl-deps/gtkw-tools"
DEBS="$HOME/vl-deps/debs/gtkwave"
DL="$HOME/vl-deps/downloads/gtkwave"
TOP="$HOME/vl-deps/src/gtkwave"
PRISTINE="$TOP/gtkwave-gtk3-$VER"
W="$TOP/work"
PREFIX="$HOME/vl-deps/gtkwave"
O="$HERE/overlay/src"
SYSLIB=/usr/lib/x86_64-linux-gnu

pkgs() { grep -v -E '^\s*(#|$)' "$1" | tr -d '\r'; }

fetch() {
  mkdir -p "$DEBS/build" "$DEBS/test" "$DL"
  echo "=== packages"
  (cd "$DEBS/build" && apt-get download $(pkgs "$HERE/packages-build.txt")) || { echo "build package download failed"; return 1; }
  (cd "$DEBS/test" && apt-get download $(pkgs "$HERE/packages-test.txt")) || { echo "test package download failed"; return 1; }
  echo "build: $(ls "$DEBS/build" | wc -l) files, test: $(ls "$DEBS/test" | wc -l) files"
  echo "=== source"
  cd "$DL" || return 1
  for f in gtkwave_$VER.orig.tar.gz gtkwave_$VER-1.debian.tar.xz; do
    [ -s "$f" ] || curl -fsSLO "http://archive.ubuntu.com/ubuntu/pool/universe/g/gtkwave/$f" \
      || { echo "download failed: $f"; return 1; }
  done
  gzip -t gtkwave_$VER.orig.tar.gz && xz -t gtkwave_$VER-1.debian.tar.xz && echo "archives intact"
}

setup() {
  [ -s "$DL/gtkwave_$VER.orig.tar.gz" ] || { echo "no source in $DL: run ./build.sh fetch first"; return 1; }
  mkdir -p "$S" "$TOP"
  local n=0 f l b
  for f in "$DEBS"/build/*.deb "$DEBS"/test/*.deb; do
    [ -e "$f" ] || continue
    dpkg -x "$f" "$S" && n=$((n + 1)) || echo "dpkg -x failed: $f"
  done
  echo "unpacked $n packages into $S"
  if [ ! -d "$PRISTINE" ]; then
    tar xzf "$DL/gtkwave_$VER.orig.tar.gz" -C "$TOP" || return 1
    tar xJf "$DL/gtkwave_$VER-1.debian.tar.xz" -C "$PRISTINE" || return 1
    (cd "$PRISTINE" && while read -r p; do
        case "$p" in ''|'#'*) continue ;; esac
        patch -p1 -s < "debian/patches/$p" && echo "applied $p" || echo "FAILED $p"
      done < debian/patches/series)
  fi
  # the unpacked .pc files say /usr: point them at $S (a second run changes nothing)
  for f in "$L"/pkgconfig/*.pc "$S"/usr/lib/pkgconfig/*.pc "$S"/usr/share/pkgconfig/*.pc; do
    [ -f "$f" ] || continue
    sed -i -E "s#^([A-Za-z_]+)=/usr(/|\$)#\1=$S/usr\2#; s#([ =])-I/usr/#\1-I$S/usr/#g; s#([ =])-L/usr/#\1-L$S/usr/#g" "$f"
  done
  # libX.so links of the -dev packages point at runtime libraries that are
  # not unpacked: use the system's
  while read -r l; do
    [ -e "$l" ] && continue
    b=$(basename "$(readlink "$l")")
    if [ -e "$SYSLIB/$b" ]; then ln -sfn "$SYSLIB/$b" "$l"; else echo "dangling: $l"; fi
  done < <(find "$L" -maxdepth 1 -type l)
  echo "setup done"
}

tools() {
  mkdir -p "$T/bin"
  cat > "$T/bin/pkg-config" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH="$L\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
export PKG_CONFIG_PATH="$L/pkgconfig:$S/usr/share/pkgconfig\${PKG_CONFIG_PATH:+:\$PKG_CONFIG_PATH}"
exec "$S/usr/bin/pkgconf" "\$@"
EOF
  chmod +x "$T/bin/pkg-config"
  ln -sfn "$S/usr/bin/gperf" "$T/bin/gperf"
  # tcl8.6-dev / tk8.6-dev ship static libraries only: link the shared ones
  local lib f
  for lib in libtcl8.6.so libtk8.6.so; do
    [ -e "$L/$lib" ] || ln -sfn "$SYSLIB/$lib" "$L/$lib"
  done
  # gio-2.0.pc names this tool; the system has it
  mkdir -p "$L/glib-2.0"
  [ -e "$L/glib-2.0/glib-compile-schemas" ] || \
    ln -sfn "$SYSLIB/glib-2.0/glib-compile-schemas" "$L/glib-2.0/glib-compile-schemas"
  for f in "$L/tcl8.6/tclConfig.sh" "$L/tk8.6/tkConfig.sh"; do
    sed -i -E "s#-I/usr/include#-I$S/usr/include#g; s#-L$SYSLIB#-L$L#g" "$f"
  done
  export PATH="$T/bin:$PATH" PKG_CONFIG="$T/bin/pkg-config"
}

build() {
  [ -d "$PRISTINE" ] || { echo "no source in $PRISTINE: run ./build.sh fetch, then ./build.sh setup"; return 1; }
  if grep -l $'\r' "$O"/* 2>/dev/null; then echo "CRLF line endings in the files above"; return 1; fi
  tools
  [ -d "$W" ] || cp -a "$PRISTINE" "$W"
  # the overlay; Makefile.in comes from Makefile.am, so it must be the newer
  local f b judy rc
  cmp -s "$O/Makefile.am" "$W/src/Makefile.am" || cp "$O/Makefile.am" "$W/src/Makefile.am"
  for f in "$O"/*; do
    b=$(basename "$f")
    [ "$b" = Makefile.am ] && continue
    cmp -s "$f" "$W/src/$b" || { cp "$f" "$W/src/$b"; echo "updated $b"; }
  done
  touch "$W/src/Makefile.in"
  cd "$W" || return 1
  judy=--enable-judy
  [ -f /usr/include/Judy.h ] || [ -f "$S/usr/include/Judy.h" ] || judy=
  if [ "${1:-}" = configure ] || [ ! -f Makefile ]; then
    echo "=== configure"
    ./configure --prefix="$PREFIX" --enable-gtk3 $judy --with-gsettings --enable-struct-pack \
        --disable-mime-update --with-tcl="$L/tcl8.6" --with-tk="$L/tk8.6" \
        CPPFLAGS="-I$S/usr/include" LDFLAGS="-L$L" > configure.log 2>&1
    rc=$?
    [ $rc -eq 0 ] || { tail -25 configure.log; echo "configure failed ($rc)"; return 1; }
    make clean > /dev/null 2>&1
  else
    ./config.status src/Makefile depfiles > /dev/null || { echo "config.status failed"; return 1; }
  fi
  echo "=== make"
  make -j"$(nproc)" > make.log 2>&1; rc=$?
  grep -E "(srcview|signalwindow|menu|currenttime|tcl_commands|tcl_helper|treesearch)\.c:[0-9]+:[0-9]+: (warning|error)" make.log | head -40
  [ $rc -eq 0 ] || { grep -E "error" make.log | head -20; echo "make failed ($rc), see $W/make.log"; return 1; }
  echo "=== install into $PREFIX"
  make install > install.log 2>&1 || { tail -20 install.log; echo "install failed"; return 1; }
  "$PREFIX/bin/gtkwave" --version 2>&1 | head -1
  ldd "$PREFIX/bin/gtkwave" | grep -E "not found|vl-deps" || echo "all libraries resolve to system ones"
}

mkpatch() {
  [ -d "$PRISTINE" ] || { echo "no source in $PRISTINE: run ./build.sh setup"; return 1; }
  local out="$HERE/gtkwave-$VER-ods.patch" f b tmp
  {
    echo "GTKWave $VER (Ubuntu's gtkwave-gtk3-$VER with the Debian patches) for the ODS"
    echo "tracing session: z / f / t keys, Driver / Load / Trace Driver on the signal"
    echo "popup, the source window with values at the marker, and fixes (see README.md)."
    echo "Apply in the source tree: patch -p1 < gtkwave-$VER-ods.patch"
    echo
    for f in "$O"/*; do
      b=$(basename "$f")
      if [ -e "$PRISTINE/src/$b" ]; then
        diff -u --label "a/src/$b" --label "b/src/$b" "$PRISTINE/src/$b" "$f"
      else
        diff -u --label /dev/null --label "b/src/$b" /dev/null "$f"
      fi
    done
  } > "$out"
  echo "wrote $out ($(grep -c '^+++ ' "$out") files)"
  tmp=$(mktemp -d)
  cp -a "$PRISTINE/src" "$tmp/src"
  if ! (cd "$tmp" && patch -p1 -s < "$out"); then
    echo "the patch does not apply to the upstream source"
  elif diff -rq "$tmp/src" "$O" | grep -v "^Only in $tmp/src"; then
    echo "the patched tree differs from the overlay (above)"
  else
    echo "the patch applies to the upstream source and gives the overlay"
  fi
  rm -rf "$tmp"
}

case "${1:-build}" in
  fetch) fetch ;;
  setup) setup ;;
  build) build ;;
  configure) build configure ;;
  patch) mkpatch ;;
  *) sed -n '2,17p' "$0"; exit 2 ;;
esac
