"""Driver tracing, cause chains and source-to-wave lookups, as data.

The command line and the HTML viewer both use these functions; they return
plain dicts and lists so they can be printed or written as JSON.
"""

import re

from .evaluate import Evaluator
from .netlist import iter_nodes, parse_loc

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")


def find_net(design, wave, name):
    """Full net name for a name the user typed: an exact path, or a unique
    suffix ('dut.state_q', 'state_q'). Raises KeyError with candidates."""
    name = name.strip()
    if "[" in name:
        name = name[:name.index("[")]
    if name in design.nets or (wave is not None and wave.find(name)):
        return name
    pool = set(design.nets)
    if wave is not None:
        pool |= set(wave.signals)
    hits = sorted(n for n in pool if n.endswith("." + name))
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise KeyError(f"no signal named {name!r}")
    raise KeyError(f"{name!r} is ambiguous: " + ", ".join(hits[:12]))


def net_info(design, wave, name):
    net = design.nets.get(name)
    var = net.var if net else None
    sig = wave.find(name) if wave else None
    info = {"name": name, "in_wave": sig is not None, "width": sig.width if sig else None}
    if var is not None:
        info["direction"] = var.direction.lower()
        info["vartype"] = var.vartype
        if var.loc:
            info["decl"] = f"{design.file_name(var.loc.fid)}:{var.loc.line}"
            info["decl_file"] = var.loc.fid
            info["decl_line"] = var.loc.line
        enum = design.enum_of(var.dtype)
        if enum:
            info["enum"] = {str(k): v for k, v in sorted(enum.items())}
    return info


def _group_key(drv):
    if drv.stmt is None:
        return ("port", drv.inst.path if drv.inst else "", drv.loc.line if drv.loc else 0)
    return ("proc", drv.inst.path, drv.stmt.proc.id)


def driver_groups(design, drivers):
    """Drivers grouped by process instance, in a stable order."""
    groups = {}
    for drv in drivers:
        groups.setdefault(_group_key(drv), []).append(drv)
    out = []
    for key, drvs in groups.items():
        first = drvs[0]
        if first.stmt is None:
            label = f"port {first.text} in {first.inst.path}" if first.inst else "port"
            kind = "port"
            loc = first.loc
        else:
            proc = first.stmt.proc
            label = f"{design.proc_label(proc)} in {first.inst.path}"
            kind = proc.kind
            loc = proc.loc
        out.append({"label": label, "kind": kind, "drivers": drvs,
                    "file": loc.fid if loc else None, "line": loc.line if loc else None})
    out.sort(key=lambda g: (g["file"] or "", g["line"] or 0))
    return out


def driver_dict(design, drv):
    span = design.driver_lines(drv)
    return {"id": drv.id, "kind": drv.kind, "inst": drv.inst.path if drv.inst else "",
            "file": span[0] if span else None, "line": span[1] if span else None,
            "eline": span[2] if span else None, "where": design.driver_location(drv),
            "text": design.driver_text(drv), "targets": drv.targets, "sources": drv.sources,
            "conds": drv.conds, "clocks": drv.clocks,
            "proc": design.proc_label(drv.stmt.proc) if drv.stmt else "port connection"}


def trace(design, wave, name, time=None):
    """Drivers and loads of one net, with values at `time` when given."""
    net = design.nets.get(name)
    ev = Evaluator(design, wave) if wave is not None else None
    res = {"net": net_info(design, wave, name), "drivers": [], "loads": []}

    def val(n, before=False):
        if ev is None or time is None:
            return None
        return ev.show(n, ev.raw(n, time, before))

    if time is not None and wave is not None:
        sig = wave.find(name)
        if sig is not None:
            res["value"] = val(name)
            res["last_change"] = sig.trace.last_change(time)
    if net is None:
        return res
    for grp in driver_groups(design, net.drivers):
        drvs = grp["drivers"]
        ins = {}
        for d in drvs:
            for n in d.sources:
                ins.setdefault(n, "data")
            for n in d.conds:
                ins.setdefault(n, "condition")
            for n in d.clocks:
                ins[n] = "clock"
        res["drivers"].append({
            "label": grp["label"], "kind": grp["kind"], "file": grp["file"], "line": grp["line"],
            "statements": sorted((driver_dict(design, d) for d in drvs),
                                 key=lambda s: (s["file"] or "", s["line"] or 0)),
            "inputs": [{"net": n, "role": r, "value": val(n)} for n, r in ins.items()]})
    for grp in driver_groups(design, net.loads):
        drvs = grp["drivers"]
        outs = []
        for d in drvs:
            for t in d.targets:
                if t not in outs:
                    outs.append(t)
        lines = read_lines(design, drvs, name)
        res["loads"].append({"label": grp["label"], "kind": grp["kind"], "file": grp["file"],
                             "line": grp["line"], "lines": lines,
                             "outputs": [{"net": n, "value": val(n)} for n in outs],
                             "statements": [driver_dict(design, d) for d in drvs]})
    return res


def read_lines(design, drvs, name):
    """Source lines where the drivers' process (or port connection) reads
    `name` itself, not every line its decisions guard."""
    lines = set()
    seen = set()
    for d in drvs:
        if d.stmt is None:
            if d.loc:
                lines.add(d.loc.line)
            continue
        key = (d.stmt.proc.id, d.inst.path)
        if key in seen:
            continue
        seen.add(key)
        proc = d.stmt.proc
        for n in iter_nodes(proc.node):
            if n.get("type") in ("VARREF", "VARXREF") and n.get("access") != "WR":
                ref = design.make_ref(proc.module, n)
                if design.resolve(ref, d.inst) == name:
                    loc = parse_loc(n.get("loc"))
                    if loc:
                        lines.add(loc.line)
    return sorted(lines)


def cone(design, name, direction="in", depth=3, stop_at_flops=True):
    """Fan-in ('in') or fan-out ('out') cone: nets and the drivers between
    them, breadth first, up to `depth` levels."""
    seen = {name: 0}
    edges = []
    frontier = [name]
    for level in range(1, depth + 1):
        nxt = []
        for n in frontier:
            net = design.nets.get(n)
            if net is None:
                continue
            drvs = net.drivers if direction == "in" else net.loads
            for d in drvs:
                ends = (d.sources + d.conds + d.clocks) if direction == "in" else d.targets
                for m in ends:
                    edges.append((m, n, d.id) if direction == "in" else (n, m, d.id))
                    if m not in seen:
                        seen[m] = level
                        flop = d.kind in ("always_ff", "always_latch")
                        if not (stop_at_flops and flop and level > 1):
                            nxt.append(m)
        frontier = nxt
    return {"nets": seen, "edges": edges}


def explain(design, wave, ev, name, time, before=False):
    """One step of the cause chain: the change of `name` in effect at
    `time` (or just before it), the assignment that made it, the decisions
    on the way and the sources' values."""
    sig = wave.find(name)
    if sig is None:
        return {"net": name, "error": "not in the waveform"}
    t = sig.trace.prev_change(time) if before else sig.trace.last_change(time)
    if t is None:
        t = 0
    raw = sig.trace.at(t)
    step = {"net": name, "time": t, "value": ev.show(name, raw),
            "prev": ev.show(name, sig.trace.before(t)) if t else None, "causes": [],
            # the value the dump starts with; unknown: it has x or z bits
            "initial": sig.trace.before(t) is None,
            "unknown": any(ch in "xXzZ" for ch in (raw or "")),
            "driven": bool(design.nets.get(name) and design.nets[name].drivers)}
    te, causes = ev.causes(name, t)
    for c in causes:
        drv = c["driver"]
        inst = drv.inst
        sampled = c.get("sampled")
        at_names = [c["clock"]] if c.get("clock") else []
        cd = driver_dict(design, drv)
        cd.update({"how": c["how"], "sampled": sampled, "clock": c.get("clock"),
                   "value_ok": c.get("value_ok")})
        cd["decisions"] = [ev.decision_text(node, br, inst, t, sampled, at_names)
                           for node, br in c["decisions"]]
        srcs = []
        for n in dict.fromkeys(drv.sources + drv.conds):
            if n in at_names:
                continue
            s2 = wave.find(n)
            if s2 is None:
                srcs.append({"net": n, "value": None})
                continue
            if sampled:
                v = s2.trace.before(t)
                lc = s2.trace.prev_change(t)
                changed = False
            else:
                v = s2.trace.at(t)
                lc = s2.trace.last_change(t)
                changed = s2.trace.changed_at(t)
            srcs.append({"net": n, "value": ev.show(n, v), "last_change": lc,
                         "changed_here": changed,
                         "role": "data" if n in drv.sources else "condition"})
        if c.get("race"):
            # what the edge saw: flop outputs before it, the racing inputs
            # after it, the logic in between recomputed
            from .evaluate import Ctx
            rctx = Ctx(inst, t, "race", at_names)
            for s in srcs:
                sig = wave.find(s["net"])
                if sig is not None:
                    v, _w = ev._race_read(s["net"], rctx, sig.width)
                    s["value"] = ev.show(s["net"], format(v, f"0{sig.width}b")
                                         if v is not None else None)
                    s["seen_by_edge"] = True
            cd["race_inputs"] = []
            for n in c["race"]:
                s2 = wave.find(n)
                cd["race_inputs"].append({
                    "net": n, "value": ev.show(n, s2.trace.at(t)) if s2 else None,
                    "before": ev.show(n, s2.trace.before(t)) if s2 else None,
                    "last_change": t, "changed_here": True, "role": "race"})
        cd["sources_now"] = srcs
        step["causes"].append(cd)
    return step


def no_cause_note(step):
    """Why a step has no assignment: the value the run starts with, or none found."""
    if step.get("initial") and step.get("driven"):
        return ("the value the run starts with: no assignment had run yet"
                + (" (X: nothing has written it)" if step.get("unknown") else ""))
    return "no assignment found (top-level input, or not in the netlist)"


def why(design, wave, name, time, depth=6):
    """Cause chain of the value of `name` at `time`, following at each step
    the source that changed last (the trigger of a combinational change,
    the most recently changed input sampled by a clock edge)."""
    ev = Evaluator(design, wave)
    chain = []
    seen = set()
    before = False
    for _ in range(depth):
        step = explain(design, wave, ev, name, time, before)
        chain.append(step)
        key = (name, step.get("time"))
        if "error" in step or key in seen or not step["causes"]:
            break
        seen.add(key)
        cause = step["causes"][0]
        if cause.get("race_inputs"):
            # follow the input that changed in the same time step as the edge
            name, time, before = cause["race_inputs"][0]["net"], step["time"], False
            continue
        srcs = [s for s in cause["sources_now"] if s.get("last_change") is not None]
        if not srcs:
            break
        if cause["sampled"]:
            nxt = max(srcs, key=lambda s: (s["last_change"], s["role"] == "data"))
            name, time, before = nxt["net"], step["time"], True
        else:
            trig = [s for s in srcs if s["changed_here"]]
            if not trig:
                break
            trig.sort(key=lambda s: s["role"] != "data")
            name, time, before = trig[0]["net"], step["time"], False
    return chain


def src2wave(design, fid_or_name, line):
    """Nets referenced on a source line, for every instance of the module
    that owns the line."""
    fid = fid_or_name if fid_or_name in design.files else None
    if fid is None:
        for k, info in design.files.items():
            fn = info.get("filename", "")
            rp = info.get("realpath", "")
            if fn.endswith(fid_or_name) or rp.endswith(fid_or_name) or \
                    fid_or_name.endswith(fn.lstrip("./")):
                fid = k
                break
    if fid is None:
        raise KeyError(f"no source file {fid_or_name!r} in the design")
    text = design.line_text(fid, line)
    words = set(IDENT.findall(re.sub(r"//.*", "", text)))
    out = []
    for inst in design.instances.values():
        mod = inst.module
        if mod.loc is None or mod.loc.fid != fid:
            # a module can also own lines of an included file; check spans
            if not _module_has_line(design, mod, fid, line):
                continue
        names = []
        for w in sorted(words):
            if w in mod.vars and mod.vars[w].vartype not in ("IFACEREF",):
                names.append(f"{inst.path}.{w}")
            elif w in [c.name for c in mod.cells]:
                continue
        # hierarchical references (vif.mode_i)
        for m in re.finditer(r"([A-Za-z_]\w*)\.([A-Za-z_]\w*)", text):
            cand = f"{inst.path}.{m.group(1)}.{m.group(2)}"
            if cand in design.nets and cand not in names:
                names.append(cand)
        if names:
            out.append({"instance": inst.path, "nets": names})
    return {"file": design.file_name(fid), "line": line, "text": text.strip(), "hits": out}


def _module_has_line(design, mod, fid, line):
    for proc in mod.procs:
        if proc.loc and proc.loc.fid == fid:
            for st in proc.stmts:
                if st.lines and st.lines[0] == fid and st.lines[1] <= line <= st.lines[2]:
                    return True
    for v in mod.vars.values():
        if v.loc and v.loc.fid == fid and v.loc.line == line:
            return True
    return False


def wave2src(design, name):
    """Where a net is declared, written and read."""
    net = design.nets.get(name)
    if net is None:
        raise KeyError(name)
    info = net_info(design, None, name)
    writes = [driver_dict(design, d) for d in net.drivers]
    reads = [driver_dict(design, d) for d in net.loads]
    return {"net": info, "writes": writes, "reads": reads}


# -- source sites for the GTKWave session (t key, Driver / Load menu) --------
def _proc_reads(design, proc, inst, cache):
    """{net: {(fid, line)}} of the reads in one process of one instance."""
    key = (proc.id, inst.path)
    hit = cache.get(key)
    if hit is None:
        hit = {}
        for n in iter_nodes(proc.node):
            if n.get("type") in ("VARREF", "VARXREF") and n.get("access") != "WR":
                net = design.resolve(design.make_ref(proc.module, n), inst)
                loc = parse_loc(n.get("loc"))
                if net and loc:
                    hit.setdefault(net, set()).add((loc.fid, loc.line))
        cache[key] = hit
    return hit


def source_site(design, name, loads=False, cache=None):
    """Where a net is written (or, with loads, read): the first site in source
    order as (fid, line, instance path, [the other lines of that file and
    instance]), or None. `cache` speeds up many calls (one dict for all)."""
    net = design.nets.get(name)
    if net is None:
        return None
    sites = set()
    if loads:
        cache = {} if cache is None else cache
        for d in net.loads:
            if d.stmt is None:
                if d.loc:
                    sites.add((d.loc.fid, d.loc.line, d.inst.path if d.inst else ""))
                continue
            for fid, line in _proc_reads(design, d.stmt.proc, d.inst, cache).get(name, ()):
                sites.add((fid, line, d.inst.path))
    else:
        for d in net.drivers:
            span = design.driver_lines(d)
            if span:
                sites.add((span[0], span[1], d.inst.path if d.inst else ""))
    sites = sorted(s for s in sites if s[0] and s[1])
    if not sites:
        return None
    user = [s for s in sites if design.user_file(s[0])]
    fid, line, inst = (user or sites)[0]
    others = sorted({ln for f, ln, i in sites if f == fid and i == inst and ln != line})
    return fid, line, inst, others


def _tail(net, ref):
    scope = ref.rsplit(".", 1)[0] + "."
    return net[len(scope):] if net.startswith(scope) else net


def driver_at(design, wave, name, time=None, loads=False):
    """What the GTKWave session shows for the t key and the Driver / Load
    items: a source location (file path, line, the instance whose signals its
    names are), lines to mark, a note, and the signals to add to the waves.

    Driver with a time and a waveform: the assignment that set the value in
    effect at `time`, its decisions and its sources (explain()). Without a
    time: the net's first driver statement and all its inputs. Load: where
    the net is read and the signals those statements write."""
    res = {"target": name, "time": time, "file": "", "line": 0, "scope": "",
           "note": "", "lines": [], "signals": []}
    net = design.nets.get(name)
    fmt = (lambda t: wave.format_time(t)) if wave is not None else str

    def place(site):
        fid, line, inst, others = site
        res.update(file=design.file_path(fid), line=line, scope=inst, lines=others)

    if loads:
        outs = []
        for d in (net.loads if net else []):
            for t in d.targets:
                if t != name and t not in outs:
                    outs.append(t)
        res["signals"] = outs
        site = source_site(design, name, loads=True)
        if site is None:
            res["note"] = f"{name}: nothing in the netlist reads it"
            return res
        place(site)
        blocks = driver_groups(design, net.loads)
        res["note"] = (f"{_tail(name, name)} is read by {len(blocks)} block(s); they write: "
                       + (", ".join(_tail(o, name) for o in outs[:24]) or "(nothing)")
                       + (" ..." if len(outs) > 24 else ""))
        return res

    step = None
    if time is not None and wave is not None and wave.find(name) is not None:
        ev = Evaluator(design, wave)
        step = explain(design, wave, ev, name, time)
        if "error" not in step and step["causes"]:
            c = step["causes"][0]
            res.update(file=design.file_path(c["file"]) if c["file"] else "", line=c["line"] or 0,
                       scope=c["inst"])
            fname = design.file_name(c["file"]) if c["file"] else ""
            lines = []
            if c.get("eline") and c["line"] and c["eline"] > c["line"]:
                lines += range(c["line"] + 1, c["eline"] + 1)
            notes = []
            prev = f" (was {step['prev']})" if step.get("prev") is not None else ""
            edge = f", on the {_tail(c['clock'], name)} edge" if c.get("clock") else ""
            notes.append(f"{_tail(name, name)} = {step['value']}{prev}, set at "
                         f"{fmt(step['time'])} by {c['proc']}{edge}")
            notes.append(f"{c['where']}: {c['text']}")
            for dec in c["decisions"]:
                if dec.get("file") == fname:
                    lines += [x for x in (dec.get("line"), dec.get("branch_line")) if x]
                vals = ", ".join(f"{_tail(n, name)}={v}" for n, v in dec["values"])
                notes.append(f"  decision line {dec['line']}: {dec['text']}  [{vals}]")
            srcs = [s for s in c["sources_now"]]
            if srcs:
                label = "inputs before the edge" if c.get("sampled") else "inputs"
                notes.append(f"  {label}: " + ", ".join(
                    f"{_tail(s['net'], name)}={s['value']}" + (" *" if s.get("changed_here") else "")
                    for s in srcs if s.get("value") is not None)
                    + ("  (* changed at this time)" if any(s.get("changed_here") for s in srcs)
                       else ""))
            if c.get("race_inputs"):
                notes.append("  RACE: changed in the same time step as the edge: " + ", ".join(
                    f"{_tail(r['net'], name)} {r['before']}->{r['value']}"
                    for r in c["race_inputs"]))
            if len(step["causes"]) > 1:
                notes.append(f"  (one of {len(step['causes'])} candidate assignments)")
            res["note"] = "\n".join(notes)
            res["lines"] = sorted(set(x for x in lines if x != res["line"]))
            res["signals"] = list(dict.fromkeys(s["net"] for s in srcs if s["net"] != name))
            return res

    # no time, not in the waveform, or no assignment found at that time
    ins = []
    for d in (net.drivers if net else []):
        for n in d.sources + d.conds:
            if n != name and n not in ins:
                ins.append(n)
    res["signals"] = ins
    site = source_site(design, name)
    if site is None:
        res["note"] = f"{name}: no driver in the netlist (a top-level input, or written outside it)"
        return res
    place(site)
    count = len(net.drivers)
    why_not = f" (no assignment found at {fmt(time)})" if time is not None else ""
    if step and "error" not in step and step.get("initial") and step.get("driven"):
        why_not = f" (at {fmt(time)}, {no_cause_note(step)})"
    res["note"] = (f"{_tail(name, name)}: {count} driver statement(s)" + why_not
                   + "; inputs: " + (", ".join(_tail(n, name) for n in ins[:24]) or "(none)")
                   + (" ..." if len(ins) > 24 else ""))
    return res
