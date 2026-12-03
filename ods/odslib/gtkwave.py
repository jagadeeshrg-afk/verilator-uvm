"""GTKWave Tcl scripts.

Two kinds:

  write_script   a one-shot script (gtkwave -S FILE wave.vcd, or File > Read
                 Tcl Script File) that adds groups of signals under comment
                 lines, puts the marker on a time, and shows enum names
  write_session  a startup script that turns GTKWave into a tracing viewer:
                 enum names on every enum signal as it is added; double-click
                 a signal in the signal tree to add it with its drivers'
                 inputs; Tcl commands ods::drivers, ods::loads, ods::trace,
                 ods::why, ods::src (run them from the Tcl console of
                 gtkwave -W, or from a script).  With the patched GTKWave
                 (gtkwave/ in this repository) it also answers the t key and
                 the Driver, Load and Trace Driver items of the signal popup
                 menu, and shows the source lines in GTKWave's source window,
                 with the signals' values at the marker; a traced driver
                 there follows the marker.

GTKWave names a VCD vector with its range (top.dut.state_q[3:0]); the
scripts look facilities up by name without the range at run time, so they
work whatever ranges the waveform has.
"""

import os

from . import analysis
from .vcd import Wave  # noqa: F401  (type reference only)

TCL_HELPERS = r"""
namespace eval ods {
    variable fac
    variable enums
    variable enumdone
    array set enumdone {}
}

# base name (no [msb:lsb]) -> GTKWave facility name
proc ods::facs {} {
    variable fac
    if {[info exists fac(__ready__)]} { return }
    set n [gtkwave::getNumFacs]
    for {set i 0} {$i < $n} {incr i} {
        set f [gtkwave::getFacName $i]
        regsub {\[[0-9]+:[0-9]+\]$} $f "" base
        if {![info exists fac($base)]} { set fac($base) $f }
    }
    set fac(__ready__) 1
}

proc ods::fac {base} {
    variable fac
    ods::facs
    regsub {\[[0-9]+:[0-9]+\]$} $base "" base
    if {[info exists fac($base)]} { return $fac($base) }
    return ""
}

# add a comment line and the signals that the waveform has; returns the count
proc ods::add {title names} {
    set shown [gtkwave::getDisplayedSignals]
    set list {}
    foreach b $names {
        set f [ods::fac $b]
        if {$f ne "" && [lsearch -exact $shown $f] < 0 && [lsearch -exact $list $f] < 0} {
            lappend list $f
        }
    }
    if {$title ne "" && [llength $list]} {
        gtkwave::addCommentTracesFromList [list $title]
    }
    if {[llength $list]} { gtkwave::addSignalsFromList $list }
    ods::enum_filters
    return [llength $list]
}

# show enum names on displayed enum signals that do not have them yet
proc ods::enum_filters {} {
    variable enums
    variable enumdone
    if {![info exists enums]} { return }
    foreach f [gtkwave::getDisplayedSignals] {
        regsub {\[[0-9]+:[0-9]+\]$} $f "" base
        if {[info exists enumdone($f)] || ![dict exists $enums $base]} { continue }
        set enumdone($f) 1
        set which [gtkwave::setCurrentTranslateEnums [dict get $enums $base]]
        gtkwave::highlightSignalsFromList [list $f]
        gtkwave::installFileFilter $which
        gtkwave::unhighlightSignalsFromList [list $f]
    }
}

proc ods::show {t {span 0}} {
    if {$t eq ""} { return }
    gtkwave::setMarker $t
    if {$span > 0} {
        set lo [expr {$t > $span ? $t - $span : 0}]
        gtkwave::setZoomRangeTimes $lo [expr {$t + $span}]
    }
}
"""

SESSION_PROCS = r"""
proc ods::base {name} {
    regsub {\[[0-9]+:[0-9]+\]$} $name "" name
    return $name
}

# signals that drive / are driven by a signal (from the design netlist);
# self 0: do not add SIG itself (GTKWave's tree double-click adds it)
proc ods::drivers {sig {self 1}} {
    variable fanin
    set sig [ods::base $sig]
    if {![info exists fanin($sig)]} { ods::status "no drivers known for $sig"; return 0 }
    if {$self} { ods::add "" [list $sig] }
    set short [ods::tail $sig $sig]
    set n [ods::add "-- inputs of ${short}'s drivers[ods::scopes_note $fanin($sig) $sig]" $fanin($sig)]
    ods::status "$short is driven by: [ods::tails $fanin($sig) $sig]"
    return $n
}

proc ods::loads {sig {self 1}} {
    variable fanout
    set sig [ods::base $sig]
    if {![info exists fanout($sig)]} { ods::status "no loads known for $sig"; return 0 }
    if {$self} { ods::add "" [list $sig] }
    set short [ods::tail $sig $sig]
    set n [ods::add "-- driven from $short[ods::scopes_note $fanout($sig) $sig]" $fanout($sig)]
    ods::status "$short drives: [ods::tails $fanout($sig) $sig]"
    return $n
}

# NAMES relative to REF's scope, comma separated (at most 8, then "...")
proc ods::tails {names ref} {
    set out {}
    foreach n [lrange $names 0 7] { lappend out [ods::tail $n $ref] }
    if {[llength $names] > 8} { lappend out "... ([llength $names] in all)" }
    return [join $out {, }]
}

# " (in SCOPE, ...)": the scopes of NAMES other than REF's.  GTKWave shows
# signals by their base names (hier_max_level 1), so a driver in another
# scope (tb.vif.x for tb.dut.x) would look like the signal itself.
proc ods::scopes_note {names ref} {
    set own [string range $ref 0 [string last . $ref]-1]
    set out {}
    foreach n $names {
        set s [string range $n 0 [string last . $n]-1]
        if {$s ne $own && $s ni $out} { lappend out $s }
    }
    if {![llength $out]} { return "" }
    if {[llength $out] > 2} { set out [list {*}[lrange $out 0 1] ...] }
    return " (in [join $out {, }])"
}

# run ods.py with the design files of this session
proc ods::run {sub args} {
    variable cmd_base
    variable opts
    return [exec {*}$cmd_base $sub {*}$opts {*}$args]
}

# GTKWave counts time in its time dimension (ps, ns ...): 405000 -> 405000ps
# for ods.py; -1 (no marker) stays -1
proc ods::targ {t} {
    if {$t eq "" || $t < 0} { return -1 }
    return "${t}[string trim [gtkwave::getTimeDimension]]s"
}

# cause chain of a signal's value at the primary marker (runs ods.py why)
proc ods::why {sig {depth 4}} {
    set sig [ods::base $sig]
    set t [gtkwave::getMarker]
    if {$t < 0} { set t [gtkwave::getMaxTime] }
    if {[catch {ods::run why $sig --time [ods::targ $t] --depth $depth} out]} {
        puts "ods: $out"
        return
    }
    puts $out
    return $out
}

# signals of a source line: ods::src traffic_controller.sv:170
proc ods::src {loc} {
    if {[catch {ods::run src2wave $loc --names} out]} { puts "ods: $out"; return 0 }
    return [ods::add "-- $loc" [split [string trim $out] "\n"]]
}

# the patched GTKWave (verilator-uvm/gtkwave) has the source window.  Command
# names are fully qualified here and below: a qualified name in info commands
# is looked up from the current namespace only, so gtkwave::X inside ods::
# finds nothing.
proc ods::patched {} {
    return [expr {[llength [info commands ::gtkwave::showSource]] > 0}]
}

# the first line of a message in GTKWave's status area (patched GTKWave)
proc ods::gui_status {msg} {
    if {[ods::patched]} {
        catch {::gtkwave::showStatus "ods: [lindex [split $msg \n] 0]"}
    }
}

# a message on the terminal and in the status area
proc ods::status {msg} {
    puts "ods: $msg"
    catch {flush stdout}
    ods::gui_status $msg
}

# NET relative to the scope of REF: tb.dut.a with tb.dut.b -> a
proc ods::tail {net ref} {
    set scope [string range $ref 0 [string last . $ref]]
    if {$scope ne "" && [string first $scope $net] == 0} {
        return [string range $net [string length $scope] end]
    }
    return $net
}

# highlight the displayed signals among NAMES, and no others
proc ods::highlight {names} {
    set want [dict create]
    foreach n $names { dict set want [ods::base $n] 1 }
    set all [gtkwave::getDisplayedSignals]
    set on {}
    foreach f $all {
        if {[dict exists $want [ods::base $f]]} { lappend on $f }
    }
    if {[llength $all]} { gtkwave::unhighlightSignalsFromList $all }
    if {[llength $on]} { gtkwave::highlightSignalsFromList $on }
    return [llength $on]
}

# GTKWave's source window (patched GTKWave only)
proc ods::show_src {file line scope note lines} {
    if {$file eq "" || ![ods::patched]} { return 0 }
    if {[catch {::gtkwave::showSource $file $line $scope $note $lines} err]} {
        ods::status $err
        return 0
    }
    return 1
}

# the helper process (ods.py serve) loads the design and the waveform once
# and then answers each query at once; without it, each query runs
# ods.py driver, which loads them again
proc ods::helper_start {} {
    variable helper
    variable cmd_base
    variable opts
    set helper [open |[list {*}$cmd_base serve {*}$opts 2>@stderr] r+]
    fconfigure $helper -buffering line -translation lf
    return $helper
}

proc ods::helper_stop {} {
    variable helper
    if {[info exists helper]} { catch {close $helper} }
    unset -nocomplain helper
}

# where SIG's value at GTKWave time T comes from (loads: where SIG is read),
# as a Tcl dict: target time file line scope note lines signals (or error)
proc ods::query {sig t {loads 0}} {
    variable helper
    variable helper_fails
    set time [ods::targ $t]
    if {![info exists helper_fails]} { set helper_fails 0 }
    if {$helper_fails < 2} {
        if {![info exists helper] && [catch {ods::helper_start}]} { incr helper_fails }
        if {[info exists helper]} {
            set req [join [list driver $sig $time [expr {$loads ? "loads" : ""}]] \t]
            if {![catch {puts $helper $req; gets $helper line} n] && $n >= 0} {
                return $line
            }
            incr helper_fails
            ods::helper_stop
        }
    }
    set extra [expr {$loads ? "--loads" : ""}]
    return [ods::run driver $sig --time $time --tcl {*}$extra]
}

# the assignment behind SIG's value at time T (GTKWave time; default: the
# primary marker): its source line, the decisions on its path, and its input
# signals, which are added to the waves and highlighted (view 1: only the
# source window and the message, for the source window following the marker)
proc ods::trace {sig {t ""} {view 0}} {
    set sig [ods::base $sig]
    if {$t eq ""} { set t [gtkwave::getMarker] }
    if {[catch {ods::query $sig $t} r]} {
        ods::status "trace $sig: [lindex [split [string trim $r] \n] end]"
        return
    }
    if {[catch {dict size $r}] || ![dict exists $r target]} {
        if {[catch {dict get $r error} err]} { set err "ods.py gave no answer" }
        ods::status "trace $sig: $err"
        return
    }
    set target [dict get $r target]
    set srcs [dict get $r signals]
    set short [ods::tail $target $target]
    if {!$view} {
        ods::add "" [list $target]
        ods::add "-- driver of $short[ods::scopes_note $srcs $target]" $srcs
        if {[llength $srcs]} { ods::highlight $srcs } else { ods::highlight [list $target] }
    }
    set where ""
    if {[dict get $r file] ne ""} {
        set where "[file tail [dict get $r file]]:[dict get $r line]  "
    }
    puts "ods: $where[dict get $r note]"
    ods::gui_status "$where[dict get $r note]"
    ods::show_src [dict get $r file] [dict get $r line] [dict get $r scope] \
        [dict get $r note] [dict get $r lines]
    return $r
}

# Driver / Load on the signal popup menu: add the signals that drive NAMES
# (with loads: the signals that NAMES drive), highlight them, and show where
# the first of NAMES is written (read)
proc ods::neighbours {names loads} {
    variable fanin
    variable fanout
    variable dloc
    variable lloc
    set found {}
    set msgs {}
    set where ""
    foreach sig $names {
        set sig [ods::base $sig]
        set short [ods::tail $sig $sig]
        set list {}
        if {$loads} {
            if {[info exists fanout($sig)]} { set list $fanout($sig) }
            if {$where eq "" && [info exists lloc($sig)]} { set where $lloc($sig) }
            set title "-- driven from $short"
            set none "$short: nothing in the design reads it"
            set verb "drives"
        } else {
            if {[info exists fanin($sig)]} { set list $fanin($sig) }
            if {$where eq "" && [info exists dloc($sig)]} { set where $dloc($sig) }
            set title "-- drivers of $short"
            set none "$short: no driver in the design (a top-level input?)"
            set verb "is driven by"
        }
        if {![llength $list]} { lappend msgs $none; continue }
        ods::add "$title[ods::scopes_note $list $sig]" $list
        lappend found {*}$list
        set tails {}
        foreach n $list { lappend tails [ods::tail $n $sig] }
        lappend msgs "$short $verb: [join $tails {, }]"
    }
    if {[llength $found]} { ods::highlight $found }
    if {$where ne ""} {
        lassign $where file line scope lines
        ods::show_src $file $line $scope [join $msgs \n] $lines
    }
    ods::status [join $msgs "; "]
    return [llength $found]
}

# run a callback body; report errors (GTKWave would drop them)
proc ods::guard {script} {
    if {[catch {uplevel 1 $script} err]} {
        ods::status "error: $err"
        puts $::errorInfo
        catch {flush stdout}
    }
}

# The value GTKWave gave a callback variable (VAR: its full name).  GTKWave
# sets these with Tcl_SetVar(TCL_LIST_ELEMENT), so the value is one list
# element.  Tcl 8.6 leaves the variable undefined when such a set lands on an
# existing value: the stock GTKWave delivers only every second value (the
# patched one quotes the value itself).  So with the stock GTKWave the
# variable is unset after each read, keeping its traces, and the next set
# starts from no value.
proc ods::cbval {var} {
    set v ""
    if {[info exists $var]} { set v [lindex [set $var] 0] }
    if {![ods::patched]} { ods::cbclear $var }
    return $v
}

# unset a callback variable and put its traces back (::trace: inside ods::,
# a plain trace is ods::trace)
proc ods::cbclear {var} {
    set traces [::trace info variable $var]
    unset -nocomplain $var
    foreach t [lreverse $traces] { ::trace add variable $var {*}$t }
}

# a double-click in the signal tree: GTKWave adds the signal itself (the
# patched GTKWave before this runs, the stock one after), the inputs of its
# drivers come from here
proc ods::on_dclick {args} {
    ods::guard {
        set sig [ods::cbval ::gtkwave::cbTreeSigDoubleClick]
        if {$sig ne ""} { ods::drivers $sig 0 }
    }
}

proc ods::on_traces {args} {
    ods::enum_filters
}

# File > Reload: facility names may have changed, and the helper has the
# old waveform
proc ods::on_reload {args} {
    variable fac
    array unset fac
    ods::helper_stop
}

# the patched GTKWave sets these to [list MARKER NAME ...]
proc ods::on_trace_driver {args} {
    ods::guard {
        set v [ods::cbval ::gtkwave::cbTraceDriver]
        if {[llength $v] >= 2} { ods::trace [lindex $v 1] [lindex $v 0] }
    }
}

# the marker moved while the source window shows a signal's driver: the
# driver at the new marker, in the source window only
proc ods::on_trace_view {args} {
    ods::guard {
        set v [ods::cbval ::gtkwave::cbTraceDriverView]
        if {[llength $v] >= 2} { ods::trace [lindex $v 1] [lindex $v 0] 1 }
    }
}

proc ods::on_show_drivers {args} {
    ods::guard {
        set v [ods::cbval ::gtkwave::cbShowDrivers]
        if {[llength $v] >= 2} { ods::neighbours [lrange $v 1 end] 0 }
    }
}

proc ods::on_show_loads {args} {
    ods::guard {
        set v [ods::cbval ::gtkwave::cbShowLoads]
        if {[llength $v] >= 2} { ods::neighbours [lrange $v 1 end] 1 }
    }
}

if {![info exists ods::hooked]} {
    set ods::hooked 1
    set hooks {
        ::gtkwave::cbTreeSigDoubleClick ods::on_dclick
        ::gtkwave::cbTracesUpdated ods::on_traces
        ::gtkwave::cbReloadEnd ods::on_reload
    }
    if {[ods::patched]} {
        lappend hooks ::gtkwave::cbTraceDriver ods::on_trace_driver \
            ::gtkwave::cbTraceDriverView ods::on_trace_view \
            ::gtkwave::cbShowDrivers ods::on_show_drivers \
            ::gtkwave::cbShowLoads ods::on_show_loads
    }
    foreach {var handler} $hooks {
        # stock GTKWave: start from no value (see ods::cbval)
        if {![ods::patched]} { unset -nocomplain $var }
        ::trace add variable $var write $handler
    }
    unset hooks var handler
}
"""


def tcl_word(s):
    """S as one Tcl word, exact in a command and in a list: special
    characters are backslash-quoted; the empty string is {}."""
    s = "" if s is None else str(s)
    if not s:
        return "{}"
    out = []
    for i, ch in enumerate(s):
        if ch in '{}[]$"\\;':
            out.append("\\" + ch)
        elif ch == " ":
            out.append("\\ ")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "#" and i == 0:
            out.append("\\#")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\u{ord(ch):04x}")
        elif ord(ch) > 127:
            # \u keeps the script ASCII whatever encoding Tcl reads it with
            out.append(f"\\u{ord(ch):04x}" if ord(ch) <= 0xFFFF else "?")
        else:
            out.append(ch)
    return "".join(out)


def tcl_elem(x):
    """A Tcl list element: a string (or number) as tcl_word, a list or tuple
    as a braced, nested list."""
    if isinstance(x, (list, tuple)):
        return "{" + " ".join(tcl_elem(i) for i in x) + "}"
    return tcl_word(x)


def tcl_dict(d):
    """A Tcl dict (a list KEY VALUE ...) of a Python dict; list values become
    nested lists."""
    return " ".join(f"{tcl_word(k)} {tcl_elem(v)}" for k, v in d.items())


def tcl_quote(s):
    """S as one Tcl word: bare when that is safe, else braced, else
    backslash-quoted."""
    if s and all(c.isalnum() or c in "._-:/" for c in s):
        return s
    if s and not any(c in "{}\\" for c in s):
        return "{" + s + "}"
    return tcl_word(s)


def tcl_list(items):
    return "[list " + " ".join(tcl_quote(x) for x in items) + "]"


def tcl_brace_list(items):
    """A Tcl list literal usable inside braces (no command substitution)."""
    return "{" + " ".join(tcl_quote(x) for x in items) + "}"


def enum_dict(design, wave, names):
    """Tcl dict: base name -> {VALUE NAME ...} with values formatted as
    GTKWave shows the signal in hex (upper case, zero padded)."""
    parts = []
    for name in names:
        net = design.nets.get(name)
        if net is None or net.var is None:
            continue
        enum = design.enum_of(net.var.dtype)
        if not enum:
            continue
        sig = wave.find(name) if wave is not None else None
        width = sig.width if sig is not None else design.width(net.var.dtype) or 1
        digits = max(1, (width + 3) // 4)
        pairs = []
        for val, label in sorted(enum.items()):
            pairs.append(f"{val:0{digits}X}")
            pairs.append(tcl_quote(label))
        parts.append(f"{tcl_quote(name)} [list {' '.join(pairs)}]")
    return "[dict create " + " ".join(parts) + "]" if parts else "[dict create]"


def enum_value_names(design, wave, names):
    """Tcl dict for gtkwave::sourceValueNames (the patched GTKWave's source
    window): base name -> {VALUE NAME ...} with decimal values."""
    parts = []
    for name in names:
        net = design.nets.get(name)
        if net is None or net.var is None:
            continue
        if wave is not None and wave.find(name) is None:
            continue
        enum = design.enum_of(net.var.dtype)
        if not enum:
            continue
        pairs = [x for val, label in sorted(enum.items()) for x in (str(val), label)]
        parts.append(f"{tcl_word(name)} {tcl_elem(pairs)}")
    return "[dict create " + " ".join(parts) + "]" if parts else "[dict create]"


def trace_groups(res):
    """Signal groups for a trace result: the net, its drivers' inputs, its
    loads' outputs."""
    name = res["net"]["name"]
    ins, outs = [], []
    for g in res["drivers"]:
        for i in g["inputs"]:
            if i["net"] not in ins and i["net"] != name:
                ins.append(i["net"])
    for g in res["loads"]:
        for o in g["outputs"]:
            if o["net"] not in outs and o["net"] != name:
                outs.append(o["net"])
    outs = [o for o in outs if o not in ins]
    groups = [(f"-- traced: {name}", [name])]
    if ins:
        groups.append(("-- inputs of its drivers", ins))
    if outs:
        groups.append(("-- driven from it", outs))
    return groups


def write_script(path, design, wave, groups, marker=None, title="ods", span=None):
    names = [n for _t, ns in groups for n in ns]
    lines = [f"# {title}", "# generated by ods.py; load with: gtkwave -S <this file> <wave>",
             TCL_HELPERS, f"set ods::enums {enum_dict(design, wave, names)}"]
    for t, ns in groups:
        lines.append(f"ods::add {tcl_quote(t)} {tcl_list(ns)}")
    if marker is not None:
        if span is None and wave is not None:
            span = max(1, wave.end_time // 50)
        lines.append(f"ods::show {marker} {span or 0}")
    lines.append("gtkwave::setZoomFactor [gtkwave::getZoomFactor]")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def source_sites(design, names):
    """{name: [file path, line, instance, [other lines]]} of where each net is
    written (dloc) and read (lloc), for the Driver / Load menu items."""
    cache = {}
    dloc, lloc = {}, {}
    for name in names:
        for table, loads in ((dloc, False), (lloc, True)):
            site = analysis.source_site(design, name, loads=loads, cache=cache)
            if site:
                fid, line, inst, others = site
                path = design.file_path(fid)
                if path:
                    table[name] = [path, line, inst, others]
    return dloc, lloc


def write_session(path, design, wave, show=()):
    """Startup script with the netlist's fan-in/fan-out tables."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ods_py = os.path.join(here, "ods.py")
    fanin, fanout = {}, {}
    names = [n for n in design.nets if wave is None or wave.find(n) is not None]
    for name in names:
        net = design.nets[name]
        ins = []
        for d in net.drivers:
            for n in d.sources + d.conds + d.clocks:
                if n != name and n not in ins:
                    ins.append(n)
        if ins:
            fanin[name] = ins
        outs = []
        for d in net.loads:
            for n in d.targets:
                if n != name and n not in outs:
                    outs.append(n)
        if outs:
            fanout[name] = outs
    dloc, lloc = source_sites(design, names)
    lines = ["# ODS GTKWave session -- generated by ods.py",
             "# gtkwave -S <this file> <wave>   (add -W for a Tcl console on the terminal)",
             "# Double-click a signal in the signal tree: it is added with its drivers' inputs.",
             "# Patched GTKWave (verilator-uvm/gtkwave): t traces the selected signal's driver",
             "#   at the marker; right-click a signal for Driver / Load; the source window",
             "#   shows the source lines with the signals' values at the marker, and the",
             "#   traced driver follows the marker.",
             "# Tcl: ods::drivers SIG, ods::loads SIG, ods::trace SIG ?TIME?,",
             "#      ods::why SIG (at the marker), ods::src FILE:LINE",
             TCL_HELPERS, SESSION_PROCS]
    lines.append("set ods::cmd_base " + tcl_list(["python3", ods_py]))
    opts = ["--tree", os.path.abspath(design.tree_path)]
    if design.meta_path:
        opts += ["--meta", os.path.abspath(design.meta_path)]
    if wave is not None:
        opts += ["--vcd", os.path.abspath(wave.path)]
    lines.append("set ods::opts " + tcl_list(opts))
    lines.append("array set ods::fanin {")
    for k, v in sorted(fanin.items()):
        lines.append(f"  {tcl_quote(k)} {tcl_brace_list(v)}")
    lines.append("}")
    lines.append("array set ods::fanout {")
    for k, v in sorted(fanout.items()):
        lines.append(f"  {tcl_quote(k)} {tcl_brace_list(v)}")
    lines.append("}")
    # where each net is written / read: {file line instance {other lines}}
    for var, table in (("dloc", dloc), ("lloc", lloc)):
        lines.append(f"array set ods::{var} {{")
        for k, v in sorted(table.items()):
            lines.append(f"  {tcl_word(k)} {tcl_elem(v)}")
        lines.append("}")
    lines.append(f"set ods::enums {enum_dict(design, wave, list(design.nets))}")
    lines.append("set gtkwave::sourceValueNames "
                 + enum_value_names(design, wave, list(design.nets)))
    for s in show:
        lines.append(f"ods::add \"\" {tcl_list([s])}")
    lines.append("ods::enum_filters")
    lines.append("if {[ods::patched]} {")
    lines.append("    # load the design in the helper now, so the first t is quick too")
    lines.append("    catch {ods::helper_start}")
    lines.append('    puts "ods: session ready: t traces the selected signal\'s driver at the marker; '
                 'right-click a signal for Driver / Load"')
    lines.append("} else {")
    lines.append('    puts "ods: session ready (ods::drivers, ods::loads, ods::trace, ods::why, ods::src)"')
    lines.append("}")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
