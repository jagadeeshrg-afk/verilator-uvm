"""Unified verification database: one SQLite file that holds what a
Verilator run wrote, for the debugger to open and search without re-reading
the inputs.

  ods.py db build --out run.vdb --tree Vtop.tree.json --vcd sim.vcd \\
      --log sim.log --cov coverage.dat --uvm-debug ovs_uvm_debug.jsonl
  ods.py db info run.vdb          tables, row counts, inputs, timing
  ods.py db search run.vdb TEXT   indexed search over every name
  ods.py db value run.vdb SIGNAL TIME
  ods.py db query run.vdb "SELECT ..."
  ods.py html --db run.vdb        the HTML debugger from the database

Contents (times in ns unless noted):
  meta, inputs, timing      what was imported, from where, how long it took
  files, source_lines       source mapping: the user source files
  scopes, types             design hierarchy; modules, interfaces, packages,
                            enum types, UVM classes and factory types
  signals, drivers,         every net with its declaration, width and
  driver_nets               waveform id; every assignment with its targets,
                            sources, conditions and clocks
  changes                   waveform value changes (t in waveform units:
                            meta wave_unit_s seconds)
  assertions, assertion_instances, assertion_failures
  coverage                  every coverage point with its counts per test
  streams, transactions     signal, UVM item, sequence, lock, write and
                            phase streams (t0, t1, label, attributes)
  messages                  simulation log and UVM report messages
  uvm_records               every record the simulator's --uvm-debug
                            capture wrote, as written (k, t, JSON)
  uvm_components, uvm_connections, uvm_sequences, uvm_items,
  uvm_overrides, uvm_creates, uvm_conflicts, uvm_config, uvm_resources,
  uvm_lookups, uvm_phases   the same data as tables, for queries
  search                    full-text index (SQLite FTS5, trigram: any
                            part of a name of 3 or more characters)
"""

import datetime
import json
import os
import pathlib
import sqlite3
import time

FORMAT = 1

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE inputs(kind TEXT, path TEXT, size INTEGER, mtime REAL, rows INTEGER, seconds REAL);
CREATE TABLE timing(what TEXT, seconds REAL);
CREATE TABLE files(fid TEXT PRIMARY KEY, name TEXT, path TEXT, nlines INTEGER);
CREATE TABLE source_lines(fid TEXT, line INTEGER, text TEXT, PRIMARY KEY(fid, line)) WITHOUT ROWID;
CREATE TABLE scopes(path TEXT PRIMARY KEY, module TEXT, kind TEXT, parent TEXT, fid TEXT,
                    line INTEGER);
CREATE TABLE types(name TEXT, kind TEXT, base TEXT, fid TEXT, line INTEGER, origin TEXT);
CREATE TABLE signals(name TEXT PRIMARY KEY, scope TEXT, width INTEGER, code TEXT, direction TEXT,
                     vartype TEXT, fid TEXT, line INTEGER, changes INTEGER);
CREATE TABLE drivers(id INTEGER PRIMARY KEY, kind TEXT, scope TEXT, fid TEXT, line INTEGER,
                     eline INTEGER, text TEXT, proc TEXT);
CREATE TABLE driver_nets(driver INTEGER, net TEXT, role TEXT);
CREATE TABLE changes(code TEXT, t INTEGER, value TEXT);
CREATE TABLE assertions(id INTEGER PRIMARY KEY, kind TEXT, label TEXT, module TEXT, fid TEXT,
                        line INTEGER, text TEXT, message TEXT);
CREATE TABLE assertion_instances(assertion INTEGER, path TEXT, attempts INTEGER, pass INTEGER,
                                 fail INTEGER, vacuous INTEGER);
CREATE TABLE assertion_failures(assertion INTEGER, path TEXT, t REAL, origin TEXT);
CREATE TABLE coverage(type TEXT, file TEXT, line INTEGER, hier TEXT, comment TEXT, count INTEGER,
                      counts TEXT);
CREATE TABLE streams(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, signals TEXT);
CREATE TABLE transactions(stream INTEGER, t0 REAL, t1 REAL, label TEXT, attrs TEXT);
CREATE TABLE messages(t REAL, severity TEXT, origin TEXT, scope TEXT, id TEXT, file TEXT,
                      line INTEGER, msg TEXT);
CREATE TABLE uvm_records(n INTEGER PRIMARY KEY, k TEXT, t REAL, rec TEXT);
CREATE TABLE uvm_components(path TEXT PRIMARY KEY, name TEXT, type TEXT, cat TEXT, parent TEXT,
                            depth INTEGER);
CREATE TABLE uvm_connections(src TEXT, dst TEXT);
CREATE TABLE uvm_sequences(k INTEGER PRIMARY KEY, id INTEGER, name TEXT, type TEXT, sqr TEXT,
                           parent INTEGER, prio INTEGER, start REAL, "end" REAL, state TEXT,
                           items INTEGER);
CREATE TABLE uvm_items(k INTEGER PRIMARY KEY, id INTEGER, tid INTEGER, seq INTEGER, sqr TEXT,
                       type TEXT, val TEXT, request REAL, "grant" REAL, send REAL, done REAL);
CREATE TABLE uvm_overrides(t REAL, kind TEXT, orig TEXT, ovrd TEXT, path TEXT, outcome TEXT,
                           used INTEGER, late INTEGER);
CREATE TABLE uvm_creates(t REAL, what TEXT, how TEXT, req TEXT, path TEXT, res TEXT, chain TEXT);
CREATE TABLE uvm_conflicts(what TEXT, kind TEXT, orig TEXT, ovrd TEXT, path TEXT, detail TEXT);
CREATE TABLE uvm_config(t REAL, op TEXT, cntxt TEXT, scope TEXT, field TEXT, ok INTEGER,
                        type TEXT, val TEXT, rscope TEXT);
CREATE TABLE uvm_resources(name TEXT, scope TEXT, type TEXT, val TEXT, prec INTEGER, ro INTEGER,
                           access TEXT);
CREATE TABLE uvm_lookups(t REAL, name TEXT, scope TEXT, ok INTEGER, rscope TEXT, type TEXT);
CREATE TABLE uvm_phases(phase TEXT, domain TEXT, start REAL, "end" REAL);
"""

INDEXES = """
CREATE INDEX changes_code_t ON changes(code, t);
CREATE INDEX signals_scope ON signals(scope);
CREATE INDEX driver_nets_net ON driver_nets(net, role);
CREATE INDEX transactions_stream_t0 ON transactions(stream, t0);
CREATE INDEX messages_t ON messages(t);
CREATE INDEX uvm_records_k_t ON uvm_records(k, t);
CREATE INDEX uvm_items_sqr ON uvm_items(sqr, "grant");
CREATE INDEX uvm_config_field ON uvm_config(field);
CREATE INDEX uvm_creates_req ON uvm_creates(req);
"""

INPUT_KINDS = ("tree", "vcd", "log", "cov", "uvm_debug", "uvm_src")


def fts_tokenizer(con):
    """The best full-text index this SQLite has: trigram (substrings),
    unicode61 (words), or None (a plain table searched with LIKE)."""
    for tok in ("trigram", "unicode61"):
        try:
            con.execute(f"CREATE VIRTUAL TABLE temp.ods_probe USING fts5(x, tokenize='{tok}')")
            con.execute("DROP TABLE temp.ods_probe")
            return tok
        except sqlite3.OperationalError:
            continue
    return None


class Writer:
    """Builds a database; every add_* call is one batch insert."""

    def __init__(self, path):
        if os.path.exists(path):
            os.remove(path)
        self.path = path
        self.con = sqlite3.connect(path)
        self.con.execute("PRAGMA journal_mode=OFF")
        self.con.execute("PRAGMA synchronous=OFF")
        self.con.executescript(SCHEMA)
        self.tok = fts_tokenizer(self.con)
        if self.tok:
            self.con.execute("CREATE VIRTUAL TABLE search USING fts5(kind UNINDEXED, name, detail, "
                             f"ref UNINDEXED, tokenize='{self.tok}')")
        else:
            self.con.execute("CREATE TABLE search(kind TEXT, name TEXT, detail TEXT, ref TEXT)")
        self.meta = {"format": FORMAT, "fts": self.tok or "like",
                     "created": datetime.datetime.now().isoformat(timespec="seconds")}
        self.t_start = time.perf_counter()

    def rows(self, table, rows):
        rows = list(rows)
        if rows:
            marks = ",".join("?" * len(rows[0]))
            self.con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
        return len(rows)

    def timed(self, what, fn):
        t0 = time.perf_counter()
        n = fn()
        secs = time.perf_counter() - t0
        self.rows("timing", [(what, secs)])
        return n, secs

    def input(self, kind, path, rows, secs):
        st = os.stat(path) if path and os.path.exists(path) else None
        self.rows("inputs", [(kind, os.path.abspath(path) if path else "", st.st_size if st else None,
                              st.st_mtime if st else None, rows, secs)])

    def search(self, rows):
        return self.rows("search", ((k, n, d, str(r)) for k, n, d, r in rows))

    def close(self):
        t0 = time.perf_counter()
        self.con.executescript(INDEXES)
        if self.tok:
            self.con.execute("INSERT INTO search(search) VALUES('optimize')")
        self.con.execute("ANALYZE")
        self.rows("timing", [("indexes", time.perf_counter() - t0)])
        self.meta["build_seconds"] = round(time.perf_counter() - self.t_start, 3)
        self.rows("meta", ((k, str(v)) for k, v in self.meta.items()))
        self.con.commit()
        self.con.close()


# -- importers --------------------------------------------------------------
def add_design(w, design, wave):
    """Hierarchy, types, source files, signals and drivers."""
    files = []
    lines = []
    for fid, info in design.files.items():
        if not design.user_file(fid):
            continue
        src = design.source_lines(fid)
        files.append((fid, os.path.basename(info.get("filename", "")), design.file_path(fid),
                      len(src)))
        lines += [(fid, k + 1, t) for k, t in enumerate(src)]
    w.rows("files", files)
    w.rows("source_lines", lines)
    scopes = [(i.path, i.module.orig, i.module.kind, i.parent.path if i.parent else None,
               i.module.loc.fid if i.module.loc else None,
               i.module.loc.line if i.module.loc else None) for i in design.instances.values()]
    w.rows("scopes", scopes)
    types = [(m.orig, (m.kind or "").lower(), None, m.loc.fid if m.loc else None,
              m.loc.line if m.loc else None, "design") for m in design.modules.values()]
    for node in design.types.values():
        if node.get("type") == "ENUMDTYPE" and node.get("name"):
            types.append((node["name"], "enum", None, None, None, "design"))
    w.rows("types", types)
    sigs = []
    for name, net in design.nets.items():
        var = net.var
        sig = wave.find(name) if wave is not None else None
        sigs.append((name, net.inst.path if net.inst else name.rsplit(".", 1)[0],
                     sig.width if sig else (design.width(var.dtype) if var is not None else None),
                     sig.code if sig else None,
                     var.direction.lower() if var is not None else None,
                     var.vartype if var is not None else None,
                     var.loc.fid if var is not None and var.loc else None,
                     var.loc.line if var is not None and var.loc else None,
                     len(sig.trace.times) if sig else None))
    seen = {s[0] for s in sigs}
    if wave is not None:
        for name, sig in wave.signals.items():
            if name not in seen:
                sigs.append((name, sig.scope, sig.width, sig.code, None, None, None, None,
                             len(sig.trace.times)))
    w.rows("signals", sigs)
    drv, dn = [], []
    for d in design.drivers:
        span = design.driver_lines(d)
        drv.append((d.id, d.kind, d.inst.path if d.inst else "", span[0] if span else None,
                    span[1] if span else None, span[2] if span else None, design.driver_text(d),
                    design.proc_label(d.stmt.proc) if d.stmt else (d.text or "port")))
        for role, nets in (("target", d.targets), ("source", d.sources), ("cond", d.conds),
                           ("clock", d.clocks)):
            dn += [(d.id, n, role) for n in nets]
    w.rows("drivers", drv)
    w.rows("driver_nets", dn)
    w.search([("scope", s[0], s[1], s[0]) for s in scopes])
    w.search([("signal", s[0], f"{s[4] or ''} {s[5] or ''} width {s[2]}".strip(), s[0])
              for s in sigs])
    w.search([("type", t[0], t[1], t[0]) for t in types])
    w.search([("file", f[1], f[2], f[0]) for f in files])
    return len(scopes) + len(sigs) + len(drv)


def add_wave_names(w, wave):
    """Without a netlist: the waveform's signals and scopes, searchable."""
    sigs = [(nm, sg.scope, sg.width, sg.code, None, None, None, None, len(sg.trace.times))
            for nm, sg in wave.signals.items()]
    scopes = set()
    for s in {sg.scope for sg in wave.signals.values()}:
        while s and s not in scopes:
            scopes.add(s)
            s = s.rpartition(".")[0]
    scopes = sorted(scopes)
    w.rows("signals", sigs)
    w.rows("scopes", ((s, None, "scope", s.rpartition(".")[0] or None, None, None) for s in scopes))
    w.search([("scope", s, "", s) for s in scopes])
    w.search([("signal", s[0], f"width {s[2]}", s[0]) for s in sigs])
    return len(scopes) + len(sigs)


def add_waveform(w, wave, cap=None):
    """Every value change, once per waveform id (aliases share it)."""
    n = 0
    for code, tr in wave.traces.items():
        if cap is not None and n + len(tr.times) > cap:
            break
        n += w.rows("changes", ((code, t, v) for t, v in zip(tr.times, tr.values)))
    return n


def add_assertions(w, asserts, to_ns):
    a_rows, i_rows, f_rows = [], [], []
    for k, a in enumerate(asserts):
        a_rows.append((k, a.get("kind"), a.get("label"), a.get("module"), a.get("file"),
                       a.get("line"), a.get("text"), a.get("message")))
        for ia in a.get("instances", []):
            i_rows.append((k, ia.get("path"), ia.get("attempts"), ia.get("pass"), ia.get("fail"),
                           ia.get("vacuous")))
            f_rows += [(k, ia.get("path"), to_ns(t), "evaluated") for t in ia.get("failures", [])]
            f_rows += [(k, ia.get("path"), to_ns(t), "log") for t in ia.get("log_failures", [])]
    w.rows("assertions", a_rows)
    w.rows("assertion_instances", i_rows)
    w.rows("assertion_failures", f_rows)
    w.search([("assertion", r[2] or r[6] or "", f"{r[3]} {r[1]}", r[0]) for r in a_rows])
    return len(a_rows)


def add_coverage(w, points):
    rows = [(p["type"], p["file"], p["line"], p["hier"], p["comment"],
             p["counts"][0] if p["counts"] else 0, json.dumps(p["counts"])) for p in points]
    w.rows("coverage", rows)
    return len(rows)


def add_uvm_debug(w, dbg):
    """The simulator's capture: every record as written, and the views as tables."""
    w.rows("uvm_records", ((n, r["k"], r.get("t"), json.dumps(r, separators=(",", ":")))
                           for n, r in enumerate([dbg.header] + dbg.all
                                                 + ([dbg.end] if dbg.end else [])) if r))
    topo = dbg.topology()
    w.rows("uvm_components", ((p, n["name"], n["type"], n["cat"], n["parent"], n["depth"])
                              for p, n in topo["nodes"].items()))
    w.rows("uvm_connections", topo["connections"])
    seqs, items = dbg.sequence_tree()
    w.rows("uvm_sequences", ((s["k"], s["id"], s["name"], s["type"], s["sqr"], s["parent"],
                              s["prio"], s["start"], s["end"], s["state"], s["items"])
                             for s in seqs))
    w.rows("uvm_items", ((i["k"], i["id"], i["tid"], i["seq"], i["sqr"], i["type"], i["val"],
                          i["request"], i["grant"], i["send"], i["done"]) for i in items))
    f = dbg.factory()
    w.rows("uvm_overrides", ((o["t"], o["kind"], o["orig"], o["ovrd"], o["path"], o["outcome"],
                              o["used"], 1 if "late" in o else 0) for o in f["overrides"]))
    w.rows("uvm_creates", ((c["t"], c["what"], c["by"], c["req"], c["path"], c["res"],
                            json.dumps(c["chain"])) for c in dbg.get("fcreate")))
    w.rows("uvm_conflicts", ((c["what"], c["kind"], c["orig"], c["ovrd"], c["path"], c["detail"])
                             for c in f["conflicts"]))
    w.rows("uvm_config", ((r["t"], r["op"], r["cntxt"], r["scope"], r["field"], r["ok"],
                           r.get("type"), r.get("val"), r.get("rscope")) for r in dbg.get("cfg")))
    w.rows("uvm_resources", ((r["name"], r["scope"], r["type"], r["val"], r["prec"], r["ro"],
                              json.dumps(r["access"])) for r in dbg.get("rsrc")))
    w.rows("uvm_lookups", ((r["t"], r["name"], r["scope"], r["ok"], r.get("rscope"),
                            r.get("type")) for r in dbg.get("lookup")))
    w.rows("uvm_phases", ((p["phase"], p["domain"], p["start"], p["end"]) for p in dbg.phases()))
    w.rows("messages", ((m["t"], m["sev"].replace("UVM_", "").lower(), "uvm", m["comp"], m["id"],
                         m["file"], m["line"], m["msg"]) for m in dbg.get("msg")))
    w.rows("types", ((t, "uvm_factory_type", None, None, None, "uvm") for t in f["types"]))
    w.search([("uvm_component", p, n["type"], p) for p, n in topo["nodes"].items()])
    w.search([("uvm_sequence", s["name"], s["type"], s["k"]) for s in seqs])
    w.search([("uvm_config", r["field"], f"{r['op']} {r['scope']}", n)
              for n, r in enumerate(dbg.get("cfg"))])
    w.search([("uvm_resource", r["name"], r["scope"], r["name"]) for r in dbg.get("rsrc")
              if r["name"]])
    w.search([("uvm_conflict", c["detail"], c["what"], c["what"]) for c in f["conflicts"]])
    w.search([("message", m["msg"][:300], f"{m['sev']} {m['id']} {m['comp']}", m["t"])
              for m in dbg.get("msg")])
    return len(dbg.all)


def build(args):
    """ods.py db build"""
    from . import coverage, sva, txn, uvm
    from .netlist import Design
    from .uvmdebug import UvmDebug
    from .vcd import Wave
    out = args.out
    given = [args.tree, getattr(args, "meta", None), args.vcd, args.uvm_debug, *(args.log or []),
             *(args.cov or []), *(args.uvm_src or [])]
    missing = [p for p in given if p and not os.path.isfile(p)]
    if missing:
        raise SystemExit("ods db: no such file: " + ", ".join(missing))
    w = Writer(out)
    say = (lambda m: print(f"ods db: {m}")) if not getattr(args, "quiet", False) else (lambda m: 0)
    design = wave = dbg = None
    if args.tree:
        t0 = time.perf_counter()
        design = Design(args.tree, getattr(args, "meta", None))
        w.input("tree", args.tree, len(design.nets), time.perf_counter() - t0)
    if args.vcd:
        t0 = time.perf_counter()
        wave = Wave(args.vcd)
        w.input("vcd", args.vcd, len(wave.signals), time.perf_counter() - t0)
        w.meta.update(wave_unit=wave.unit, wave_factor=wave.factor,
                      wave_unit_s=wave.time_unit_seconds(),
                      end_ns=wave.end_time * wave.time_unit_seconds() * 1e9)
    if args.uvm_debug:
        t0 = time.perf_counter()
        dbg = UvmDebug(args.uvm_debug)
        w.input("uvm_debug", args.uvm_debug, len(dbg.all), time.perf_counter() - t0)
        if wave is None:
            w.meta["end_ns"] = dbg.last_time()
    secs_per_unit = wave.time_unit_seconds() if wave is not None else 1e-9

    def to_ns(t):
        return None if t is None else t * secs_per_unit * 1e9
    if design is not None:
        w.meta["top"] = design.top
        n, s = w.timed("design", lambda: add_design(w, design, wave))
        say(f"design: {n} rows in {s:.2f}s")
    elif wave is not None:
        n, s = w.timed("signals", lambda: add_wave_names(w, wave))
        say(f"signals and scopes: {n} rows in {s:.2f}s")
    if wave is not None:
        n, s = w.timed("waveform", lambda: add_waveform(w, wave, args.max_changes))
        say(f"waveform: {n} value changes in {s:.2f}s")
    logs = list(args.log or [])
    for p in logs:
        w.input("log", p, None, None)
    if design is not None and wave is not None:
        asserts, logmsgs = sva.collect(design, wave, logs)
        n, s = w.timed("assertions", lambda: add_assertions(w, asserts, to_ns))
        w.rows("messages", ((to_ns(m.get("time")), m.get("severity"), "log", m.get("scope"), "",
                             m.get("file"), m.get("line"), m.get("message")) for m in logmsgs))
        say(f"assertions: {n} in {s:.2f}s")
    if args.cov:
        pts, _labels = coverage.load(args.cov)
        for p in args.cov:
            w.input("cov", p, None, None)
        n, s = w.timed("coverage", lambda: add_coverage(w, pts))
        say(f"coverage: {n} points in {s:.2f}s")
    for p in args.uvm_src or []:
        w.input("uvm_src", p, None, None)
    if args.uvm_src:
        src = uvm.read_sources(args.uvm_src)
        w.rows("types", ((c["name"], c["kind"], c["base"], None, c["line"], "uvm_source")
                         for c in src["classes"].values()))
        w.search([("class", c["name"], f"{c['kind']} {c['file']}:{c['line']}", c["name"])
                  for c in src["classes"].values()])
    if dbg is not None:
        n, s = w.timed("uvm", lambda: add_uvm_debug(w, dbg))
        say(f"UVM capture: {n} records in {s:.2f}s")
    elif logs:
        msgs, _summary, _test = uvm.read_log(logs)
        w.rows("messages", ((m["time"], m["severity"], "uvm-log", m["context"], m["id"], m["file"],
                             m["line"], m["message"]) for m in msgs))
    streams = []
    if design is not None and wave is not None:
        try:
            streams += txn.auto_streams(design, wave)
        except KeyError:
            pass
    stream_ns = [to_ns] * len(streams)
    if dbg is not None:
        uv = dbg.streams(lambda t: t, w.meta.get("end_ns", dbg.last_time()))
        streams += uv
        stream_ns += [lambda t: t] * len(uv)
    if streams:
        def add():
            n = 0
            for k, s in enumerate(streams):
                conv = stream_ns[k]
                w.rows("streams", [(k, s["name"], s["kind"], json.dumps(s.get("signals", [])))])
                n += w.rows("transactions", ((k, conv(i[0]), conv(i[1]), i[2],
                                              json.dumps(i[3], default=str)) for i in s["items"]))
            w.search([("stream", s["name"], s["kind"], k) for k, s in enumerate(streams)])
            return n
        n, s = w.timed("transactions", add)
        say(f"transactions: {n} in {len(streams)} streams in {s:.2f}s")
    w.close()
    say(f"wrote {out} ({os.path.getsize(out) // 1024} KB) in {w.meta['build_seconds']}s")


# -- reader ------------------------------------------------------------------
class Vdb:
    def __init__(self, path):
        if not os.path.exists(path):
            raise KeyError(f"no database {path}")
        t0 = time.perf_counter()
        self.path = path
        self.con = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        self.meta = dict(self.con.execute("SELECT key, value FROM meta"))
        self.open_seconds = time.perf_counter() - t0

    def query(self, sql, params=()):
        cur = self.con.execute(sql, params)
        cols = [d[0] for d in cur.description] if cur.description else []
        return cols, cur.fetchall()

    def tables(self):
        names = [r[0] for r in self.con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'search_%' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {n: self.con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}

    def inputs(self):
        return self.query("SELECT kind, path, size, rows, seconds FROM inputs")[1]

    def timing(self):
        return self.query("SELECT what, seconds FROM timing")[1]

    def search(self, text, limit=50, kind=None):
        """(rows, seconds): kind, name, detail, ref of every indexed name that
        contains text (trigram index), or has a word starting with it
        (unicode61), or contains it (no full-text index: LIKE)."""
        t0 = time.perf_counter()
        fts = self.meta.get("fts", "like")
        where_kind = " AND kind = ?" if kind else ""
        extra = [kind] if kind else []
        if fts == "trigram" and len(text) >= 3 or fts == "unicode61":
            q = '"' + text.replace('"', '""') + '"' + ("*" if fts == "unicode61" else "")
            rows = self.con.execute(f"SELECT kind, name, detail, ref FROM search WHERE search MATCH ?"
                                    f"{where_kind} ORDER BY rank LIMIT ?",
                                    [q] + extra + [limit]).fetchall()
        else:
            pat = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            rows = self.con.execute(f"SELECT kind, name, detail, ref FROM search WHERE (name LIKE ? "
                                    f"ESCAPE '\\' OR detail LIKE ? ESCAPE '\\'){where_kind} LIMIT ?",
                                    [pat, pat] + extra + [limit]).fetchall()
        return rows, time.perf_counter() - t0

    def signal(self, name):
        row = self.con.execute("SELECT name, code, width FROM signals WHERE name = ?",
                               (name,)).fetchone()
        if row is None:
            rows = self.con.execute("SELECT name, code, width FROM signals WHERE name LIKE ? "
                                    "LIMIT 2", ("%." + name,)).fetchall()
            if len(rows) != 1:
                raise KeyError(f"no signal {name}" if not rows else f"{name} is ambiguous")
            row = rows[0]
        return row

    def value_at(self, name, t):
        """Value of a signal at waveform time t (the last change at or before t)."""
        full, code, _width = self.signal(name)
        row = self.con.execute("SELECT t, value FROM changes WHERE code = ? AND t <= ? "
                               "ORDER BY t DESC LIMIT 1", (code, t)).fetchone()
        return full, (row[1] if row else None), (row[0] if row else None)

    def parse_time(self, text):
        """'405000' (waveform units), '405ns', '1.2us' -> waveform units."""
        s = text.strip().replace(" ", "")
        unit_s = float(self.meta.get("wave_unit_s", "1e-12"))
        for unit, exp in (("fs", -15), ("ps", -12), ("ns", -9), ("us", -6), ("ms", -3), ("s", 0)):
            if s.endswith(unit) and s[:-len(unit)].replace(".", "", 1).isdigit():
                return int(round(float(s[:-len(unit)]) * 10.0 ** exp / unit_s))
        return int(s)

    def uvm_debug(self):
        """The simulator's UVM capture, rebuilt from the stored records."""
        from .uvmdebug import UvmDebug
        rows = self.con.execute("SELECT rec FROM uvm_records ORDER BY n").fetchall()
        if not rows:
            return None
        dbg = UvmDebug(records=(json.loads(r[0]) for r in rows))
        dbg.path = next((p for k, p, *_ in self.inputs() if k == "uvm_debug"), None)
        return dbg

    def fill_args(self, args):
        """Inputs recorded at build time, for the options left out."""
        recorded = {}
        for kind, path, *_ in self.inputs():
            if path and os.path.exists(path):
                recorded.setdefault(kind, []).append(path)
        for kind in ("tree", "vcd", "uvm_debug"):
            if not getattr(args, kind, None) and recorded.get(kind):
                setattr(args, kind, recorded[kind][0])
        for kind in ("log", "cov", "uvm_src"):
            if not getattr(args, kind, None) and recorded.get(kind):
                setattr(args, kind, recorded[kind])


def main(args):
    if args.dbcmd == "build":
        build(args)
        return
    db = Vdb(args.db)
    if args.dbcmd == "info":
        print(f"{args.db}: format {db.meta.get('format')}, created {db.meta.get('created')}, "
              f"built in {db.meta.get('build_seconds')}s, opened in {db.open_seconds * 1000:.1f} ms; "
              f"search index: {db.meta.get('fts')}")
        for k in ("top", "wave_unit", "end_ns"):
            if k in db.meta:
                print(f"  {k}: {db.meta[k]}")
        print("inputs:")
        for kind, path, size, rows, secs in db.inputs():
            print(f"  {kind:<10} {path} ({size or 0} bytes" + (f", {rows} rows" if rows else "")
                  + (f", read in {secs:.2f}s" if secs else "") + ")")
        print("tables:")
        for name, n in db.tables().items():
            if n:
                print(f"  {name:<22} {n}")
        print("build timing:")
        for what, secs in db.timing():
            print(f"  {what:<14} {secs:.2f}s")
    elif args.dbcmd == "search":
        rows, secs = db.search(args.text, args.limit, args.kind)
        for kind, name, detail, ref in rows:
            print(f"  {kind:<14} {name}" + (f"  [{detail}]" if detail else ""))
        print(f"{len(rows)} matches in {secs * 1000:.1f} ms")
    elif args.dbcmd == "value":
        full, val, at = db.value_at(args.signal, db.parse_time(args.time))
        print(f"{full} = {val}" + (f" (since {at})" if at is not None else " (no change yet)"))
    elif args.dbcmd == "query":
        cols, rows = db.query(args.sql)
        if args.json:
            print(json.dumps([dict(zip(cols, r)) for r in rows], indent=1, default=str))
            return
        print("\t".join(cols))
        for r in rows:
            print("\t".join("" if v is None else str(v) for v in r))
