#!/usr/bin/env python3
"""The GTKWave session's Tcl (odslib.gtkwave: TCL_HELPERS + SESSION_PROCS) in
a tclsh, against a stub of GTKWave's Tcl commands: the signal-tree
double-click, the Driver / Load items of the signal popup, and the
callback-variable workaround for the stock GTKWave.

The tclsh: $ODS_TCLSH; else one built from tclsh_elem.c against the system's
libtcl8.6 (needs gcc, tcl.h from tcl8.6-dev or the GTKWave build's
~/vl-deps/root, and libtcl8.6.so); else tclsh8.6 / tclsh on the PATH.  The
built one has setvar_elem, which sets a variable the way the stock GTKWave
sets its callback variables, Tcl 8.6.17's bug included; with the others
setvar_elem is a plain set.  Skipped when there is no tclsh.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from odslib.gtkwave import SESSION_PROCS, TCL_HELPERS  # noqa: E402

TCL_INCLUDES = ["/usr/include/tcl8.6", "/usr/include/tcl",
                os.path.expanduser("~/vl-deps/root/usr/include/tcl8.6")]
TCL_LIBS = ["/usr/lib/x86_64-linux-gnu/libtcl8.6.so", "/usr/lib64/libtcl8.6.so",
            "/usr/lib/libtcl8.6.so"]

# GTKWave's Tcl commands that the session uses; rows: what the signal pane
# shows, top down ("# text" for a comment row)
STUB = r"""
namespace eval gtkwave {
    variable facs {top.a top.b top.c[3:0] top.d top.e top.f}
    variable shown {}
    variable rows {}
    variable status {}
    variable sources {}
    variable hl {}
}
proc gtkwave::getNumFacs {} { variable facs; llength $facs }
proc gtkwave::getFacName {i} { variable facs; lindex $facs $i }
proc gtkwave::getDisplayedSignals {} { variable shown; return $shown }
proc gtkwave::addSignalsFromList {list} {
    variable shown
    variable rows
    foreach s $list { lappend shown $s; lappend rows $s }
    return [llength $list]
}
proc gtkwave::addCommentTracesFromList {list} {
    variable rows
    foreach s $list { lappend rows "# $s" }
}
proc gtkwave::highlightSignalsFromList {list} { variable hl; set hl $list }
proc gtkwave::unhighlightSignalsFromList {list} {}
proc gtkwave::getMarker {} { return 100 }
proc gtkwave::getTimeDimension {} { return p }
if {![llength [info commands setvar_elem]]} {
    proc setvar_elem {name value} { set ::$name [list $value] }
    puts "SETVAR plain"
} else {
    puts "SETVAR elem"
}
"""

# the patched GTKWave's extra commands
PATCHED = r"""
proc gtkwave::showSource {file line scope note lines} {
    variable sources
    lappend sources [list $file $line $note]
}
proc gtkwave::showStatus {msg} { variable status; lappend status $msg }
"""

DESIGN = r"""
array set ods::fanin {
  top.a {top.b top.c}
  top.d {top.e}
}
array set ods::fanout {
  top.b {top.a}
  top.c {top.a}
  top.e {top.d}
}
array set ods::dloc {
  top.a {/src/x.sv 10 top {11 12}}
}
array set ods::lloc {
  top.b {/src/x.sv 10 top {}}
}

# a double-click in the signal tree
proc dclick_stock {sig} {
    # stock GTKWave: sets the variable (TCL_LIST_ELEMENT), then adds the signal
    setvar_elem gtkwave::cbTreeSigDoubleClick $sig
    gtkwave::addSignalsFromList [list $sig]
}
proc dclick_patched {sig} {
    # patched GTKWave: adds the signal, then sets the variable (quoted)
    gtkwave::addSignalsFromList [list $sig]
    set ::gtkwave::cbTreeSigDoubleClick [list $sig]
}
# Driver / Load on the patched GTKWave's signal popup: [list MARKER NAME ...]
proc popup {var args} {
    set ::gtkwave::$var [list [list 100 {*}$args]]
}
# t / a marker move with the source window open (cbTraceDriverView)
proc popup_at {var t args} {
    set ::gtkwave::$var [list [list $t {*}$args]]
}
"""

# ods.py's answer to a trace, without ods.py: the driving line depends on T
QUERY = r"""
proc ods::query {sig t {loads 0}} {
    return [dict create target $sig file /src/x.sv line [expr {20 + $t / 100}] \
        scope top note "$sig at $t" lines {} signals {top.b}]
}
"""

REPORT = r"""
foreach r $::gtkwave::rows { puts "ROW $r" }
foreach s $::gtkwave::status { puts "STATUS $s" }
foreach s $::gtkwave::sources { puts "SOURCE $s" }
puts "HL $::gtkwave::hl"
puts "TRACES [llength [::trace info variable ::gtkwave::cbTreeSigDoubleClick]]"
"""


def _works(tclsh, tmp):
    script = os.path.join(tmp, "probe.tcl")
    with open(script, "w") as f:
        f.write("puts ok\n")
    try:
        r = subprocess.run([tclsh, script], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.stdout.strip() == "ok"


def _build(tmp):
    """tclsh_elem built from tclsh_elem.c, or None."""
    cc = shutil.which("gcc") or shutil.which("cc")
    inc = next((d for d in TCL_INCLUDES if os.path.isfile(os.path.join(d, "tcl.h"))), None)
    lib = next((f for f in TCL_LIBS if os.path.exists(f)), None)
    if not (cc and inc and lib):
        return None
    out = os.path.join(tmp, "tclsh_elem")
    r = subprocess.run([cc, "-O1", "-I", inc, "-o", out,
                        os.path.join(HERE, "tclsh_elem.c"), lib],
                       capture_output=True, text=True)
    return out if r.returncode == 0 else None


def find_tclsh(tmp):
    if os.environ.get("ODS_TCLSH"):
        return os.environ["ODS_TCLSH"]
    built = _build(tmp)
    if built and _works(built, tmp):
        return built
    for name in ("tclsh8.6", "tclsh"):
        p = shutil.which(name)
        if p and _works(p, tmp):
            return p
    return None


class GtkwaveSessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tclsh = find_tclsh(cls.tmp.name)
        if cls.tclsh is None:
            cls.tmp.cleanup()
            raise unittest.SkipTest("no tclsh (set ODS_TCLSH, or install gcc and tcl8.6-dev)")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_session(self, actions, patched):
        """Run the session with ACTIONS (Tcl); returns {kind: [lines]}."""
        script = os.path.join(self.tmp.name, "session.tcl")
        with open(script, "w") as f:
            f.write("\n".join([STUB, PATCHED if patched else "", TCL_HELPERS,
                               SESSION_PROCS, DESIGN, actions, REPORT]))
        r = subprocess.run([self.tclsh, script], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = {"ROW": [], "STATUS": [], "SOURCE": [], "HL": [], "TRACES": [],
               "SETVAR": [], "ods:": []}
        for line in r.stdout.splitlines():
            kind, _, rest = line.partition(" ")
            self.assertIn(kind, out, f"unexpected output: {line}\n{r.stdout}")
            out[kind].append(rest)
        self.assertFalse([m for m in out["ods:"] if m.startswith("error")], r.stdout)
        return out

    def test_stock_double_clicks(self):
        """Stock GTKWave: every double-click adds the inputs of the signal's
        drivers (they land before the signal, which GTKWave adds after)."""
        out = self.run_session("dclick_stock top.a\ndclick_stock top.d", patched=False)
        self.assertEqual(out["ROW"], ["# -- inputs of a's drivers", "top.b", "top.c[3:0]",
                                      "top.a",
                                      "# -- inputs of d's drivers", "top.e", "top.d"])
        self.assertEqual(out["ods:"], ["a is driven by: b, c", "d is driven by: e"])
        self.assertEqual(out["STATUS"], [])
        # the write trace survives the unset that makes room for the next set
        self.assertEqual(out["TRACES"], ["1"])

    def test_patched_double_clicks(self):
        """Patched GTKWave: the signal, then its drivers' inputs; the
        message in the status label; no duplicates."""
        out = self.run_session("dclick_patched top.a\ndclick_patched top.d\n"
                               "dclick_patched top.f", patched=True)
        self.assertEqual(out["ROW"], ["top.a", "# -- inputs of a's drivers", "top.b", "top.c[3:0]",
                                      "top.d", "# -- inputs of d's drivers", "top.e",
                                      "top.f"])
        self.assertEqual(out["STATUS"], ["ods: a is driven by: b, c", "ods: d is driven by: e",
                                         "ods: no drivers known for top.f"])

    def test_patched_popup(self):
        """Driver / Load on the signal popup: fan-in / fan-out under a
        comment, highlighted, the write / read site in the source window."""
        out = self.run_session("popup cbShowDrivers top.a\npopup cbShowLoads top.b\n"
                               "popup cbShowDrivers top.d", patched=True)
        self.assertEqual(out["ROW"], ["# -- drivers of a", "top.b", "top.c[3:0]",
                                      "# -- driven from b", "top.a",
                                      "# -- drivers of d", "top.e"])
        self.assertEqual(out["STATUS"], ["ods: a is driven by: b, c", "ods: b drives: a",
                                         "ods: d is driven by: e"])
        self.assertEqual(out["SOURCE"], ["/src/x.sv 10 {a is driven by: b, c}",
                                         "/src/x.sv 10 {b drives: a}"])
        self.assertEqual(out["HL"], ["top.e"])

    def test_patched_trace_follow(self):
        """t adds the signal and its driver's inputs and shows the driving
        line; a marker move (cbTraceDriverView) shows the line at the new
        time in the source window only."""
        out = self.run_session(QUERY + "popup_at cbTraceDriver 100 top.a\n"
                               "popup_at cbTraceDriverView 300 top.a", patched=True)
        self.assertEqual(out["ROW"], ["top.a", "# -- driver of a", "top.b"])
        self.assertEqual(out["SOURCE"], ["/src/x.sv 21 {top.a at 100}",
                                         "/src/x.sv 23 {top.a at 300}"])
        self.assertEqual(out["STATUS"], ["ods: x.sv:21  top.a at 100",
                                         "ods: x.sv:23  top.a at 300"])
        self.assertEqual(out["HL"], ["top.b"])


if __name__ == "__main__":
    unittest.main()
