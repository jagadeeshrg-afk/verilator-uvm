"""UVM debug data captured by the simulator (verilator --uvm-debug).

A uvm_pkg instrumented with nodist/ovs_uvm_instrument and built with
--uvm-debug writes one JSON object per line (+OVS_UVM_DEBUG_FILE, default
ovs_uvm_debug.jsonl), each with "k", the record kind, and "t", the time in ns:

  factory     fovr (override calls and their outcome), fcreate (every
              creation with the chain of overrides that produced it), fstate
              (the final override tables with use counts), ftypes, fconflict
              (replaced, kept, duplicate, identical, late, shadowed, unused,
              chain and loop findings)
  topology    comp (the component tree at end_of_elaboration, with ports and
              their connections), phase, obj (objections), cstate (counters)
  sequences   seq (start/end and parent: the sequence tree), item (request,
              grant, send, done), arb (requests, grants and arbitration
              decisions with the waiting queue), lock (lock/grab requests,
              grants and releases)
  resources   cfg (config_db set/get), rsrc (the resource pool and who read
              or wrote each resource), lookup (every resource lookup)
  traffic     msg (report messages), write (analysis port writes)

UvmDebug reads the file, or the same records from the unified database
(vdb.py), and builds the views: factory report and replacement trace,
component tree, sequence tree with items, arbitration, locks, resource
database with lookup trace, and transaction streams for the waveform.
"""

import json
import os
import re

PHASE_START = ("UVM_PHASE_STARTED", "UVM_PHASE_EXECUTING")
PHASE_END = ("UVM_PHASE_ENDED", "UVM_PHASE_DONE")
VFIELD = re.compile(r",?\s*__V\w+:'\{[^{}]*\}")


def clean_val(s):
    """Values printed with %p: drop Verilator's internal members (__Vrandmode...)."""
    return VFIELD.sub("", s) if s and "__V" in s else s


class UvmDebug:
    def __init__(self, path=None, records=None):
        self.path = path
        self.header = {}
        self.end = None
        self.all = []  # every record but header and end, in file (time) order
        self.rec = {}  # kind -> records
        self.bad = 0  # unreadable lines (a run cut short leaves a partial last line)
        if path is not None:
            records = self._read(path)
        for r in records or []:
            self._add(r)
        self._cache = {}

    def _read(self, path):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    self.bad += 1

    def _add(self, r):
        k = r.get("k")
        if k == "header":
            self.header = r
        elif k == "end":
            self.end = r
        else:
            if "val" in r:
                r["val"] = clean_val(r["val"])
            self.all.append(r)
            self.rec.setdefault(k, []).append(r)

    def source_files(self, bases, max_size=1000000):
        """Testbench files that report messages came from, found relative to
        bases or their parents (messages carry the paths the simulator was
        given).  Large files such as the UVM package itself are left out."""
        out, seen = [], set()
        dirs = []
        for b in bases:
            for _ in range(4):
                if b and b not in dirs:
                    dirs.append(b)
                b = os.path.dirname(b)
        for m in self.get("msg"):
            f = m.get("file")
            if not f or f in seen:
                continue
            seen.add(f)
            for c in ([f] if os.path.isabs(f) else [os.path.join(d, f) for d in dirs]):
                if os.path.isfile(c):
                    if os.path.getsize(c) <= max_size:
                        out.append(os.path.normpath(c))
                    break
        return out

    def get(self, kind):
        return self.rec.get(kind, [])

    @property
    def complete(self):
        """False when the run stopped before post_run_test (no final dumps)."""
        return self.end is not None

    def counts(self):
        return {k: len(v) for k, v in sorted(self.rec.items())}

    def last_time(self):
        return max((r.get("t", 0.0) for r in self.all), default=0.0)

    def _memo(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    # -- factory ------------------------------------------------------------
    def factory(self):
        """Override calls with their final use counts, creations grouped by
        requested type, the findings and the registered types."""
        used = {(s["kind"], s["orig"], s["ovrd"], s["path"]): s["used"] for s in self.get("fstate")}
        overrides = []
        for o in self.get("fovr"):
            x = dict(o)
            x["used"] = used.get((o["kind"], o["orig"], o["ovrd"], o["path"]))
            overrides.append(x)
        groups = {}
        for c in self.get("fcreate"):
            g = groups.setdefault(c["req"], {"req": c["req"], "what": c["what"], "by": c["by"],
                                             "count": 0, "results": {}, "first": c["t"],
                                             "paths": [], "chains": []})
            g["count"] += 1
            g["results"][c["res"]] = g["results"].get(c["res"], 0) + 1
            if len(g["paths"]) < 20:
                g["paths"].append(c["path"])
            ch = chain_text(c)
            if ch and ch not in g["chains"]:
                g["chains"].append(ch)
        types = self.get("ftypes")
        return {"overrides": overrides, "state": self.get("fstate"),
                "creates": sorted(groups.values(), key=lambda g: (g["first"], g["req"])),
                "conflicts": self.get("fconflict"),
                "types": types[-1]["names"] if types else []}

    def replacement_trace(self, name):
        """Creations where NAME was requested, produced, part of the override
        chain, or the path: what was asked for, which overrides applied, in
        order, and what was made."""
        out = []
        for c in self.get("fcreate"):
            hit = name in (c["req"], c["res"]) or c["path"] == name or \
                c["path"].endswith("." + name) or any(name in (x["orig"], x["ovrd"])
                                                       for x in c["chain"])
            if hit:
                out.append(c)
        return out

    # -- topology -----------------------------------------------------------
    def topology(self):
        def build():
            nodes = {}
            for c in self.get("comp"):
                n = dict(c)
                n["children"] = []
                nodes[c["path"]] = n
            roots = []
            for n in nodes.values():
                p = nodes.get(n["parent"])
                (p["children"] if p else roots).append(n["path"])
            for s in self.get("cstate"):
                if s["path"] in nodes:
                    nodes[s["path"]]["counts"] = s["counts"]
            conns = [[n["path"], to] for n in nodes.values() for to in n.get("conn", [])]
            return {"roots": roots, "nodes": nodes, "connections": conns}
        return self._memo("topology", build)

    def drivers_of_sequencers(self):
        """sequencer path -> driver paths, from seq_item_port connections."""
        out = {}
        for n in self.topology()["nodes"].values():
            if n["cat"] != "port" or n["name"] != "seq_item_port":
                continue
            for to in n.get("conn", []):
                if to.endswith(".seq_item_export"):
                    out.setdefault(to[:-len(".seq_item_export")], []).append(n["parent"])
        return out

    def phases(self):
        out = {}
        for r in self.get("phase"):
            key = (r["domain"], r["phase"])
            p = out.setdefault(key, {"phase": r["phase"], "domain": r["domain"], "start": None,
                                     "end": None, "states": []})
            p["states"].append([r["t"], r["state"].replace("UVM_PHASE_", "").lower()])
            if r["state"] in PHASE_START and p["start"] is None:
                p["start"] = r["t"]
            if r["state"] in PHASE_END:
                p["end"] = r["t"]
        return sorted(out.values(), key=lambda p: (p["start"] if p["start"] is not None
                                                   else float("inf")))

    def objections(self):
        per = {}
        for r in self.get("obj"):
            key = (r["comp"], r["objection"])
            o = per.setdefault(key, {"comp": r["comp"], "objection": r["objection"],
                                     "raised": 0, "dropped": 0, "first": r["t"], "last": r["t"],
                                     "events": []})
            o["raised" if r["op"] == "raise" else "dropped"] += r["count"]
            o["last"] = r["t"]
            if len(o["events"]) < 200:
                o["events"].append([r["t"], r["op"], r["count"], r["total"], r["desc"]])
        return list(per.values())

    # -- sequences, items, arbitration, locks -------------------------------
    def sequence_tree(self):
        """(sequences, items).  A sequence object started again gets a new
        node; an item object sent again gets a new item.  Each sequence has
        its parent's index, its children's and its item count."""
        def build():
            seqs, items = [], []
            open_seq, open_item = {}, {}
            # driver messages belong to the items their sequencer has handed out
            # (between the item's send and done records, in record order)
            drv_sqr, inflight = {}, {}
            for sqr, drivers in self.drivers_of_sequencers().items():
                for d in drivers:
                    drv_sqr.setdefault(d, []).append(sqr)
            for r in self.all:
                k = r["k"]
                if k == "msg":
                    for sqr in drv_sqr.get(r["comp"], ()):
                        for idx in inflight.get(sqr, ()):
                            if len(items[idx]["msgs"]) < 8:
                                items[idx]["msgs"].append(r)
                elif k == "seq":
                    if r["op"] == "start":
                        st = open_seq.get(r["parent"])
                        parent = st[-1] if st else None
                        n = {"k": len(seqs), "id": r["id"], "name": r["name"], "type": r["type"],
                             "sqr": r["sqr"], "prio": r["prio"], "start": r["t"], "end": None,
                             "state": None, "parent": parent, "children": [], "items": 0}
                        seqs.append(n)
                        open_seq.setdefault(r["id"], []).append(n["k"])
                        if parent is not None:
                            seqs[parent]["children"].append(n["k"])
                    else:
                        st = open_seq.get(r["id"])
                        if st:
                            n = seqs[st.pop()]
                            n["end"] = r["t"]
                            n["state"] = r.get("state")
                elif k == "item":
                    op, key = r["op"], (r["seq"], r["id"])
                    if op == "request" or key not in open_item:
                        st = open_seq.get(r["seq"])
                        it = {"k": len(items), "id": r["id"], "tid": r["tid"],
                              "seq": st[-1] if st else None, "sqr": r["sqr"],
                              "type": r.get("type", ""), "val": "", "request": None,
                              "grant": None, "send": None, "done": None, "msgs": []}
                        items.append(it)
                        open_item[key] = it["k"]
                        if st:
                            seqs[st[-1]]["items"] += 1
                    it = items[open_item[key]]
                    if op in ("request", "grant", "send", "done"):
                        it[op] = r["t"]
                    if r.get("type"):
                        it["type"] = r["type"]
                    if "val" in r:
                        it["val"] = r["val"]
                    if op == "send":
                        inflight.setdefault(r["sqr"], []).append(it["k"])
                    if op == "done":
                        del open_item[key]
                        q = inflight.get(r["sqr"], [])
                        if it["k"] in q:
                            q.remove(it["k"])
            return seqs, items
        return self._memo("seqtree", build)

    def seq_names(self):
        return {r["id"]: r["name"] for r in self.get("seq") if r["op"] == "start"}

    def arbitration(self):
        """Per sequencer: mode, request/grant counts, the decisions with the
        waiting queue, and how long requests waited for a grant."""
        per, pending = {}, {}
        for r in self.get("arb"):
            a = per.setdefault(r["sqr"], {"sqr": r["sqr"], "mode": None, "requests": 0,
                                          "grants": 0, "selects": [], "max_waiting": 0,
                                          "wait_total": 0.0, "wait_max": 0.0})
            if r["op"] == "req":
                a["requests"] += 1
                pending[(r["sqr"], r["rid"])] = r
            elif r["op"] == "grant":
                a["grants"] += 1
                q = pending.pop((r["sqr"], r["rid"]), None)
                if q is not None:
                    w = r["t"] - q["t"]
                    a["wait_total"] += w
                    a["wait_max"] = max(a["wait_max"], w)
            elif r["op"] == "select":
                a["mode"] = r["mode"]
                a["selects"].append(r)
                a["max_waiting"] = max(a["max_waiting"], len(r["wait"]))
        return list(per.values())

    def locks(self):
        out, open_ = [], {}
        for r in self.get("lock"):
            key, op = (r["sqr"], r["seq"]), r["op"]
            if op in ("lock_request", "grab_request"):
                x = {"sqr": r["sqr"], "seq": r["seq"], "kind": op.split("_")[0],
                     "request": r["t"], "granted": None, "released": None, "how": None}
                out.append(x)
                open_[key] = x
            elif op in ("lock_granted", "grab_granted"):
                x = open_.get(key)
                if x is None:
                    x = {"sqr": r["sqr"], "seq": r["seq"], "kind": op.split("_")[0],
                         "request": None, "granted": None, "released": None, "how": None}
                    out.append(x)
                    open_[key] = x
                x["granted"] = r["t"]
            elif op in ("release", "release_at_end"):
                x = open_.pop(key, None)
                if x is not None:
                    x["released"] = r["t"]
                    x["how"] = op
        return out

    # -- configuration and resource databases -------------------------------
    def resources(self):
        return {"config": self.get("cfg"), "pool": self.get("rsrc"),
                "lookups": self.get("lookup")}

    def lookup_trace(self, name):
        """Every config_db set/get and resource lookup of a field or resource
        name, in time order: where values came from and who read them."""
        rows = [dict(r, src="config_db") for r in self.get("cfg") if r["field"] == name]
        rows += [dict(r, src="lookup") for r in self.get("lookup") if r["name"] == name]
        return sorted(rows, key=lambda r: r["t"])

    # -- summary ------------------------------------------------------------
    def summary(self):
        seqs, items = self.sequence_tree()
        f = self.factory()
        msgs = {}
        for m in self.get("msg"):
            msgs[m["sev"]] = msgs.get(m["sev"], 0) + 1
        return {"file": self.path, "uvm": self.header.get("uvm"), "complete": self.complete,
                "end": self.end.get("why") if self.end else None, "records": len(self.all),
                "unreadable": self.bad, "last_time_ns": self.last_time(),
                "components": len(self.get("comp")), "overrides": len(f["overrides"]),
                "creations": len(self.get("fcreate")), "conflicts": len(f["conflicts"]),
                "sequences": len(seqs), "items": len(items), "locks": len(self.locks()),
                "config": len(self.get("cfg")), "resources": len(self.get("rsrc")),
                "lookups": len(self.get("lookup")), "messages": msgs,
                "writes": len(self.get("write"))}

    # -- viewer -------------------------------------------------------------
    def streams(self, conv, end, where=None, fid_of=None, limit=200000):
        """Transaction streams in waveform units: conv(t_ns) -> wave time,
        end: the waveform's end.  where(type_name) gives [file id, line] of a
        class; fid_of(file) the file id of a message's source file.  Items
        carry the driver messages reported while they were in flight."""
        where = where or (lambda _n: None)
        fid_of = fid_of or (lambda _f: None)
        seqs, items = self.sequence_tree()
        drivers = self.drivers_of_sequencers()
        out = []

        def t_or(t, dflt):
            return conv(t) if t is not None else dflt

        by_sqr = {}
        for it in items:
            by_sqr.setdefault(it["sqr"], []).append(it)
        for sqr, its in by_sqr.items():
            rows = []
            drv = drivers.get(sqr, [])
            for it in its[:limit]:
                t0 = t_or(it["grant"] if it["grant"] is not None else it["request"], 0)
                t1 = t_or(it["done"], end)
                seq = seqs[it["seq"]] if it["seq"] is not None else None
                related = [[conv(m["t"]), m["file"], m["line"], m["msg"][:200], fid_of(m["file"])]
                           for m in it["msgs"]]
                attrs = {"type": it["type"], "val": it["val"],
                         "tid": it["tid"] if it["tid"] >= 0 else None,
                         "sequence": seq["name"] if seq else "",
                         "sequence_type": seq["type"] if seq else "",
                         "request": t_or(it["request"], None), "grant": t_or(it["grant"], None),
                         "send": t_or(it["send"], None), "done": t_or(it["done"], None),
                         "driver": ", ".join(drv), "src": where(it["type"]),
                         "seqsrc": where(seq["type"]) if seq else None, "msgs": related}
                label = it["type"] + (" " + it["val"] if it["val"] else "")
                rows.append([t0, max(t0, t1), label[:120], attrs])
            rows.sort(key=lambda r: r[0])  # by grant: the viewer searches by start time
            out.append({"name": f"items {sqr}", "kind": "uvm-items", "signals": [], "items": rows,
                        "sqr": sqr})
        # sequences: one lane per level of nesting that overlaps
        by_sqr = {}
        for s in seqs:
            by_sqr.setdefault(s["sqr"] or "(no sequencer)", []).append(s)
        for sqr, ss in by_sqr.items():
            lanes = []
            for s in sorted(ss, key=lambda s: (s["start"], -(s["end"] or 1e30))):
                t0, t1 = conv(s["start"]), t_or(s["end"], end)
                parent = seqs[s["parent"]]["name"] if s["parent"] is not None else ""
                row = [t0, max(t0, t1), f"{s['name'].rsplit('.', 1)[-1]} ({s['type']})",
                       {"type": s["type"], "name": s["name"], "prio": s["prio"],
                        "state": s["state"], "items": s["items"], "parent": parent,
                        "src": where(s["type"])}]
                for lane in lanes:
                    if lane[-1][1] <= t0:
                        lane.append(row)
                        break
                else:
                    lanes.append([row])
            for k, lane in enumerate(lanes):
                out.append({"name": f"sequences {sqr}" + (f" #{k + 1}" if k else ""),
                            "kind": "uvm-seq", "signals": [], "items": lane, "sqr": sqr})
        names = self.seq_names()
        by_sqr = {}
        for x in self.locks():
            if x["granted"] is None:
                continue
            t0, t1 = conv(x["granted"]), t_or(x["released"], end)
            who = names.get(x["seq"], str(x["seq"]))
            by_sqr.setdefault(x["sqr"], []).append(
                [t0, max(t0, t1), f"{x['kind']} {who.rsplit('.', 1)[-1]}",
                 {"sequence": who, "kind": x["kind"], "request": t_or(x["request"], None),
                  "released": t_or(x["released"], None), "how": x["how"]}])
        for sqr, rows in by_sqr.items():
            out.append({"name": f"locks {sqr}", "kind": "uvm-lock", "signals": [],
                        "items": sorted(rows, key=lambda r: r[0]), "sqr": sqr})
        comps = self.topology()["nodes"]
        by_port = {}
        for w in self.get("write"):
            rows = by_port.setdefault(w["port"], [])
            if len(rows) < limit:
                t = conv(w["t"])
                owner = comps.get(w["port"], {}).get("parent", "")
                rows.append([t, t, w["val"][:120], {"type": w["type"], "val": w["val"],
                                                    "port": w["port"],
                                                    "src": where(comps.get(owner, {}).get("type",
                                                                                          ""))}])
        for port, rows in by_port.items():
            out.append({"name": f"writes {port}", "kind": "uvm-write", "signals": [],
                        "items": rows})
        lanes = []
        for p in self.phases():
            if p["start"] is None:
                continue
            t0, t1 = conv(p["start"]), t_or(p["end"], end)
            row = [t0, max(t0, t1), p["phase"], {"domain": p["domain"]}]
            for lane in lanes:
                if lane[-1][1] <= t0:
                    lane.append(row)
                    break
            else:
                lanes.append([row])
        for k, lane in enumerate(lanes):
            out.append({"name": "phases" + (f" #{k + 1}" if k else ""), "kind": "uvm-phase",
                        "signals": [], "items": lane})
        return out

    def viewer_data(self, conv, where=None, fid_of=None, cap=100000):
        """The page's D.uvmdbg: every view, times in waveform units."""
        where = where or (lambda _n: None)
        fid_of = fid_of or (lambda _f: None)

        def c(t):
            return conv(t) if t is not None else None

        f = self.factory()
        for o in f["overrides"]:
            o["t"] = c(o["t"])
            if "late" in o:
                o["late"] = dict(o["late"], first=c(o["late"]["first"]))
            o["src"] = where(o["ovrd"])
        for g in f["creates"]:
            g["first"] = c(g["first"])
            g["src"] = where(next(iter(g["results"]), ""))
        topo = self.topology()
        nodes = {}
        for p, n in topo["nodes"].items():
            nodes[p] = {k: n.get(k) for k in ("name", "type", "cat", "parent", "children", "conn",
                                              "arb", "active", "counts")}
            nodes[p]["src"] = where(n["type"])
        seqs, _items = self.sequence_tree()
        sq = [{"name": s["name"], "type": s["type"], "sqr": s["sqr"], "prio": s["prio"],
               "start": c(s["start"]), "end": c(s["end"]), "state": s["state"],
               "parent": s["parent"], "children": s["children"], "items": s["items"],
               "src": where(s["type"])} for s in seqs[:cap]]
        names = self.seq_names()
        arb = []
        for a in self.arbitration():
            a = dict(a, wait_total=c(a["wait_total"]), wait_max=c(a["wait_max"]))
            a["selects"] = [{"t": c(r["t"]), "seq": names.get(r["seq"], str(r["seq"])),
                             "prio": r["prio"],
                             "wait": [[names.get(w["seq"], str(w["seq"])), w["prio"], w["lock"],
                                       w["blocked"]] for w in r["wait"]]}
                            for r in a["selects"][:cap]]
            arb.append(a)
        locks = [dict(x, seq=names.get(x["seq"], str(x["seq"])), request=c(x["request"]),
                      granted=c(x["granted"]), released=c(x["released"])) for x in self.locks()]
        res = self.resources()
        msgs = [[c(m["t"]), m["sev"], m["id"], m["comp"], m["file"], m["line"], m["msg"],
                 fid_of(m["file"])] for m in self.get("msg")[:cap]]
        return {"summary": self.summary(), "counts": self.counts(), "factory": f,
                "topology": {"roots": topo["roots"], "nodes": nodes,
                             "connections": topo["connections"]},
                "phases": [dict(p, start=c(p["start"]), end=c(p["end"]),
                                states=[[c(t), s] for t, s in p["states"]]) for p in self.phases()],
                "objections": [dict(o, first=c(o["first"]), last=c(o["last"]),
                                    events=[[c(e[0])] + e[1:] for e in o["events"]])
                               for o in self.objections()],
                "seqs": sq, "arb": arb, "locks": locks,
                "config": [dict(r, t=c(r["t"])) for r in res["config"][:cap]],
                "pool": res["pool"][:cap],
                "lookups": [dict(r, t=c(r["t"])) for r in res["lookups"][:cap]],
                "msgs": msgs, "drivers": self.drivers_of_sequencers()}


def chain_text(c):
    """'pkt -> big_pkt -> huge_pkt' (type) or with '@path' for instance overrides."""
    if not c.get("chain"):
        return ""
    parts = [c["req"]]
    for x in c["chain"]:
        parts.append(x["ovrd"] + (f" @{x['path']}" if x["kind"] == "inst" else ""))
    return " -> ".join(parts)


# -- text report (ods.py uvm-debug) ------------------------------------------
def _t(t):
    return "-" if t is None else f"{t:g}ns"


def report(dbg, view, name=None, out=print):
    if view == "summary":
        s = dbg.summary()
        for k, v in s.items():
            out(f"{k:<14} {v}")
        return
    if view == "factory":
        f = dbg.factory()
        out(f"Overrides ({len(f['overrides'])}):")
        for o in f["overrides"]:
            where = f" at {o['path']}" if o["kind"] == "inst" else ""
            late = f"  LATE (first created {_t(o['late']['first'])} at {o['late']['path']})" \
                if "late" in o else ""
            used = "" if o["used"] is None else f", used {o['used']}x"
            out(f"  {_t(o['t']):>10} {o['kind']:<4} {o['orig']} -> {o['ovrd']}{where}: "
                f"{o['outcome']}{used}{late}")
        out(f"\nCreations by requested type ({len(f['creates'])}):")
        for g in f["creates"]:
            res = ", ".join(f"{k} x{v}" for k, v in g["results"].items())
            out(f"  {g['req']:<24} {g['count']:>5}x -> {res}")
            for ch in g["chains"]:
                out(f"      via {ch}")
        out(f"\nFindings ({len(f['conflicts'])}):")
        for c in f["conflicts"]:
            out(f"  {c['what']:<10} {c['detail']}")
        return
    if view == "trace":
        rows = dbg.replacement_trace(name or "")
        out(f"{len(rows)} creations involve {name}:")
        for c in rows:
            out(f"  {_t(c['t']):>10} {c['path'] or '(no path)'}: asked for {c['req']}, made "
                f"{c['res']}" + (f"  [{chain_text(c)}]" if c["chain"] else "  [no override]"))
        return
    if view == "topology":
        topo = dbg.topology()

        def walk(p, depth):
            n = topo["nodes"][p]
            extra = "".join(f" {k}={n[k]}" for k in ("arb", "active") if n.get(k))
            conn = f" -> {', '.join(n['conn'])}" if n.get("conn") else ""
            out(f"{'  ' * depth}{n['name']} ({n['type']}, {n['cat']}){extra}{conn}")
            for ch in n["children"]:
                walk(ch, depth + 1)
        for r in topo["roots"]:
            walk(r, 0)
        return
    if view == "sequences":
        seqs, items = dbg.sequence_tree()

        def walk(k, depth):
            s = seqs[k]
            out(f"{'  ' * depth}{s['name']} ({s['type']}) on {s['sqr'] or '-'} prio {s['prio']}: "
                f"{_t(s['start'])} .. {_t(s['end'])}, {s['items']} items, {s['state'] or 'running'}")
            for ch in s["children"]:
                walk(ch, depth + 1)
        for s in seqs:
            if s["parent"] is None:
                walk(s["k"], 0)
        out(f"{len(items)} items")
        return
    if view == "items":
        seqs, items = dbg.sequence_tree()
        for it in items:
            seq = seqs[it["seq"]]["name"] if it["seq"] is not None else "-"
            out(f"  {_t(it['grant'])} .. {_t(it['done'])} {it['type']} tid {it['tid']} from {seq}: "
                f"{it['val']}")
        return
    if view == "arbitration":
        names = dbg.seq_names()
        for a in dbg.arbitration():
            avg = a["wait_total"] / a["grants"] if a["grants"] else 0
            out(f"{a['sqr']}: {a['mode']}, {a['requests']} requests, {a['grants']} grants, "
                f"{len(a['selects'])} decisions, up to {a['max_waiting']} waiting, "
                f"wait avg {avg:g}ns max {a['wait_max']:g}ns")
            for r in a["selects"]:
                if len(r["wait"]) > 1:
                    q = ", ".join(f"{names.get(w['seq'], w['seq'])}(prio {w['prio']}"
                                  + (", lock" if w["lock"] else "")
                                  + (", blocked" if w["blocked"] else "") + ")" for w in r["wait"])
                    out(f"  {_t(r['t'])}: chose {names.get(r['seq'], r['seq'])} from {q}")
        return
    if view == "locks":
        names = dbg.seq_names()
        for x in dbg.locks():
            out(f"  {x['sqr']}: {x['kind']} by {names.get(x['seq'], x['seq'])}: requested "
                f"{_t(x['request'])}, granted {_t(x['granted'])}, released {_t(x['released'])}"
                + (" (at the end of the sequence)" if x["how"] == "release_at_end" else ""))
        return
    if view == "config":
        for r in dbg.get("cfg"):
            val = f" = {r['val']} ({r['type']}) from {r['rscope']}" if r["ok"] else " -- not found"
            out(f"  {_t(r['t']):>10} {r['op']:<3} {r['cntxt'] or '(null)'} {r['scope']}.{r['field']}"
                f"{val}")
        return
    if view == "resources":
        for r in dbg.get("rsrc"):
            acc = ", ".join(f"{a['who']} r{a['r']}/w{a['w']}" for a in r["access"])
            out(f"  {r['name'] or '(anonymous)'} [{r['scope']}] {r['type']} = {r['val']}"
                f" (precedence {r['prec']}{', read-only' if r['ro'] else ''})"
                + (f"; accessed by {acc}" if acc else ""))
        return
    if view == "lookups":
        rows = dbg.lookup_trace(name) if name else [dict(r, src="lookup")
                                                    for r in dbg.get("lookup")]
        for r in rows:
            if r["src"] == "config_db":
                val = f" = {r['val']}" if r.get("ok") and "val" in r else ""
                out(f"  {_t(r['t']):>10} config_db {r['op']} by {r['cntxt'] or '(null)'} for "
                    f"{r['scope']}.{r['field']}: {'found' if r['ok'] else 'not found'}{val}")
            else:
                out(f"  {_t(r['t']):>10} lookup {r['name']} in {r['scope']}: "
                    + (f"found ({r.get('type')}, set for {r.get('rscope')})" if r["ok"]
                       else "not found"))
        return
    if view == "messages":
        for m in dbg.get("msg"):
            out(f"  {_t(m['t']):>10} {m['sev']:<12} {m['comp'] or '(global)'} [{m['id']}] "
                f"{m['file']}:{m['line']} {m['msg']}")
        return
    if view == "phases":
        for p in dbg.phases():
            out(f"  {p['domain']:<8} {p['phase']:<22} {_t(p['start'])} .. {_t(p['end'])}")
        for o in dbg.objections():
            out(f"  objection {o['objection']} by {o['comp'] or '(top)'}: raised {o['raised']}, "
                f"dropped {o['dropped']}, {_t(o['first'])} .. {_t(o['last'])}")
        return
    raise KeyError(f"unknown view {view}")


VIEWS = ("summary", "factory", "trace", "topology", "sequences", "items", "arbitration", "locks",
         "config", "resources", "lookups", "messages", "phases")


def main(args):
    if getattr(args, "db", None):
        from . import vdb
        dbg = vdb.Vdb(args.db).uvm_debug()
    else:
        dbg = UvmDebug(args.file)
    if args.json:
        views = {"summary": dbg.summary, "factory": dbg.factory, "topology": dbg.topology,
                 "phases": dbg.phases, "arbitration": dbg.arbitration, "locks": dbg.locks,
                 "resources": dbg.resources, "messages": lambda: dbg.get("msg"),
                 "config": lambda: dbg.get("cfg"), "lookups": lambda: dbg.lookup_trace(args.name)
                 if args.name else dbg.get("lookup"),
                 "trace": lambda: dbg.replacement_trace(args.name or ""),
                 "sequences": lambda: dbg.sequence_tree()[0],
                 "items": lambda: dbg.sequence_tree()[1]}
        print(json.dumps(views[args.view](), indent=1))
        return
    report(dbg, args.view, args.name)
