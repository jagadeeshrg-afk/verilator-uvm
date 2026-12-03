"""Design model from Verilator's --json-only output.

Verilator writes the elaborated design (after parameters and types are
resolved, before modules are inlined) as JSON. This module turns it into:

  modules     variables, processes (always/assign/initial/task blocks), the
              assignments in each process with the conditions that guard
              them, and the instances each module makes
  instances   the hierarchy from the top module down
  nets        one per variable per instance, with its drivers (the
              assignments and port connections that write it) and its loads
              (those that read it)

Names of nets are full hierarchical paths as they appear in a VCD written by
the same build (sim_top.tb.dut.state_q). Task variables get Verilator's VCD
name (task__Vstatic__var).
"""

import json
import os

DTYPE_KEYS = frozenset(("dtypep", "childDTypep", "refDTypep", "classOrPackagep", "subDTypep"))
ASSIGN_TYPES = frozenset(("ASSIGN", "ASSIGNDLY", "ASSIGNW", "ASSIGNFORCE", "ASSIGNALIAS"))
MODULE_TYPES = frozenset(("MODULE", "IFACE", "PRIMITIVE", "PACKAGE"))
UNIT_WIDTH = {"int": 32, "integer": 32, "byte": 8, "shortint": 16, "longint": 64, "time": 64,
              "bit": 1, "logic": 1, "reg": 1, "wire": 1, "real": 64, "string": 0,
              "chandle": 64, "real time": 64}


class Loc:
    __slots__ = ("fid", "line", "col", "eline", "ecol")

    def __init__(self, fid, line, col, eline, ecol):
        self.fid, self.line, self.col, self.eline, self.ecol = fid, line, col, eline, ecol


def parse_loc(text):
    """'f,12:3,40:9' -> Loc; None when missing or malformed."""
    try:
        fid, start, end = text.split(",")
        l0, c0 = start.split(":")
        l1, c1 = end.split(":")
        return Loc(fid, int(l0), int(c0), int(l1), int(c1))
    except (AttributeError, ValueError):
        return None


def iter_nodes(node):
    """Every dict node below `node` (inclusive), skipping data types."""
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            for k, v in cur.items():
                if k not in DTYPE_KEYS and isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(reversed(cur))


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


class Var:
    __slots__ = ("name", "loc", "direction", "vartype", "dtype", "addr", "owner", "value",
                 "is_param")

    def __init__(self, node, owner=""):
        self.name = node.get("name", "")
        self.loc = parse_loc(node.get("loc"))
        self.direction = node.get("direction", "NONE")
        self.vartype = node.get("varType", "")
        self.dtype = node.get("dtypep")
        self.addr = node.get("addr")
        self.owner = owner  # task/function/block name for local variables
        self.is_param = bool(node.get("isParam"))
        self.value = None
        vals = as_list(node.get("valuep"))
        if self.is_param and vals and vals[0].get("type") == "CONST":
            self.value = vals[0].get("name")


class Ref:
    """One reference to a variable in an expression."""

    __slots__ = ("name", "dotted", "access", "addr", "local", "node")

    def __init__(self, node, local):
        self.name = node.get("name", "")
        self.dotted = node.get("dotted", "") if node.get("type") == "VARXREF" else ""
        self.access = node.get("access", "RD")
        self.addr = node.get("varp")
        self.local = local  # None: module-level; else (owner, Var)
        self.node = node


class Stmt:
    """One assignment inside a process, or a call that sets task arguments."""

    __slots__ = ("id", "proc", "kind", "node", "loc", "lines", "targets", "sources", "path",
                 "nba")

    def __init__(self, sid, proc, kind, node, targets, sources, path):
        self.id = sid
        self.proc = proc
        self.kind = kind
        self.node = node
        self.loc = parse_loc(node.get("loc"))
        self.targets = targets
        self.sources = sources
        self.path = path  # [(cond node, branch)] from the process body down
        self.nba = node.get("type") == "ASSIGNDLY"
        self.lines = None


class Proc:
    __slots__ = ("id", "module", "kind", "name", "loc", "node", "sens", "stmts", "body")

    def __init__(self, pid, module, kind, name, node):
        self.id = pid
        self.module = module
        self.kind = kind
        self.name = name
        self.loc = parse_loc(node.get("loc"))
        self.node = node
        self.sens = []  # [(edge, Ref)]
        self.stmts = []
        self.body = []  # statement nodes, in order


class Pin:
    __slots__ = ("name", "port_addr", "expr", "loc")

    def __init__(self, node):
        self.name = node.get("name", "")
        self.port_addr = node.get("modVarp")
        exprs = as_list(node.get("exprp"))
        self.expr = exprs[0] if exprs else None
        self.loc = parse_loc(node.get("loc"))


class Cell:
    __slots__ = ("name", "modname", "loc", "pins", "node")

    def __init__(self, node):
        self.name = node.get("name", "")
        self.modname = node.get("modName", "")
        self.loc = parse_loc(node.get("loc"))
        self.pins = [Pin(p) for p in as_list(node.get("pinsp")) if isinstance(p, dict)]
        self.node = node


class Module:
    def __init__(self, node):
        self.name = node.get("name", "")
        self.orig = node.get("origName", self.name)
        self.kind = node.get("type")
        self.loc = parse_loc(node.get("loc"))
        self.node = node
        self.vars = {}  # module-level: name -> Var
        self.by_addr = {}  # addr -> Var (module-level and local)
        self.locals = {}  # addr -> (owner, Var)
        self.procs = []
        self.cells = []
        self.funcs = {}  # name -> FUNC/TASK node
        self.assertions = []  # (loc, node) of assertion-generated blocks


class Instance:
    __slots__ = ("path", "module", "parent", "cell", "children", "params")

    def __init__(self, path, module, parent, cell):
        self.path = path
        self.module = module
        self.parent = parent
        self.cell = cell
        self.children = []
        self.params = {}


class Driver:
    """A statement (or port connection) as it acts in one instance."""

    __slots__ = ("id", "stmt", "inst", "kind", "targets", "sources", "conds", "clocks", "loc",
                 "text")

    def __init__(self, did, stmt, inst, kind, loc):
        self.id = did
        self.stmt = stmt
        self.inst = inst
        self.kind = kind
        self.loc = loc
        self.targets = []
        self.sources = []
        self.conds = []
        self.clocks = []
        self.text = ""


class Net:
    __slots__ = ("path", "inst", "var", "drivers", "loads", "alias_of")

    def __init__(self, path, inst, var):
        self.path = path
        self.inst = inst
        self.var = var
        self.drivers = []
        self.loads = []
        self.alias_of = None


class Design:
    def __init__(self, tree_path, meta_path=None):
        with open(tree_path) as f:
            tree = json.load(f)
        if meta_path is None:
            meta_path = tree_path.replace(".tree.json", ".tree.meta.json")
        self.tree_path = tree_path
        self.meta_path = meta_path if os.path.exists(meta_path) else None
        self.files = {}
        if os.path.exists(meta_path):
            with open(meta_path) as f:
                self.files = json.load(f).get("files", {})
        self.types = {}
        self.modules = {}
        self.stmts = []
        self.procs = []
        self.stmt_by_addr = {}
        self.var_owner = {}  # var addr -> Module (any module)
        self._source_cache = {}
        for node in iter_nodes(tree):
            t = node.get("type", "")
            if ("DTYPE" in t or t == "ENUMITEM") and "addr" in node:
                self.types[node["addr"]] = node
        for mod in as_list(tree.get("modulesp")):
            if isinstance(mod, dict) and mod.get("type") in MODULE_TYPES:
                self._load_module(mod)
        self.top = self._find_top(tree)
        self.instances = {}
        self.nets = {}
        self.drivers = []
        self._elaborate()

    # -- source text -----------------------------------------------------
    def file_path(self, fid):
        info = self.files.get(fid, {})
        return info.get("realpath") or info.get("filename") or ""

    def file_name(self, fid):
        info = self.files.get(fid, {})
        return os.path.basename(info.get("filename", "") or info.get("realpath", "")) or fid

    def source_lines(self, fid):
        if fid not in self._source_cache:
            path = self.file_path(fid)
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    self._source_cache[fid] = f.read().split("\n")
            except OSError:
                self._source_cache[fid] = []
        return self._source_cache[fid]

    def line_text(self, fid, line):
        lines = self.source_lines(fid)
        return lines[line - 1] if 0 < line <= len(lines) else ""

    def user_file(self, fid):
        name = self.files.get(fid, {}).get("filename", "")
        return bool(name) and not name.startswith("<")

    # -- types -----------------------------------------------------------
    def resolve_type(self, addr):
        seen = 0
        node = self.types.get(addr)
        while node is not None and node.get("type") in ("REFDTYPE", "ENUMDTYPE") and seen < 20:
            nxt = node.get("refDTypep")
            if nxt is None or nxt == node.get("addr"):
                break
            if node.get("type") == "ENUMDTYPE":
                return node
            node = self.types.get(nxt)
            seen += 1
        return node

    def width(self, addr):
        node = self.resolve_type(addr)
        if node is None:
            return None
        if node.get("type") == "ENUMDTYPE":
            return self.width(node.get("refDTypep"))
        rng = node.get("range")
        if rng and ":" in rng:
            try:
                msb, lsb = (int(x) for x in rng.split(":"))
                return abs(msb - lsb) + 1
            except ValueError:
                return None
        if node.get("type") == "BASICDTYPE":
            return UNIT_WIDTH.get(node.get("keyword", node.get("name", "")), 1)
        return None

    def enum_of(self, addr):
        """{value: name} for an enum type (following typedefs), else None."""
        node = self.resolve_type(addr)
        if node is None or node.get("type") != "ENUMDTYPE":
            return None
        out = {}
        for item in as_list(node.get("itemsp")):
            vals = as_list(item.get("valuep"))
            if vals and vals[0].get("type") == "CONST":
                num = const_value(vals[0].get("name", ""))[0]
                if num is not None:
                    out[num] = item.get("name", "")
        return out

    # -- loading modules -------------------------------------------------
    def _load_module(self, node):
        mod = Module(node)
        self.modules[mod.name] = mod
        for st in as_list(node.get("stmtsp")):
            self._module_item(mod, st, "")
        for proc in mod.procs:
            self._collect_stmts(mod, proc)

    def _module_item(self, mod, st, prefix):
        if not isinstance(st, dict):
            return
        t = st.get("type")
        if t == "VAR":
            var = Var(st)
            if prefix:
                var.name = prefix + var.name
            mod.vars[var.name] = var
            mod.by_addr[var.addr] = var
            self.var_owner[var.addr] = mod
        elif t == "CELL":
            mod.cells.append(Cell(st))
        elif t == "ALWAYS":
            kind = st.get("keyword", "always")
            if kind == "cont_assign":
                kind = "assign"
            proc = self._new_proc(mod, kind, "", st)
            for item in as_list(st.get("sentreep")):
                for sen in as_list(item.get("sensesp")):
                    edge = sen.get("edgeType", "")
                    for n in iter_nodes(sen.get("sensp")):
                        if n.get("type") in ("VARREF", "VARXREF"):
                            proc.sens.append((edge, Ref(n, None)))
            proc.body = as_list(st.get("stmtsp"))
        elif t in ("INITIAL", "INITIALSTATIC", "INITIALAUTOMATIC", "FINAL"):
            kind = "final" if t == "FINAL" else "initial"
            proc = self._new_proc(mod, kind, "", st)
            proc.body = as_list(st.get("stmtsp"))
        elif t in ("TASK", "FUNC"):
            name = st.get("name", "")
            mod.funcs[name] = st
            for d in as_list(st.get("declsp")) + as_list(st.get("fvarp")):
                if isinstance(d, dict) and d.get("type") == "VAR":
                    var = Var(d, owner=name)
                    mod.locals[var.addr] = (name, var)
                    mod.by_addr[var.addr] = var
            for n in iter_nodes(st.get("stmtsp")):
                if n.get("type") == "VAR":
                    var = Var(n, owner=name)
                    mod.locals[var.addr] = (name, var)
                    mod.by_addr[var.addr] = var
            if t == "TASK":
                proc = self._new_proc(mod, "task", name, st)
                proc.body = as_list(st.get("stmtsp"))
        elif t in ("GENBLOCK", "BEGIN", "GENFOR", "GENIF", "GENCASE"):
            name = st.get("name", "")
            sub = f"{prefix}{name}." if name and t != "BEGIN" else prefix
            for key in ("stmtsp", "itemsp", "thensp", "elsesp", "genforp"):
                for item in as_list(st.get(key)):
                    self._module_item(mod, item, sub)
        elif t in ("ASSERT", "COVER", "ASSUME", "ASSERTCTL"):
            mod.assertions.append(st)

    def _new_proc(self, mod, kind, name, node):
        proc = Proc(len(self.procs), mod, kind, name, node)
        self.procs.append(proc)
        mod.procs.append(proc)
        # block-local variables
        for n in iter_nodes(node.get("stmtsp")):
            if n.get("type") == "VAR" and n.get("addr") not in mod.locals:
                var = Var(n, owner=name or "")
                mod.locals[var.addr] = (name or "", var)
                mod.by_addr[var.addr] = var
        return proc

    def make_ref(self, mod, node):
        addr = node.get("varp")
        local = mod.locals.get(addr) if node.get("type") == "VARREF" else None
        return Ref(node, local)

    def refs(self, mod, node, out=None, depth=0):
        """References in an expression; a function call counts as the
        references of its arguments plus the module variables its body reads."""
        if out is None:
            out = []
        stack = [node]
        while stack:
            cur = stack.pop()
            if isinstance(cur, list):
                stack.extend(reversed(cur))
                continue
            if not isinstance(cur, dict):
                continue
            t = cur.get("type")
            if t in ("VARREF", "VARXREF"):
                out.append(self.make_ref(mod, cur))
                continue
            if t == "FUNCREF":
                stack.append(cur.get("pinsp"))
                stack.append(cur.get("argsp"))
                fn = mod.funcs.get(cur.get("name", ""))
                if fn is not None and depth < 3:
                    for r in self.refs(mod, fn.get("stmtsp"), None, depth + 1):
                        if r.local is None:
                            out.append(r)
                continue
            for k, v in cur.items():
                if k not in DTYPE_KEYS and isinstance(v, (dict, list)):
                    stack.append(v)
        return out

    def _collect_stmts(self, mod, proc):
        def add(kind, node, targets, sources, path):
            stmt = Stmt(len(self.stmts), proc, kind, node, targets, sources, list(path))
            stmt.lines = self._span(node)
            self.stmts.append(stmt)
            proc.stmts.append(stmt)
            if node.get("addr"):
                self.stmt_by_addr[node["addr"]] = stmt
            return stmt

        def walk(nodes, path):
            for st in as_list(nodes):
                if not isinstance(st, dict):
                    continue
                t = st.get("type")
                if t in ASSIGN_TYPES:
                    lrefs = self.refs(mod, st.get("lhsp"))
                    targets = [r for r in lrefs if r.access in ("WR", "RW")]
                    sources = [r for r in lrefs if r.access == "RD"]
                    sources += self.refs(mod, st.get("rhsp"))
                    add("=" if t != "ASSIGNDLY" else "<=", st, targets, sources, path)
                elif t == "IF":
                    walk(st.get("thensp"), path + [(st, True)])
                    walk(st.get("elsesp"), path + [(st, False)])
                elif t == "CASE":
                    for item in as_list(st.get("itemsp")):
                        walk(item.get("stmtsp"), path + [(st, item)])
                elif t in ("LOOP", "WHILE", "DOWHILE", "FOR", "REPEAT", "FOREACH"):
                    walk(st.get("stmtsp"), path + [(st, "loop")])
                    walk(st.get("bodysp"), path + [(st, "loop")])
                elif t == "STMTEXPR":
                    for call in as_list(st.get("exprp")):
                        if call.get("type") == "TASKREF":
                            self._task_call(mod, proc, call, path, add)
                elif t in ("TASKREF",):
                    self._task_call(mod, proc, st, path, add)
                elif t in ("DISPLAY", "STOP", "FINISH", "CEXPR", "TEXT", "SFORMAT", "DUMPCTL",
                           "LOOPTEST", "VAR"):
                    continue
                else:
                    for key in ("stmtsp", "thensp", "elsesp", "bodysp", "itemsp"):
                        if key in st:
                            walk(st.get(key), path)

        walk(proc.body, [])

    def _task_call(self, mod, proc, call, path, add):
        task = mod.funcs.get(call.get("name", ""))
        if task is None:
            return
        ports = [d for d in as_list(task.get("declsp")) + as_list(task.get("stmtsp"))
                 if isinstance(d, dict) and d.get("type") == "VAR"
                 and d.get("direction") in ("INPUT", "OUTPUT", "INOUT")]
        args = [a for a in as_list(call.get("pinsp")) + as_list(call.get("argsp"))
                if isinstance(a, dict)]
        for port, arg in zip(ports, args):
            pref = Ref({"type": "VARREF", "name": port.get("name"), "varp": port.get("addr"),
                        "access": "WR"}, mod.locals.get(port.get("addr")))
            if port.get("direction") == "INPUT":
                add("call", arg, [pref], self.refs(mod, arg.get("exprp")), path)
            elif port.get("direction") == "OUTPUT":
                outs = [r for r in self.refs(mod, arg.get("exprp"))]
                for r in outs:
                    r.access = "WR"
                pref.access = "RD"
                add("call", arg, outs, [pref], path)

    def _span(self, node):
        loc = parse_loc(node.get("loc"))
        if loc is None:
            return None
        lo = hi = loc.line
        for n in iter_nodes(node):
            l2 = parse_loc(n.get("loc"))
            if l2 is not None and l2.fid == loc.fid:
                lo = min(lo, l2.line)
                hi = max(hi, l2.eline)
        return (loc.fid, lo, hi)

    def _find_top(self, tree):
        used = {c.modname for m in self.modules.values() for c in m.cells}
        for mod in as_list(tree.get("modulesp")):
            if isinstance(mod, dict) and mod.get("type") == "MODULE" and mod["name"] not in used:
                return mod["name"]
        return next(iter(self.modules), "")

    # -- elaboration -----------------------------------------------------
    def _elaborate(self):
        top = self.modules.get(self.top)
        if top is None:
            return
        root = Instance(top.orig if top else self.top, top, None, None)
        self.instances[root.path] = root
        todo = [root]
        while todo:
            inst = todo.pop()
            for cell in inst.module.cells:
                mod = self.modules.get(cell.modname)
                if mod is None:
                    continue
                child = Instance(f"{inst.path}.{cell.name}", mod, inst, cell)
                for v in mod.vars.values():
                    if v.vartype in ("GPARAM", "LPARAM") and v.value:
                        child.params[v.name] = v.value
                inst.children.append(child)
                self.instances[child.path] = child
                todo.append(child)
        # nets for every module-level variable of every instance
        for inst in self.instances.values():
            for var in inst.module.vars.values():
                if var.vartype in ("IFACEREF",):
                    continue
                path = f"{inst.path}.{var.name}"
                self.nets[path] = Net(path, inst, var)
            for owner, var in inst.module.locals.values():
                if owner and owner in inst.module.funcs and \
                        inst.module.funcs[owner].get("type") == "TASK":
                    path = f"{inst.path}.{owner}__Vstatic__{var.name}"
                    self.nets.setdefault(path, Net(path, inst, var))
        for inst in self.instances.values():
            self._elab_instance(inst)

    def resolve(self, ref, inst):
        """Hierarchical net name of a reference made inside `inst`."""
        if ref.local is not None:
            owner, var = ref.local
            if owner and owner in inst.module.funcs and \
                    inst.module.funcs[owner].get("type") == "TASK":
                return f"{inst.path}.{owner}__Vstatic__{var.name}"
            return None  # automatic or block-local temporary
        if not ref.dotted:
            return f"{inst.path}.{ref.name}"
        parts = ref.dotted.split(".")
        scope = inst
        while scope is not None:
            cand = f"{scope.path}.{parts[0]}"
            if cand in self.instances:
                return f"{cand}{''.join('.' + p for p in parts[1:])}.{ref.name}"
            scope = scope.parent
        if parts[0] == self.top or parts[0] in self.instances:
            return f"{ref.dotted}.{ref.name}"
        return f"{inst.path}.{ref.dotted}.{ref.name}"

    def _add_driver(self, drv):
        drv.id = len(self.drivers)
        self.drivers.append(drv)
        for t in drv.targets:
            net = self.nets.get(t)
            if net is None:
                net = self.nets[t] = Net(t, drv.inst, None)
            net.drivers.append(drv)
        for s in set(drv.sources + drv.conds + drv.clocks):
            net = self.nets.get(s)
            if net is None:
                net = self.nets[s] = Net(s, None, None)
            net.loads.append(drv)

    def cond_refs(self, mod, path):
        out = []
        for node, branch in path:
            t = node.get("type")
            if t == "IF":
                out += self.refs(mod, node.get("condp"))
            elif t == "CASE":
                out += self.refs(mod, node.get("exprp"))
                if isinstance(branch, dict):
                    out += self.refs(mod, branch.get("condsp"))
            else:
                for n in iter_nodes(node.get("stmtsp")):
                    if n.get("type") == "LOOPTEST":
                        out += self.refs(mod, n.get("condp"))
                out += self.refs(mod, node.get("condp"))
        return out

    def _elab_instance(self, inst):
        mod = inst.module
        for proc in mod.procs:
            clocks = []
            for _edge, ref in proc.sens:
                name = self.resolve(ref, inst)
                if name:
                    clocks.append(name)
            for stmt in proc.stmts:
                loc = stmt.loc
                drv = Driver(0, stmt, inst, proc.kind, loc)
                drv.targets = [n for n in (self.resolve(r, inst) for r in stmt.targets) if n]
                if not drv.targets:
                    continue
                drv.sources = _uniq(n for n in (self.resolve(r, inst) for r in stmt.sources) if n)
                drv.conds = _uniq(n for n in (self.resolve(r, inst)
                                              for r in self.cond_refs(mod, stmt.path)) if n)
                drv.clocks = clocks
                self._add_driver(drv)
        for cell in mod.cells:
            child = self.instances.get(f"{inst.path}.{cell.name}")
            if child is None:
                continue
            for pin in cell.pins:
                port = child.module.by_addr.get(pin.port_addr) or child.module.vars.get(pin.name)
                if port is None or pin.expr is None:
                    continue
                port_net = f"{child.path}.{port.name}"
                if port.vartype == "IFACEREF":
                    continue
                refs = self.refs(mod, pin.expr)
                names = _uniq(n for n in (self.resolve(r, inst) for r in refs) if n)
                if port.direction in ("INPUT", "INOUT"):
                    drv = Driver(0, None, inst, "port", pin.loc)
                    drv.targets = [port_net]
                    drv.sources = names
                    drv.text = f".{pin.name}(...) of {cell.name}"
                    self._add_driver(drv)
                if port.direction in ("OUTPUT", "INOUT"):
                    drv = Driver(0, None, inst, "port", pin.loc)
                    drv.targets = _uniq(self.resolve(r, inst) for r in refs
                                        if r.access in ("WR", "RW"))
                    drv.sources = [port_net]
                    drv.text = f".{pin.name}(...) of {cell.name}"
                    if drv.targets:
                        self._add_driver(drv)

    # -- descriptions ----------------------------------------------------
    def driver_location(self, drv):
        loc = drv.loc
        if loc is None:
            return "?"
        return f"{self.file_name(loc.fid)}:{loc.line}"

    def driver_lines(self, drv):
        if drv.stmt is not None and drv.stmt.lines:
            fid, lo, hi = drv.stmt.lines
            return fid, lo, hi
        if drv.loc is not None:
            return drv.loc.fid, drv.loc.line, drv.loc.eline
        return None

    def code_text(self, fid, lo, hi=None, max_lines=4):
        """Source lines lo..hi joined on one line, without // comments."""
        hi = max(lo, min(hi or lo, lo + max_lines - 1))
        parts = (strip_comment(self.line_text(fid, n)).strip() for n in range(lo, hi + 1))
        return " ".join(p for p in parts if p)

    def driver_text(self, drv, max_lines=3):
        span = self.driver_lines(drv)
        if span is None:
            return drv.text
        fid, lo, hi = span
        return self.code_text(fid, lo, hi, max_lines)

    def proc_label(self, proc):
        loc = proc.loc
        where = f"{self.file_name(loc.fid)}:{loc.line}" if loc else "?"
        name = f" {proc.name}" if proc.name else ""
        return f"{proc.kind}{name} @ {where}"

    def net_var(self, path):
        net = self.nets.get(path)
        return net.var if net else None


def strip_comment(line):
    """A source line without its // comment (string literals respected)."""
    quote = False
    for i, ch in enumerate(line):
        if ch == '"' and (i == 0 or line[i - 1] != "\\"):
            quote = not quote
        elif ch == "/" and not quote and line[i + 1:i + 2] == "/":
            return line[:i].rstrip()
    return line


def _uniq(items):
    seen = set()
    out = []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def const_value(text):
    """Verilator CONST name ("4'h1", "32'sh1e", "1'bx", "8'd5") -> (value, width).
    value is None for x/z or non-numeric constants."""
    if "'" not in text:
        try:
            return int(text), 32
        except ValueError:
            return None, None
    size, _, rest = text.partition("'")
    try:
        width = int(size)
    except ValueError:
        width = 32
    rest = rest.lstrip("sS")
    if not rest:
        return None, width
    base, digits = rest[0].lower(), rest[1:].replace("_", "")
    radix = {"h": 16, "b": 2, "d": 10, "o": 8}.get(base)
    if radix is None or not digits:
        return None, width
    try:
        return int(digits, radix) & ((1 << width) - 1 if width else -1), width
    except ValueError:
        return None, width
