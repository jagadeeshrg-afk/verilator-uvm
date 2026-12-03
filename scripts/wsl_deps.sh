#!/bin/bash
# Put Verilator's build prerequisites under $HOME/vl-deps without root:
# download the official Ubuntu packages with "apt-get download" and unpack them with "dpkg -x".
set -u
BASE="$HOME/vl-deps"
DEBS="$BASE/debs"
ROOT="$BASE/root"
mkdir -p "$DEBS" "$ROOT"
cd "$DEBS" || exit 1

echo "=== memory now"
free -m | sed -n '1,3p'

echo "=== system-wide status of the needed packages"
for p in m4 autoconf bison flex libfl2 libfl-dev help2man z3 liblocale-gettext-perl; do
  if dpkg -s "$p" >/dev/null 2>&1; then echo "  $p: already installed system-wide"; else echo "  $p: not installed"; fi
done

Z3LIB=$(apt-cache depends z3 2>/dev/null | awk '/Depends: libz3/ {print $2; exit}')
PKGS="m4 autoconf bison flex libfl2 libfl-dev help2man z3 ${Z3LIB:-}"
if ! perl -MLocale::gettext -e1 2>/dev/null; then PKGS="$PKGS liblocale-gettext-perl"; fi

echo "=== downloading: $PKGS"
for p in $PKGS; do
  if ls "${p}"_*.deb >/dev/null 2>&1; then echo "  already downloaded: $p"; continue; fi
  out=$(apt-get download "$p" 2>&1)
  if ls "${p}"_*.deb >/dev/null 2>&1; then echo "  ok: $p"; else echo "  FAILED: $p :: $(echo "$out" | grep -v '^W:' | tail -1)"; fi
done
echo "=== downloaded files"
ls -l *.deb 2>/dev/null | awk '{printf "  %8.1f KB  %s\n", $5/1024, $9}'

echo "=== unpacking into $ROOT"
for f in *.deb; do
  [ -e "$f" ] || continue
  dpkg -x "$f" "$ROOT" || echo "  unpack failed: $f"
done
echo "  programs: $(ls "$ROOT/usr/bin" 2>/dev/null | tr '\n' ' ')"
echo "  unpacked size: $(du -sh "$ROOT" 2>/dev/null | cut -f1)"

echo "=== environment variables the autoconf scripts honour"
grep -h -o "ENV{['\"]*[A-Za-z0-9_]*['\"]*}" "$ROOT/usr/bin/autoconf" "$ROOT/usr/bin/autom4te" 2>/dev/null | sort -u | tr '\n' ' '
echo
grep -n "autom4te.cfg\|/usr/share/autoconf\|/usr/bin/m4" "$ROOT/usr/bin/autom4te" 2>/dev/null | cut -c1-160 | head -12
echo "=== where FlexLexer.h and the z3 library landed"
find "$ROOT" -name 'FlexLexer.h' -o -name 'libz3.so*' -o -name 'gettext.so' 2>/dev/null | sed 's/^/  /'
