#!/usr/bin/env python3
"""ODS: debug views for Verilator simulations, around GTKWave.

Inputs are what a Verilator flow already writes: the --json-only netlist
(Vtop.tree.json and Vtop.tree.meta.json), a VCD waveform, coverage data
files, and the simulation log.

Commands:
  trace SIGNAL      drivers and loads of a signal (values at --time), and a
                    GTKWave script that shows them (--tcl FILE)
  why SIGNAL        cause chain of the signal's value at --time: the
                    assignment that set it, the decisions on its path, and
                    back through the sources
  src2wave FILE:LINE   signals on a source line, per instance (and --tcl)
  wave2src SIGNAL   where a signal is declared, written and read
  cone SIGNAL       fan-in (or --out fan-out) cone, --depth levels
  driver SIGNAL     where the value at --time comes from (or --loads: where it
                    goes): source location, lines, note, signals; --tcl prints
                    it as a Tcl dict for the GTKWave session (t key, menu)
  serve             the GTKWave session's helper: answers driver requests on
                    stdin, loading the design and the waveform only once
  gtkwave           GTKWave startup script: enum names, ods_* Tcl commands
  html              the HTML debugger (waveform, source, drivers, schematic,
                    coverage, assertions, UVM, transactions, cause chains)
  assertions        assertion results: log failures and evaluated attempts
  coverage          coverage summary per type and instance
  uvm               UVM topology, sequences and message summary (from the log
                    and the testbench sources)
  uvm-debug FILE VIEW   UVM data the simulator captured (verilator
                    --uvm-debug): factory overrides, findings and
                    replacement trace, topology, sequence tree, items,
                    arbitration, locks, config/resource databases and
                    lookup trace, phases, messages
  db build|info|search|value|query   the unified verification database:
                    every input of a run in one indexed SQLite file
  replay-build / replay-run   checkpoint-based time travel (see replay.py)
  xmerge IN OUT     four-state VCD from a verilator --x-prop run: each
                    <name>__Vxp mask becomes x bits of <name> (for GTKWave;
                    the other commands merge the masks when they load a VCD)

Run "ods.py COMMAND -h" for the options of each command.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from odslib import analysis  # noqa: E402
from odslib.netlist import Design  # noqa: E402
from odslib.vcd import Wave  # noqa: E402


def parse_time(text, wave):
    """'405000', '405ns', '405 ns' -> time in the waveform's units."""
    if text is None:
        return None
    return wave.parse_time(text) if wave is not None else int(text)


def load(args, need_wave=True):
    design = Design(args.tree, args.meta)
    wave = None
    if need_wave and args.vcd:
        wave = Wave(args.vcd)
    return design, wave


def common(p, wave=True):
    p.add_argument("--tree", required=True, help="Verilator --json-only output (V<top>.tree.json)")
    p.add_argument("--meta", help="its .tree.meta.json (default: next to --tree)")
    if wave:
        p.add_argument("--vcd", help="VCD waveform written by the same build")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")


def tfmt(wave, t):
    return wave.format_time(t) if wave is not None and t is not None else str(t)


# -- trace -----------------------------------------------------------------
def cmd_trace(args):
    design, wave = load(args)
    name = analysis.find_net(design, wave, args.signal)
    time = parse_time(args.time, wave) if wave else None
    res = analysis.trace(design, wave, name, time)
    if args.tcl:
        from odslib import gtkwave
        sigs = gtkwave.trace_groups(res)
        gtkwave.write_script(args.tcl, design, wave, sigs, marker=time,
                             title=f"ods trace {name}")
        print(f"wrote {args.tcl}", file=sys.stderr)
    if args.json:
        print(json.dumps(res, indent=1, default=str))
        return
    info = res["net"]
    head = f"{name}"
    if info.get("decl"):
        kind = info.get("direction", "none")
        kind = kind if kind != "none" else info.get("vartype", "").lower()
        head += f"  ({kind}, declared {info['decl']})"
    print(head)
    if "value" in res:
        print(f"  value at {tfmt(wave, time)}: {res['value']}"
              f"  (last change {tfmt(wave, res.get('last_change'))})")
    print(f"\nDrivers ({sum(len(g['statements']) for g in res['drivers'])}):")
    for g in res["drivers"]:
        print(f"  [{g['label']}]")
        for s in g["statements"]:
            print(f"    {s['where']:<28} {s['text']}")
        if g["inputs"]:
            parts = []
            for i in g["inputs"]:
                v = f"={i['value']}" if i["value"] is not None else ""
                parts.append(f"{_short(i['net'], name)}{v}" + ("" if i["role"] == "data"
                                                               else f" ({i['role']})"))
            print("      inputs: " + ", ".join(parts))
    if not res["drivers"]:
        print("  (none: a top-level input, or written only outside the netlist)")
    print(f"\nLoads ({len(res['loads'])} blocks):")
    for g in res["loads"]:
        outs = ", ".join(_short(o["net"], name) + (f"={o['value']}" if o["value"] is not None
                                                   else "") for o in g["outputs"])
        lines = ",".join(str(x) for x in g["lines"] if x)
        print(f"  [{g['label']}] lines {lines}")
        if outs:
            print(f"      -> {outs}")


def _short(net, ref):
    """Drop the instance prefix shared with the traced net."""
    scope = ref.rsplit(".", 1)[0] + "."
    return net[len(scope):] if net.startswith(scope) else net


# -- why -------------------------------------------------------------------
def cmd_why(args):
    design, wave = load(args)
    if wave is None:
        sys.exit("why needs --vcd")
    name = analysis.find_net(design, wave, args.signal)
    time = parse_time(args.time, wave) if args.time else wave.end_time
    chain = analysis.why(design, wave, name, time, args.depth)
    if args.json:
        print(json.dumps(chain, indent=1, default=str))
        return
    for k, step in enumerate(chain):
        pad = "  " * k
        if "error" in step:
            print(f"{pad}{step['net']}: {step['error']}")
            break
        prev = f" (was {step['prev']})" if step.get("prev") is not None else ""
        print(f"{pad}{step['net']} = {step['value']}{prev}, set at {tfmt(wave, step['time'])}")
        if not step["causes"]:
            print(f"{pad}  {analysis.no_cause_note(step)}")
            continue
        for c in step["causes"]:
            how = {"run": "", "run?": " (x values on the way: uncertain)",
                   "value": " (by value: timing-controlled code)", "only": "", "wire": "",
                   "race": " -- RACE: inputs that changed at this edge were used with their "
                           "new values"}
            edge = f", on {c['clock']} edge, inputs sampled before it" if c.get("sampled") else \
                f", on {c['clock']} edge" if c.get("clock") else ""
            print(f"{pad}  by {c['proc']}{edge}{how.get(c['how'], '')}")
            print(f"{pad}    {c['where']}: {c['text']}")
            for dec in c["decisions"]:
                vals = ", ".join(f"{_short(n, step['net'])}={v}" for n, v in dec["values"])
                to = f" -> line {dec['branch_line']}" if dec.get("branch_line") else ""
                print(f"{pad}    {dec['file']}:{dec['line']}: {dec['text']}  [{vals}]{to}")
            srcs = []
            for s in c["sources_now"]:
                if s.get("value") is None:
                    continue
                mark = " *" if s.get("changed_here") else ""
                srcs.append(f"{_short(s['net'], step['net'])}={s['value']}{mark}")
            if srcs:
                label = "sources as the edge saw them" if c.get("race_inputs") else "sources"
                print(f"{pad}    {label}: " + ", ".join(srcs)
                      + ("  (* changed at this time)" if any("*" in x for x in srcs) else ""))
            if c.get("race_inputs"):
                print(f"{pad}    changed in the same time step as the edge (used with their new "
                      "values): " + ", ".join(f"{_short(r['net'], step['net'])} {r['before']}->"
                                              f"{r['value']}" for r in c["race_inputs"]))
            if len(step["causes"]) > 1:
                print(f"{pad}    (one of {len(step['causes'])} candidate assignments)")
                break


# -- src2wave / wave2src / cone --------------------------------------------
def cmd_src2wave(args):
    design, wave = load(args)
    fname, _, line = args.location.rpartition(":")
    res = analysis.src2wave(design, fname, int(line))
    if args.tcl:
        from odslib import gtkwave
        groups = [(f"-- {h['instance']} ({res['file']}:{res['line']})", h["nets"])
                  for h in res["hits"]]
        gtkwave.write_script(args.tcl, design, wave, groups,
                             marker=parse_time(args.time, wave) if wave and args.time else None,
                             title=f"ods src2wave {args.location}")
        print(f"wrote {args.tcl}", file=sys.stderr)
    if args.json:
        print(json.dumps(res, indent=1))
        return
    if args.names:
        for h in res["hits"]:
            for n in h["nets"]:
                if wave is None or wave.find(n) is not None:
                    print(n)
        return
    print(f"{res['file']}:{res['line']}: {res['text']}")
    for h in res["hits"]:
        print(f"  {h['instance']}: " + ", ".join(n.rsplit('.', 1)[1] if n.count('.') else n
                                               for n in h["nets"]))
        if wave is not None:
            missing = [n for n in h["nets"] if wave.find(n) is None]
            if missing:
                print("    not in the waveform: " + ", ".join(missing))


def cmd_wave2src(args):
    design, wave = load(args)
    name = analysis.find_net(design, wave, args.signal)
    res = analysis.wave2src(design, name)
    if args.json:
        print(json.dumps(res, indent=1, default=str))
        return
    print(f"{name}: declared {res['net'].get('decl', '?')}")
    for title, items in (("written", res["writes"]), ("read", res["reads"])):
        print(f"  {title} at:")
        for d in items:
            print(f"    {d['where']:<28} {d['text']}")


def cmd_cone(args):
    design, wave = load(args)
    name = analysis.find_net(design, wave, args.signal)
    res = analysis.cone(design, name, "out" if args.out else "in", args.depth,
                        not args.through_flops)
    if args.json:
        print(json.dumps(res, indent=1))
        return
    by_level = {}
    for n, lvl in res["nets"].items():
        by_level.setdefault(lvl, []).append(n)
    for lvl in sorted(by_level):
        print(f"level {lvl}: " + ", ".join(sorted(by_level[lvl])))


# -- driver (the GTKWave session's t key and Driver / Load items) ---------
def driver_query(design, wave, signal, time_text, loads=False):
    name = analysis.find_net(design, wave, signal)
    time = None
    if time_text not in (None, "") and wave is not None:
        t = parse_time(time_text, wave)
        time = t if t is not None and t >= 0 else None
    return analysis.driver_at(design, wave, name, time, loads=loads)


def cmd_driver(args):
    design, wave = load(args)
    res = driver_query(design, wave, args.signal, args.time, args.loads)
    if args.tcl:
        from odslib import gtkwave
        print(gtkwave.tcl_dict(res))
        return
    if args.json:
        print(json.dumps(res, indent=1, default=str))
        return
    if res["file"]:
        print(f"{res['file']}:{res['line']}  (in {res['scope']})")
    print(res["note"])
    if res["signals"]:
        print(("loads: " if args.loads else "drivers: ") + ", ".join(res["signals"]))


def cmd_serve(args):
    """The GTKWave session's helper: loads the design and the waveform once,
    then answers one request per line on stdin,
        driver<TAB>SIGNAL<TAB>TIME<TAB>[loads]
    with one line on stdout, a Tcl dict (as driver --tcl), or {error MESSAGE}.
    Ends at the end of stdin (when GTKWave exits)."""
    from odslib import gtkwave
    design, wave = load(args)
    for line in sys.stdin:
        parts = line.rstrip("\r\n").split("\t")
        try:
            if parts[0] != "driver" or len(parts) < 3:
                raise ValueError(f"bad request {line.strip()!r}")
            res = driver_query(design, wave, parts[1], parts[2],
                               loads=len(parts) > 3 and parts[3] == "loads")
            out = gtkwave.tcl_dict(res)
        except KeyError as e:
            out = gtkwave.tcl_dict({"error": f"ods: {e.args[0] if e.args else e}"})
        except Exception as e:  # noqa: BLE001  (keep serving)
            out = gtkwave.tcl_dict({"error": f"ods: {type(e).__name__}: {e}"})
        sys.stdout.write(out + "\n")
        sys.stdout.flush()


# -- other commands live in their modules ---------------------------------
def cmd_gtkwave(args):
    from odslib import gtkwave
    design, wave = load(args)
    gtkwave.write_session(args.out, design, wave, args.signals or [])
    print(f"wrote {args.out}")


def cmd_html(args):
    from odslib import viewer
    viewer.build(args)


def cmd_assertions(args):
    from odslib import sva
    sva.main(args)


def cmd_coverage(args):
    from odslib import coverage
    coverage.main(args)


def cmd_uvm(args):
    from odslib import uvm
    uvm.main(args)


def cmd_uvm_debug(args):
    from odslib import uvmdebug
    if args.db and args.file in uvmdebug.VIEWS and args.view == "summary":
        args.view, args.file = args.file, None  # "uvm-debug --db run.vdb factory"
    if not args.file and not args.db:
        sys.exit("ods uvm-debug: give the capture file (ovs_uvm_debug.jsonl) or --db")
    uvmdebug.main(args)


def cmd_db(args):
    from odslib import vdb
    vdb.main(args)


def cmd_xmerge(args):
    from odslib import xmerge
    count = xmerge.merge_vcd(args.vcd, args.out)
    print(f"wrote {args.out}: {count} signals given their x bits")


def cmd_replay_build(args):
    from odslib import replay
    replay.build(args)


def cmd_replay_run(args):
    from odslib import replay
    replay.run(args)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ods.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("trace", help="drivers and loads of a signal")
    common(p)
    p.add_argument("signal")
    p.add_argument("--time", help="show values at this time (e.g. 405000 or 405ns)")
    p.add_argument("--tcl", help="write a GTKWave script that shows the signal, its drivers' "
                                 "inputs and its loads")
    p.set_defaults(fn=cmd_trace)

    p = sub.add_parser("why", help="cause chain of a value")
    common(p)
    p.add_argument("signal")
    p.add_argument("--time", help="time of the value (default: end of the waveform)")
    p.add_argument("--depth", type=int, default=6)
    p.set_defaults(fn=cmd_why)

    p = sub.add_parser("src2wave", help="signals on a source line")
    common(p)
    p.add_argument("location", help="FILE:LINE")
    p.add_argument("--tcl", help="write a GTKWave script that adds them")
    p.add_argument("--time")
    p.add_argument("--names", action="store_true", help="print only the signal names")
    p.set_defaults(fn=cmd_src2wave)

    p = sub.add_parser("wave2src", help="where a signal is declared, written and read")
    common(p)
    p.add_argument("signal")
    p.set_defaults(fn=cmd_wave2src)

    p = sub.add_parser("cone", help="fan-in or fan-out cone")
    common(p)
    p.add_argument("signal")
    p.add_argument("--out", action="store_true", help="fan-out instead of fan-in")
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--through-flops", action="store_true", help="do not stop at flip-flops")
    p.set_defaults(fn=cmd_cone)

    p = sub.add_parser("driver", help="source of a value at a time, or where a signal goes")
    common(p)
    p.add_argument("signal")
    p.add_argument("--time", help="time of the value (GTKWave marker, e.g. 405000 or 405ns; "
                                  "-1: none)")
    p.add_argument("--loads", action="store_true", help="where the signal is read instead")
    p.add_argument("--tcl", action="store_true", help="print a Tcl dict (GTKWave session)")
    p.set_defaults(fn=cmd_driver)

    p = sub.add_parser("serve", help="answer driver requests on stdin (GTKWave session helper)")
    common(p)
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("gtkwave", help="GTKWave startup script (gtkwave -S FILE)")
    common(p)
    p.add_argument("--out", default="ods_session.tcl")
    p.add_argument("--signals", nargs="*", help="signals to show at startup")
    p.set_defaults(fn=cmd_gtkwave)

    p = sub.add_parser("html", help="the HTML debugger")
    p.add_argument("--tree", help="Verilator --json-only output (V<top>.tree.json); optional with "
                                  "--uvm-debug (a UVM-only page)")
    p.add_argument("--meta", help="its .tree.meta.json (default: next to --tree)")
    p.add_argument("--vcd", help="VCD waveform written by the same build")
    p.add_argument("--uvm-debug", help="the simulator's UVM capture (verilator --uvm-debug: "
                                       "ovs_uvm_debug.jsonl)")
    p.add_argument("--db", help="unified database from 'db build': its UVM data, and its recorded "
                                "inputs for the options not given")
    p.add_argument("--cov", nargs="*", default=[], help="coverage .dat files (merged first, "
                                                        "then per test)")
    p.add_argument("--log", nargs="*", default=[], help="simulation logs")
    p.add_argument("--uvm-src", nargs="*", default=[], help="UVM testbench sources "
                                                            "(topology and factory)")
    p.add_argument("--txn", nargs="*", default=[], help="transaction streams NAME=SIG[,SIG...]")
    p.add_argument("--checkpoints", help="replay directory from replay-build (time travel)")
    p.add_argument("--out", default="ods_debug.html")
    p.add_argument("--max-changes", type=int, default=2000000,
                   help="cap on value changes embedded in the page")
    p.set_defaults(fn=cmd_html)

    p = sub.add_parser("assertions", help="assertion results")
    common(p)
    p.add_argument("--log", nargs="*", default=[])
    p.set_defaults(fn=cmd_assertions)

    p = sub.add_parser("coverage", help="coverage summary")
    p.add_argument("dat", nargs="+")
    p.add_argument("--json", action="store_true")
    p.add_argument("--uncovered", action="store_true", help="list uncovered points")
    p.set_defaults(fn=cmd_coverage)

    p = sub.add_parser("uvm", help="UVM topology, sequences and messages")
    p.add_argument("--log", nargs="+", required=True)
    p.add_argument("--uvm-src", nargs="*", default=[])
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_uvm)

    from odslib import uvmdebug
    p = sub.add_parser("uvm-debug", help="UVM data captured in the simulator (--uvm-debug)")
    p.add_argument("file", nargs="?", help="ovs_uvm_debug.jsonl")
    p.add_argument("view", nargs="?", default="summary", choices=uvmdebug.VIEWS,
                   help="what to show (trace and lookups take --name)")
    p.add_argument("--name", help="trace: a type or path; lookups: a field or resource name")
    p.add_argument("--db", help="read the capture from a unified database instead")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_uvm_debug)

    p = sub.add_parser("db", help="unified verification database (SQLite)")
    dsub = p.add_subparsers(dest="dbcmd", required=True)
    q = dsub.add_parser("build", help="import a run's outputs into one database")
    q.add_argument("--out", required=True, help="database file to write (e.g. run.vdb)")
    q.add_argument("--tree", help="Verilator --json-only output (V<top>.tree.json)")
    q.add_argument("--meta", help="its .tree.meta.json (default: next to --tree)")
    q.add_argument("--vcd", help="VCD waveform")
    q.add_argument("--log", nargs="*", default=[], help="simulation logs")
    q.add_argument("--cov", nargs="*", default=[], help="coverage .dat files")
    q.add_argument("--uvm-debug", help="the simulator's UVM capture (ovs_uvm_debug.jsonl)")
    q.add_argument("--uvm-src", nargs="*", default=[], help="UVM testbench sources")
    q.add_argument("--max-changes", type=int, default=None, help="cap on stored value changes")
    q.add_argument("--quiet", action="store_true")
    for name, hlp in (("info", "tables, inputs and build timing"),
                      ("search", "indexed search over every name"),
                      ("value", "value of a signal at a time"), ("query", "run an SQL query")):
        q = dsub.add_parser(name, help=hlp)
        q.add_argument("db", help="database file")
        if name == "search":
            q.add_argument("text")
            q.add_argument("--kind", help="only this kind (signal, scope, uvm_component, ...)")
            q.add_argument("--limit", type=int, default=50)
        elif name == "value":
            q.add_argument("signal")
            q.add_argument("time", help="e.g. 405000 (waveform units) or 405ns")
        elif name == "query":
            q.add_argument("sql")
            q.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_db)

    p = sub.add_parser("xmerge", help="four-state VCD from a verilator --x-prop run")
    p.add_argument("vcd", help="VCD written with --x-prop (signals with <name>__Vxp masks)")
    p.add_argument("out", help="VCD to write: each signal shows x where its mask is set")
    p.set_defaults(fn=cmd_xmerge)

    p = sub.add_parser("replay-build", help="build a checkpointing replay of one instance")
    common(p)
    p.add_argument("--instance", required=True, help="instance to replay (e.g. sim_top.tb.dut)")
    p.add_argument("--out", required=True, help="replay directory")
    p.add_argument("--every", default="1000ns", help="checkpoint interval")
    p.add_argument("--verilator", default=None, help="verilator executable")
    p.set_defaults(fn=cmd_replay_build)

    p = sub.add_parser("replay-run", help="time travel: restore a checkpoint and re-simulate")
    p.add_argument("--dir", required=True, help="replay directory from replay-build")
    p.add_argument("--goto", help="time to travel to (restores the nearest earlier checkpoint)")
    p.add_argument("--until", help="re-simulate up to this time (default: --goto)")
    p.add_argument("--force", nargs="*", default=[], help="what-if: INPUT=VALUE@TIME")
    p.add_argument("--vcd", help="write the re-simulated window as VCD")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_replay_run)

    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except KeyError as e:
        sys.exit(f"ods: {e.args[0] if e.args else e}")


if __name__ == "__main__":
    main()
