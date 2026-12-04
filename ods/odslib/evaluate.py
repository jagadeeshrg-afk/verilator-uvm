"""Evaluate the design's expressions and processes against waveform values.

This is what lets the debugger answer "which assignment set this value, and
why": for a value change of a net it re-runs the process that drives the
net with the values the waveform recorded (the values just before a clock
edge for edge-triggered processes, the settled values for combinational
ones) and reports the assignment that ran, the if/case decisions on its
path and the values of its sources. Following the sources back in time
gives the cause chain of a value.
"""

from .netlist import ASSIGN_TYPES, as_list, const_value, iter_nodes, parse_loc
from .vcd import format_value, to_int

EDGE_POS = ("POSEDGE", "POS", "ET_POSEDGE")
EDGE_NEG = ("NEGEDGE", "NEG", "ET_NEGEDGE")
EDGE_KEYWORDS = ("always_ff", "always_latch", "always")
COMB_KINDS = ("always_comb", "assign")


def _first(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _mask(v, w):
    if v is None or not w:
        return v
    return v & ((1 << w) - 1)


def _signed(v, w):
    if v is None or not w:
        return v
    return v - (1 << w) if v & (1 << (w - 1)) else v


class Ctx:
    """Evaluation context. `before` is True (values just before `time`, what
    a clock edge samples), False (values at `time`, settled) or "race": what
    a clock edge saw when other code changed inputs in the same time step:
    flip-flop outputs before the edge, other changed signals after it, and
    combinational logic between them recomputed from those."""

    __slots__ = ("inst", "time", "before", "at_names", "env", "writes", "decisions",
                 "uncertain", "steps", "race_cache", "raced", "visiting")

    def __init__(self, inst, time, before, at_names=()):
        self.inst = inst
        self.time = time
        self.before = before
        self.at_names = set(at_names)  # read with post-edge values (clock, reset)
        self.env = {}
        self.writes = {}
        self.decisions = []
        self.uncertain = False
        self.steps = 0
        self.race_cache = {}
        self.raced = set()  # inputs read with their new values in race mode
        self.visiting = set()


class Evaluator:
    def __init__(self, design, wave):
        self.d = design
        self.w = wave
        self._drv_index = None
        self._runs = {}

    # -- values ------------------------------------------------------------
    def raw(self, name, time, before=False):
        sig = self.w.find(name) if name else None
        if sig is None:
            return None
        return sig.trace.before(time) if before else sig.trace.at(time)

    def enum_for(self, name):
        net = self.d.nets.get(name)
        if net is not None and net.var is not None:
            return self.d.enum_of(net.var.dtype)
        return None

    def show(self, name, raw):
        sig = self.w.find(name)
        width = sig.width if sig else (len(raw) if raw else 1)
        return format_value(raw, width, enum=self.enum_for(name))

    def driver_for(self, stmt, inst):
        if self._drv_index is None:
            self._drv_index = {}
            for drv in self.d.drivers:
                if drv.stmt is not None:
                    self._drv_index[(drv.stmt.id, drv.inst.path)] = drv
        return self._drv_index.get((stmt.id, inst.path))

    # -- expressions ---------------------------------------------------------
    def eval(self, node, ctx):
        node = _first(node)
        if not isinstance(node, dict):
            return None, None
        t = node.get("type")
        w = self.d.width(node.get("dtypep"))
        if t == "CONST":
            v, cw = const_value(node.get("name", ""))
            return v, cw or w
        if t in ("VARREF", "VARXREF"):
            return self._read(node, ctx, w)
        op = getattr(self, "_op_" + t, None)
        if op is None:
            return None, w
        return op(node, ctx, w)

    def _key(self, node, ctx):
        ref = self.d.make_ref(ctx.inst.module, node)
        if ref.local is not None:
            name = self.d.resolve(ref, ctx.inst)
            return ("L", ref.addr), name
        name = self.d.resolve(ref, ctx.inst)
        return name, name

    def _race_read(self, name, ctx, w):
        """Value of a net as a clock edge saw it when inputs changed in the
        same time step (see Ctx)."""
        if name in ctx.race_cache:
            return ctx.race_cache[name]
        sig = self.w.find(name)
        net = self.d.nets.get(name)
        drivers = net.drivers if net is not None else []
        kinds = {d.kind for d in drivers}
        result = None
        if drivers and kinds <= {"always_comb", "assign", "port"} and name not in ctx.visiting \
                and len(ctx.visiting) < 64:
            ctx.visiting.add(name)
            drv = drivers[0]
            if drv.kind == "port" and len(drivers) == 1 and len(drv.sources) == 1:
                result = self._race_read(drv.sources[0], ctx, w)
            elif drv.stmt is not None:
                sub = Ctx(drv.inst, ctx.time, "race", ctx.at_names)
                sub.race_cache, sub.raced, sub.visiting = ctx.race_cache, ctx.raced, ctx.visiting
                sub.steps = ctx.steps
                self.run(drv.stmt.proc.body, sub)
                ctx.steps = sub.steps
                hit = sub.writes.get(name)
                if hit is not None and hit[2] is not None and hit[2][0] is not None:
                    result = hit[2]
            ctx.visiting.discard(name)
        if result is None and sig is not None:
            flop = bool(kinds & {"always_ff", "always_latch"})
            if flop or name in ctx.at_names or not sig.trace.changed_at(ctx.time):
                raw = sig.trace.before(ctx.time) if (flop and name not in ctx.at_names) \
                    else sig.trace.at(ctx.time)
            else:
                raw = sig.trace.at(ctx.time)  # changed in this time step: new value
                ctx.raced.add(name)
            result = (to_int(raw), w or sig.width)
        if result is None:
            result = (None, w)
        ctx.race_cache[name] = result
        return result

    def _read(self, node, ctx, w):
        key, name = self._key(node, ctx)
        if key in ctx.env:
            return ctx.env[key]
        if name and ctx.before == "race" and key == name:
            return self._race_read(name, ctx, w)
        if name:
            before = ctx.before and name not in ctx.at_names
            raw = self.raw(name, ctx.time, before)
            if raw is not None:
                sig = self.w.find(name)
                return to_int(raw), w or sig.width
        var = ctx.inst.module.by_addr.get(node.get("varp"))
        if var is not None and var.value:
            return const_value(var.value)[0], w
        return None, w

    def _two(self, node, ctx):
        a, aw = self.eval(node.get("lhsp"), ctx)
        b, bw = self.eval(node.get("rhsp"), ctx)
        return a, aw, b, bw

    def _cmp(self, node, ctx, fn, signed=False):
        a, aw, b, bw = self._two(node, ctx)
        if a is None or b is None:
            return None, 1
        if signed:
            a, b = _signed(a, aw), _signed(b, bw)
        return int(fn(a, b)), 1

    def _op_EQ(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a == b)

    _op_EQCASE = _op_EQWILD = _op_EQ

    def _op_NEQ(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a != b)

    _op_NEQCASE = _op_NEQWILD = _op_NEQ

    def _op_LT(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a < b)

    def _op_LTE(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a <= b)

    def _op_GT(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a > b)

    def _op_GTE(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a >= b)

    def _op_LTS(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a < b, True)

    def _op_LTES(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a <= b, True)

    def _op_GTS(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a > b, True)

    def _op_GTES(self, n, c, w):
        return self._cmp(n, c, lambda a, b: a >= b, True)

    def _op_AND(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a == 0 or b == 0:
            return 0, w
        if a is None or b is None:
            return None, w
        return _mask(a & b, w), w

    def _op_OR(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        full = (1 << w) - 1 if w else None
        if full is not None and (a == full or b == full):
            return full, w
        if a is None or b is None:
            return None, w
        return _mask(a | b, w), w

    def _op_XOR(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        return (None if a is None or b is None else _mask(a ^ b, w)), w

    def _op_LOGAND(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a == 0 or b == 0:
            return 0, 1
        if a is None or b is None:
            return None, 1
        return 1, 1

    def _op_LOGOR(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a or b:
            return 1, 1
        if a is None or b is None:
            return None, 1
        return 0, 1

    def _op_LOGIF(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a == 0 or b:
            return 1, 1
        return (None if a is None or b is None else 0), 1

    def _op_LOGNOT(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else int(a == 0)), 1

    def _op_NOT(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        w = w or aw
        return (None if a is None else _mask(~a, w)), w

    def _op_NEGATE(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        w = w or aw
        return (None if a is None else _mask(-a, w)), w

    def _arith(self, n, c, w, fn):
        a, aw, b, bw = self._two(n, c)
        if a is None or b is None:
            return None, w
        try:
            return _mask(fn(a, b), w or max(aw or 0, bw or 0)), w
        except (ZeroDivisionError, ValueError, OverflowError):
            return None, w

    def _op_ADD(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a + b)

    def _op_SUB(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a - b)

    def _op_MUL(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a * b)

    _op_MULS = _op_MUL

    def _op_DIV(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a // b)

    def _op_MODDIV(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a % b)

    def _op_SHIFTL(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a << b if b < 4096 else 0)

    def _op_SHIFTR(self, n, c, w):
        return self._arith(n, c, w, lambda a, b: a >> b)

    def _op_SHIFTRS(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a is None or b is None:
            return None, w
        return _mask(_signed(a, w or aw) >> b, w), w

    def _op_REDOR(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else int(a != 0)), 1

    def _op_REDAND(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        if a is None or not aw:
            return None, 1
        return int(a == (1 << aw) - 1), 1

    def _op_REDXOR(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else bin(a).count("1") & 1), 1

    def _op_ONEHOT(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else int(bin(a).count("1") == 1)), 1

    def _op_ONEHOT0(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else int(bin(a).count("1") <= 1)), 1

    def _op_COUNTONES(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return (None if a is None else bin(a).count("1")), w

    def _op_ISUNKNOWN(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return int(a is None), 1

    def _op_COND(self, n, c, w):
        cond, _ = self.eval(n.get("condp"), c)
        if cond is None:
            a, _ = self.eval(n.get("thenp"), c)
            b, _ = self.eval(n.get("elsep"), c)
            return (a if a == b else None), w
        return self.eval(n.get("thenp") if cond else n.get("elsep"), c)[0], w

    _op_CONDBOUND = _op_COND

    def _op_SEL(self, n, c, w):
        a, aw = self.eval(n.get("fromp"), c)
        lsb, _ = self.eval(n.get("lsbp"), c)
        if a is None or lsb is None:
            return None, w
        if w is None:
            wid, _ = self.eval(n.get("widthp"), c)
            w = wid
        return _mask(a >> lsb, w), w

    def _op_EXTEND(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return _mask(a, w), w or aw

    def _op_EXTENDS(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        if a is None:
            return None, w
        return _mask(_signed(a, aw), w), w

    def _op_CCAST(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        return _mask(a, w), w or aw

    _op_CAST = _op_CASTSIZE = _op_CCAST

    def _op_SAMPLED(self, n, c, w):
        return self.eval(n.get("exprp"), c)

    def _op_CONCAT(self, n, c, w):
        a, aw, b, bw = self._two(n, c)
        if a is None or b is None or not bw:
            return None, w or ((aw or 0) + (bw or 0))
        return (a << bw) | b, w or (aw or 0) + bw

    def _op_REPLICATE(self, n, c, w):
        a, aw = self.eval(n.get("lhsp"), c)
        k, _ = self.eval(n.get("rhsp"), c)
        if a is None or k is None or not aw:
            return None, w
        out = 0
        for _ in range(k):
            out = (out << aw) | a
        return out, w or aw * k

    def _op_FUNCREF(self, n, c, w):
        fn = c.inst.module.funcs.get(n.get("name", ""))
        if fn is None or fn.get("type") != "FUNC":
            return None, w
        sub = Ctx(c.inst, c.time, c.before, c.at_names)
        sub.steps = c.steps
        ports = [d for d in as_list(fn.get("declsp")) + as_list(fn.get("stmtsp"))
                 if isinstance(d, dict) and d.get("type") == "VAR"]
        ret = None
        inputs = []
        for d in ports:
            if d.get("name") == fn.get("name") or d.get("isFuncReturn"):
                ret = d
            elif d.get("direction") in ("INPUT", "INOUT"):
                inputs.append(d)
        if ret is None:
            for d in as_list(fn.get("fvarp")):
                ret = d
        args = [a for a in as_list(n.get("pinsp")) + as_list(n.get("argsp")) if isinstance(a, dict)]
        for port, arg in zip(inputs, args):
            sub.env[("L", port.get("addr"))] = self.eval(arg.get("exprp"), c)
        self.run(fn.get("stmtsp"), sub)
        c.steps = sub.steps
        if sub.uncertain:
            c.uncertain = True
        if ret is None:
            return None, w
        val = sub.env.get(("L", ret.get("addr")), (None, w))
        return _mask(val[0], w), w

    # -- statements ----------------------------------------------------------
    def run(self, nodes, ctx):
        for st in as_list(nodes):
            if not isinstance(st, dict):
                continue
            ctx.steps += 1
            if ctx.steps > 20000:
                ctx.uncertain = True
                return
            t = st.get("type")
            if t in ASSIGN_TYPES:
                self._assign(st, ctx)
            elif t == "IF":
                cond, _ = self.eval(st.get("condp"), ctx)
                if cond is None:
                    ctx.uncertain = True
                    cond = 0
                ctx.decisions.append((st, bool(cond)))
                self.run(st.get("thensp") if cond else st.get("elsesp"), ctx)
                ctx.decisions.pop()
            elif t == "CASE":
                self._case(st, ctx)
            elif t in ("BEGIN", "INITIALAUTOMATICSTMT", "INITIALSTATIC"):
                self.run(st.get("stmtsp"), ctx)
            elif t in ("LOOP", "WHILE", "DOWHILE", "FOR", "REPEAT", "FOREACH", "JUMPBLOCK",
                       "JUMPGO", "DELAY", "EVENTCONTROL", "TIMINGCONTROL", "WAIT", "FORK"):
                ctx.uncertain = True
            # displays, assertion checks, calls for side effects: no effect here

    def _assign(self, st, ctx):
        val = self.eval(st.get("rhsp"), ctx)
        lhs = _first(st.get("lhsp"))
        stmt = self.d.stmt_by_addr.get(st.get("addr"))
        for n in iter_nodes(lhs):
            if n.get("type") not in ("VARREF", "VARXREF") or n.get("access") not in ("WR", "RW"):
                continue
            key, name = self._key(n, ctx)
            whole = n is lhs
            stored = val if whole else (None, None)
            if st.get("type") != "ASSIGNDLY":
                ctx.env[key] = stored
            ctx.writes[name or key] = (stmt, list(ctx.decisions), stored)

    def _case(self, st, ctx):
        val, _ = self.eval(st.get("exprp"), ctx)
        if val is None:
            ctx.uncertain = True
        chosen = default = None
        for item in as_list(st.get("itemsp")):
            conds = as_list(item.get("condsp"))
            if not conds:
                default = item
                continue
            for cnode in conds:
                cv, _ = self.eval(cnode, ctx)
                if val is not None and cv is not None and cv == val:
                    chosen = item
                    break
            if chosen is not None:
                break
        chosen = chosen if chosen is not None else default
        if chosen is not None:
            ctx.decisions.append((st, chosen))
            self.run(chosen.get("stmtsp"), ctx)
            ctx.decisions.pop()

    # -- which assignment set a value ----------------------------------------
    def clock_edge(self, proc, inst, time):
        """Name of the sensitivity signal with an active edge at `time`."""
        for edge, ref in proc.sens:
            name = self.d.resolve(ref, inst)
            sig = self.w.find(name) if name else None
            if sig is None or not sig.trace.changed_at(time):
                continue
            b, a = sig.trace.before(time), sig.trace.at(time)
            if b is None:  # the value the dump starts with is no edge
                continue
            e = (edge or "").upper()
            if e in EDGE_POS and not (a == "1" and b != "1"):
                continue
            if e in EDGE_NEG and not (a == "0" and b != "0"):
                continue
            return name
        return None

    def causes(self, net_name, time):
        """All assignments that may have set the value `net_name` has at
        `time`. Returns (change_time, [cause dicts]); each cause has the
        driver, the decisions on its path, how it was found ('run': the
        process was re-run and this assignment executed; 'value': a
        timing-controlled process whose assignment gives the value; 'only':
        the only driver) and whether the edge sampled earlier values."""
        net = self.d.nets.get(net_name)
        sig = self.w.find(net_name)
        te = sig.trace.last_change(time) if sig else time
        if te is None:
            te = 0
        raw = sig.trace.at(te) if sig else None
        if net is None or not net.drivers:
            return te, []
        groups = {}
        out = []
        for drv in net.drivers:
            if drv.stmt is None or drv.kind == "assign":
                out.append({"driver": drv, "decisions": [], "how": "only" if len(net.drivers) == 1
                            else "wire", "sampled": False, "clock": None})
                continue
            groups.setdefault((drv.stmt.proc.id, drv.inst.path), []).append(drv)
        for (pid, _path), drvs in groups.items():
            proc = self.d.procs[pid]
            inst = drvs[0].inst
            edge_proc = bool(proc.sens) and proc.kind in EDGE_KEYWORDS
            if edge_proc:
                clk = self.clock_edge(proc, inst, te)
                if clk is None:
                    continue
                # only the signal whose edge started the process is read with
                # its new value; an asynchronous reset tested in the body is
                # sampled like data unless its own edge is the trigger
                at_names = [clk]
                found = self._run_for(proc, inst, net_name, te, True, at_names)
                race = None
                if found is not None and _matches(found[2], raw) is False:
                    # The values from before the edge do not give the new
                    # value. If the inputs that changed in the same time
                    # step do (with their new values, and the logic between
                    # them and the flip-flop recomputed), the code that
                    # changed them raced with the clock edge.
                    ctx = Ctx(inst, te, "race", at_names)
                    self.run(proc.body, ctx)
                    hit = ctx.writes.get(net_name)
                    if hit is not None and _matches(hit[2], raw):
                        found = (hit[0], hit[1], hit[2], ctx.uncertain)
                        race = sorted(ctx.raced)
                if found is None:
                    continue
                stmt, decisions, val, unsure = found
                drv = self.driver_for(stmt, inst) if stmt else None
                if drv is None:
                    continue
                out.append({"driver": drv, "decisions": decisions, "sampled": True,
                            "race": race, "clock": clk,
                            "how": "race" if race else "run" if not unsure else "run?",
                            "value_ok": _matches(val, raw)})
            elif proc.kind in COMB_KINDS or (proc.kind == "always" and not proc.sens
                                             and not _has_timing(proc)):
                found = self._run_for(proc, inst, net_name, te, False, ())
                if found is None:
                    continue
                stmt, decisions, val, unsure = found
                drv = self.driver_for(stmt, inst) if stmt else None
                if drv is None:
                    continue
                out.append({"driver": drv, "decisions": decisions, "sampled": False, "clock": None,
                            "how": "run" if not unsure else "run?",
                            "value_ok": _matches(val, raw)})
            else:
                # Timing-controlled code (initial blocks, tasks, always with
                # delays): cannot be re-run from one time point. Keep the
                # assignments whose right-hand side gives the new value.
                for drv in drvs:
                    ctx = Ctx(inst, te, False)
                    val = self.eval(drv.stmt.node.get("rhsp") or drv.stmt.node.get("exprp"), ctx)
                    if _matches(val, raw):
                        out.append({"driver": drv, "decisions": [], "sampled": False,
                                    "clock": None, "how": "value", "value_ok": True})
        return te, out

    def _run_for(self, proc, inst, net_name, te, before, at_names):
        # One run of a process gives the writes of all its targets; nets of
        # the same process usually change together, so keep the last runs.
        key = (proc.id, inst.path, te, before)
        hit = self._runs.get(key)
        if hit is None:
            ctx = Ctx(inst, te, before, at_names)
            self.run(proc.body, ctx)
            hit = (ctx.writes, ctx.uncertain)
            if len(self._runs) > 4096:
                self._runs.clear()
            self._runs[key] = hit
        writes, uncertain = hit
        found = writes.get(net_name)
        if found is None:
            return None
        stmt, decisions, val = found
        return stmt, decisions, val, uncertain

    # -- descriptions --------------------------------------------------------
    def decision_text(self, node, branch, inst, time, before, at_names=()):
        """Source text of an if/case decision, the values of the signals it
        reads, and the line of the branch that was taken."""
        d = self.d
        t = node.get("type")
        if t == "IF":
            span = _span_of(d, node.get("condp"))
            loc = parse_loc(node.get("loc"))
            fid = loc.fid if loc else None
            text = _lines(d, fid, loc.line if loc else 0, span[1] if span else 0)
            stmts = as_list(node.get("thensp") if branch else node.get("elsesp"))
            names = [d.resolve(r, inst) for r in d.refs(inst.module, node.get("condp"))]
        else:
            loc = parse_loc(node.get("loc"))
            fid = loc.fid if loc else None
            text = _lines(d, fid, loc.line if loc else 0, loc.line if loc else 0)
            stmts = as_list(branch.get("stmtsp")) if isinstance(branch, dict) else []
            names = [d.resolve(r, inst) for r in d.refs(inst.module, node.get("exprp"))]
        first = stmts[0] if stmts else None
        floc = parse_loc(first.get("loc")) if isinstance(first, dict) else None
        target_line = None
        if floc is not None:
            sp = _span_of(d, first)
            target_line = sp[0] if sp else floc.line
        values = []
        for name in dict.fromkeys(n for n in names if n):
            raw = self.raw(name, time, before and name not in at_names)
            values.append((name, self.show(name, raw)))
        return {"text": text, "line": loc.line if loc else None,
                "file": d.file_name(fid) if fid else "", "branch_line": target_line,
                "values": values}


def _matches(val, raw):
    if val is None or raw is None:
        return None
    v = val[0] if isinstance(val, tuple) else val
    r = to_int(raw)
    if v is None or r is None:
        return None
    return v == r


def _has_timing(proc):
    for n in iter_nodes(proc.body):
        if n.get("type") in ("DELAY", "EVENTCONTROL", "TIMINGCONTROL", "WAIT"):
            return True
    return False


def _span_of(design, node):
    node = _first(node)
    if not isinstance(node, dict):
        return None
    lo = hi = None
    for n in iter_nodes(node):
        loc = parse_loc(n.get("loc"))
        if loc is None:
            continue
        lo = loc.line if lo is None else min(lo, loc.line)
        hi = loc.eline if hi is None else max(hi, loc.eline)
    return (lo, hi) if lo is not None else None


def _lines(design, fid, lo, hi):
    if fid is None or not lo:
        return ""
    return design.code_text(fid, lo, hi, 5)
