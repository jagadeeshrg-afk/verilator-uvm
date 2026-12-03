"""Build the HTML debugger: one self-contained file (no network access needed)
with the design, the waveform, precomputed causes, coverage, assertions,
UVM data and transaction streams embedded as JSON."""

import datetime
import json
import math
import os
import re
import sys

from . import __version__, analysis, coverage, sva, txn, uvm
from .evaluate import Evaluator
from .netlist import Design
from .vcd import Wave

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "viewer", "ods_viewer.html")


def _say(msg):
    print(f"ods html: {msg}", file=sys.stderr)


def build(args):
    t0 = datetime.datetime.now()
    for p in [*(args.log or []), *(getattr(args, "cov", None) or []), *(args.uvm_src or [])]:
        if not os.path.isfile(p):
            _say(f"warning: no such file: {p}")
    dbg = load_uvm_debug(args)
    design = Design(args.tree, args.meta) if args.tree else None
    wave = Wave(args.vcd) if args.vcd else None
    if design is None and dbg is None:
        sys.exit("ods html: --tree and --vcd (the design and its waveform) or --uvm-debug "
                 "(the simulator's UVM capture) are needed")
    if design is not None and wave is None:
        sys.exit("ods html: --vcd is needed with --tree")
    if design is not None:
        _say(f"design: {len(design.instances)} instances, {len(design.nets)} nets; "
             f"waveform: {len(wave.signals)} signals")
    if wave is not None:
        unit, factor, end, secs = wave.unit, wave.factor, wave.end_time, wave.time_unit_seconds()
    else:  # a UVM-only page: picosecond units, up to the last captured record
        unit, factor, secs = "ps", 1, 1e-12
        end = int(math.ceil(dbg.last_time() * 1000)) + 1

    def conv(t_ns):
        return int(round(t_ns * 1e-9 / secs))
    src_paths = list(args.uvm_src or [])
    if dbg is not None:
        found = dbg.source_files([os.getcwd(), os.path.dirname(os.path.abspath(dbg.path or "."))])
        known = {os.path.realpath(p) for p in src_paths}
        src_paths += [p for p in found if os.path.realpath(p) not in known]
    anchor = args.vcd or (dbg.path if dbg is not None and dbg.path else ".")
    data = {"meta": {"title": os.path.basename(os.path.dirname(os.path.abspath(anchor))),
                     "generated": t0.strftime("%Y-%m-%d %H:%M"), "version": __version__,
                     "unit": unit, "factor": factor, "end": end,
                     "top": design.top if design is not None else "",
                     "vcd": os.path.abspath(args.vcd) if args.vcd else "",
                     "tree": os.path.abspath(args.tree) if args.tree else "",
                     "ods": os.path.join(os.path.dirname(HERE), "ods.py")}}
    data["files"] = files_table(design, src_paths)
    if design is not None:
        data["insts"] = [{"path": i.path, "module": i.module.orig,
                          "file": i.module.loc.fid if i.module.loc else None,
                          "line": i.module.loc.line if i.module.loc else None,
                          "parent": i.parent.path if i.parent else None,
                          "kind": i.module.kind} for i in design.instances.values()]
        data["sigs"], data["enums"] = signals_table(design, wave, args.max_changes)
        data["nets"], data["drv"] = nets_table(design, wave)
        data["causes"], data["decs"] = causes_table(design, wave, data["nets"])
        data["sch"] = schematic_table(design)
        asserts, logmsgs = sva.collect(design, wave, args.log)
    else:
        data.update(insts=[], sigs={}, enums=[], nets={}, drv=[], causes={}, decs=[], sch={})
        asserts, logmsgs = [], []
    data["asserts"] = [_slim_assert(a) for a in asserts]
    data["simlog"] = logmsgs
    if args.cov and design is not None:
        pts, labels = coverage.load(args.cov)
        data["cov"] = coverage_table(design, pts, labels, data["files"])
    uv = uvm.collect(args.log, src_paths) if args.log else None
    if uv and (uv["messages"] or uv["topology"]):
        data["uvm"] = uv
    where, fid_of = source_lookups(data["files"], src_paths)
    streams = []
    if design is not None:
        try:
            streams += txn.auto_streams(design, wave)
        except KeyError as e:
            _say(str(e))
        for spec in args.txn:
            name, sigs, idle = txn.parse_spec(spec)
            try:
                full = [analysis.find_net(design, wave, s) for s in sigs]
                streams.append(txn.signal_stream(design, wave, name, full, idle))
            except KeyError as e:
                _say(f"skipped stream {name}: {e}")
    if dbg is not None:
        data["uvmdbg"] = dbg.viewer_data(conv, where, fid_of)
        streams += dbg.streams(conv, end, where, fid_of)
        s = data["uvmdbg"]["summary"]
        _say(f"UVM capture: {s['components']} components, {s['sequences']} sequences, "
             f"{s['items']} items, {s['conflicts']} factory findings"
             + ("" if s["complete"] else " (the run stopped early: no final tables)"))
    elif uv and uv["sequences"]:
        streams.append(txn.sequence_stream(uv))
    data["txn"] = streams
    if args.checkpoints:
        data["ckpt"] = checkpoints_table(args.checkpoints)
    write_html(args.out, data)
    secs = (datetime.datetime.now() - t0).total_seconds()
    _say(f"wrote {args.out} ({os.path.getsize(args.out) // 1024} KB) in {secs:.1f}s")


def load_uvm_debug(args):
    """The simulator's UVM capture: --uvm-debug FILE, or the records stored in
    the unified database (--db), whose recorded inputs also fill in --tree,
    --vcd, --log, --cov and --uvm-src when they are not given."""
    if getattr(args, "db", None):
        from . import vdb
        db = vdb.Vdb(args.db)
        db.fill_args(args)
        dbg = db.uvm_debug()
        if dbg is not None:
            return dbg
    if not getattr(args, "uvm_debug", None):
        return None
    from .uvmdebug import UvmDebug
    return UvmDebug(args.uvm_debug)


def source_lookups(files, src_paths):
    """where(class name) -> [file id, line] of the class in the embedded
    sources; fid_of(file name) -> the embedded file's id (by base name)."""
    by_path, by_name = {}, {}
    for fid, info in files.items():
        by_path[os.path.realpath(info["path"])] = fid
        by_name.setdefault(info["name"], fid)
    classes = uvm.read_sources(src_paths)["classes"] if src_paths else {}

    def where(type_name):
        c = classes.get(re.sub(r"\s*#.*", "", type_name or "").split("::")[-1])
        if not c:
            return None
        fid = by_path.get(os.path.realpath(c["path"])) or by_name.get(c["file"])
        return [fid, c["line"]] if fid else None

    def fid_of(fname):
        return by_name.get(os.path.basename((fname or "").replace("\\", "/"))) if fname else None
    return where, fid_of


def files_table(design, extra):
    out = {}
    for fid, info in (design.files.items() if design is not None else ()):
        if not design.user_file(fid):
            continue
        lines = design.source_lines(fid)
        if not lines:
            continue
        out[fid] = {"name": os.path.basename(info.get("filename", "")),
                    "path": info.get("filename", ""), "lines": lines}
    known = {os.path.realpath(design.file_path(f)) for f in out} if design is not None else set()
    for k, path in enumerate(extra or []):
        if os.path.realpath(path) in known or not os.path.exists(path):
            continue
        with open(path, errors="replace") as f:
            out[f"u{k}"] = {"name": os.path.basename(path), "path": path,
                            "lines": f.read().split("\n")}
    return out


def signals_table(design, wave, cap):
    """name -> [width, times, values, enum index]; aliases share arrays by
    reference in the page (one copy per VCD id)."""
    enums = []
    enum_ix = {}
    sigs = {}
    total = 0
    codes = {}
    for name, sig in sorted(wave.signals.items()):
        tr = sig.trace
        total += len(tr.times)
        if total > cap:
            _say(f"waveform capped at {cap} changes; later signals have no data")
            break
        net = design.nets.get(name)
        e = None
        if net is not None and net.var is not None:
            enum = design.enum_of(net.var.dtype)
            if enum:
                key = json.dumps(sorted(enum.items()))
                if key not in enum_ix:
                    enum_ix[key] = len(enums)
                    enums.append({str(k): v for k, v in enum.items()})
                e = enum_ix[key]
        if sig.code in codes:
            sigs[name] = [sig.width, "@" + codes[sig.code], None, e]
        else:
            codes[sig.code] = name
            sigs[name] = [sig.width, tr.times, tr.values, e]
    return sigs, enums


def nets_table(design, wave):
    drv = []
    for d in design.drivers:
        span = design.driver_lines(d)
        drv.append([d.kind, d.inst.path if d.inst else "", span[0] if span else None,
                    span[1] if span else None, span[2] if span else None,
                    design.driver_text(d), d.targets, d.sources, d.conds, d.clocks,
                    design.proc_label(d.stmt.proc) if d.stmt else (d.text or "port")])
    nets = {}
    for name, net in design.nets.items():
        var = net.var
        decl = [var.loc.fid, var.loc.line] if var is not None and var.loc else [None, None]
        nets[name] = [[d.id for d in net.drivers], [d.id for d in net.loads], decl[0], decl[1],
                      (var.direction.lower() if var is not None else ""),
                      (var.vartype if var is not None else "")]
    return nets, drv


def causes_table(design, wave, nets, cap=400000):
    """For each change of each driven net: the assignment that made it.
    [time, driver id, sampled(0/1), how, [[decision id, branch line], ...]]"""
    ev = Evaluator(design, wave)
    decs = []
    dec_ix = {}
    out = {}
    budget = cap
    races = 0
    for name, net in design.nets.items():
        if not net.drivers:
            continue
        sig = wave.find(name)
        if sig is None:
            continue
        times = sig.trace.times
        if len(times) > budget:
            continue
        budget -= len(times)
        rows = []
        for t in times:
            te, causes = ev.causes(name, t)
            if not causes:
                continue
            c = causes[0]
            d = c["driver"]
            dl = []
            for node, branch in c["decisions"]:
                key = (node.get("addr"), d.inst.path, id(branch) if isinstance(branch, dict)
                       else branch)
                if key not in dec_ix:
                    info = ev.decision_text(node, branch, d.inst, t, False)
                    dec_ix[key] = len(decs)
                    decs.append([info["file"], info["line"], info["text"],
                                 [n for n, _v in info["values"]], info["branch_line"]])
                dl.append(dec_ix[key])
            rows.append([te, d.id, 1 if c.get("sampled") else 0, c["how"], dl,
                         len(causes), c.get("race") or []])
            if c["how"] == "race":
                races += 1
        if rows:
            out[name] = rows
    _say(f"causes: {sum(len(v) for v in out.values())} value changes explained"
         + (f"; {races} came from inputs that changed at the clock edge (races)" if races else ""))
    return out, decs


def schematic_table(design):
    """Per instance: ports, process blocks (inputs/outputs) and child cells
    with their connections, for the block schematic."""
    out = {}
    for path, inst in design.instances.items():
        mod = inst.module
        ports = [[v.name, v.direction.lower()] for v in mod.vars.values()
                 if v.direction in ("INPUT", "OUTPUT", "INOUT")]
        blocks = {}
        for d in design.drivers:
            if d.inst is not inst:
                continue
            if d.stmt is None:
                continue
            proc = d.stmt.proc
            b = blocks.setdefault(proc.id, [proc.id, proc.kind,
                                            design.proc_label(proc).split(" @ ")[0],
                                            proc.loc.fid if proc.loc else None,
                                            proc.loc.line if proc.loc else None, [], []])
            for n in d.sources + d.conds + d.clocks:
                if n not in b[5]:
                    b[5].append(n)
            for n in d.targets:
                if n not in b[6]:
                    b[6].append(n)
        cells = []
        for cell in mod.cells:
            child = design.instances.get(f"{path}.{cell.name}")
            if child is None:
                continue
            pins = []
            for pin in cell.pins:
                port = child.module.by_addr.get(pin.port_addr) or child.module.vars.get(pin.name)
                if port is None or pin.expr is None:
                    continue
                refs = design.refs(mod, pin.expr)
                names = [n for n in (design.resolve(r, inst) for r in refs) if n]
                pins.append([pin.name, port.direction.lower(), names])
            cells.append([cell.name, child.module.orig, pins])
        out[path] = {"ports": ports, "blocks": list(blocks.values()), "cells": cells}
    return out


def _slim_assert(a):
    out = {k: a[k] for k in ("kind", "label", "message", "line", "eline", "file", "file_name",
                             "module", "text")}
    out["instances"] = []
    for ia in a["instances"]:
        x = {k: ia.get(k) for k in ("path", "evaluated", "why_not", "attempts", "pass", "fail",
                                    "vacuous", "disabled", "pending", "agrees_with_log")}
        x["log_failures"] = ia.get("log_failures", [])
        x["failures"] = ia.get("failures", [])
        x["spans"] = ia.get("spans", [])[:20000]
        x["signals"] = ia.get("signals", [])
        out["instances"].append(x)
    return out


def coverage_table(design, points, labels, files):
    by_path = {}
    for fid, info in files.items():
        by_path[info["path"]] = fid
        by_path.setdefault(info["name"], fid)
    rows = []
    for p in points:
        fid = by_path.get(p["file"]) or by_path.get(os.path.basename(p["file"]))
        rows.append([p["type"], fid, p["file"], p["line"], p["hier"], p["comment"], p["counts"],
                     p["extra"]])
    return {"labels": labels, "points": rows}


def checkpoints_table(directory):
    path = os.path.join(directory, "replay.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        info = json.load(f)
    info["dir"] = os.path.abspath(directory)
    return info


def write_html(out, data):
    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    with open(TEMPLATE.replace(".html", ".js"), encoding="utf-8") as f:
        script = f.read()
    blob = json.dumps(data, separators=(",", ":"), default=str).replace("</", "<\\/")
    page = page.replace("/*ODS_DATA*/{}", blob, 1)
    page = page.replace('<script src="ods_viewer.js"></script>', "<script>\n" + script + "</script>",
                        1)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
