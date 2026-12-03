"""Concurrent assertions: find them in the sources, match the failures in the
simulation log, and evaluate every attempt from the waveform.

The evaluator covers the common property forms:
    [@(posedge clk)] [disable iff (expr)]  seq  [ |-> | |=>  seq ]
where seq is a boolean, or booleans joined by ##N / ##[m:n] / ##[m:$]
delays. Booleans use SystemVerilog operators and $rose, $fell, $stable,
$changed, $past, $onehot, $onehot0, $countones, $isunknown. Values are
sampled just before each clock edge, as the standard says. Properties
outside these forms are listed with their log failures only.
"""

import json
import os
import re

from .netlist import const_value, as_list

TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<str>"(?:\\.|[^"\\])*")
  | (?P<num>\d*'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|'[01xXzZ]|\d[\d_]*)
  | (?P<id>\$?[A-Za-z_][A-Za-z0-9_$]*(?:::[A-Za-z_][A-Za-z0-9_$]*)?)
  | (?P<op>\|->|\|=>|\#\#|===|!==|==|!=|<=|>=|&&|\|\||<<<|>>>|<<|>>|~&|~\||~\^|\^~|[-+*/%!~&|^<>?:()\[\]{},;.@=\#])
""", re.X)

LOG_LINE = re.compile(r"^\[(\d+)\] %(Error|Warning|Fatal|Info)(?:-[A-Z]+)?: "
                      r"([^:\s]+):(\d+): (?:Assertion failed in (\S+): )?(.*)$")


def strip_comments(text):
    """Remove comments, keeping line breaks so line numbers stay right."""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("\n" * text.count("\n", i, j))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def tokenize(text):
    toks = []
    line = 1
    for m in TOKEN.finditer(text):
        kind = m.lastgroup
        val = m.group()
        if kind == "ws":
            line += val.count("\n")
            continue
        toks.append((kind, val, line))
        line += val.count("\n")
    return toks


# -- finding assertions -------------------------------------------------------
def find_assertions(text):
    """Concurrent assertion statements in a source text: kind, label, the
    property tokens, the fail message, first and last line."""
    toks = tokenize(strip_comments(text))
    out = []
    i = 0
    n = len(toks)
    while i < n:
        kind, val, line = toks[i]
        if kind == "id" and val in ("assert", "assume", "cover") and i + 2 < n \
                and toks[i + 1][1] == "property" and toks[i + 2][1] == "(":
            label = ""
            first_line = line
            if i >= 2 and toks[i - 1][1] == ":" and toks[i - 2][0] == "id":
                label = toks[i - 2][1]
                first_line = toks[i - 2][2]
            depth = 0
            j = i + 2
            while j < n:
                if toks[j][1] == "(":
                    depth += 1
                elif toks[j][1] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            prop = toks[i + 3:j]
            # action block: up to the ';' that ends the statement
            k = j + 1
            depth = 0
            msg = ""
            while k < n:
                v = toks[k][1]
                if v in ("begin", "(", "{"):
                    depth += 1
                elif v in ("end", ")", "}"):
                    depth -= 1
                elif toks[k][0] == "str" and not msg:
                    msg = toks[k][1][1:-1]
                if v == ";" and depth <= 0:
                    break
                k += 1
            last_line = toks[min(k, n - 1)][2]
            if not label and msg:
                m = re.match(r"\s*([A-Za-z_][\w.]*)\s*:", msg)
                if m:
                    label = m.group(1)
            out.append({"kind": val, "label": label, "tokens": prop, "message": msg,
                        "line": first_line, "eline": last_line,
                        "text": " ".join(t[1] for t in prop)})
            i = k + 1
            continue
        i += 1
    return out


# -- property parser ----------------------------------------------------------
class ParseError(Exception):
    pass


class Parser:
    def __init__(self, toks):
        self.t = [(k, v) for k, v, _l in toks]
        self.i = 0

    def peek(self, off=0):
        j = self.i + off
        return self.t[j][1] if j < len(self.t) else None

    def take(self, want=None):
        if self.i >= len(self.t):
            raise ParseError("unexpected end")
        k, v = self.t[self.i]
        if want is not None and v != want:
            raise ParseError(f"expected {want!r}, got {v!r}")
        self.i += 1
        return v

    def prop(self):
        clock = edge = None
        disable = None
        if self.peek() == "@":
            self.take("@")
            self.take("(")
            edge = "posedge"
            if self.peek() in ("posedge", "negedge", "edge"):
                edge = self.take()
            clock = self.expr()
            self.take(")")
        if self.peek() == "disable":
            self.take("disable")
            self.take("iff")
            self.take("(")
            disable = self.expr()
            self.take(")")
        if self.peek() == "not":
            raise ParseError("'not' properties are not evaluated")
        ante = self.seq()
        op = None
        cons = None
        if self.peek() in ("|->", "|=>"):
            op = self.take()
            cons = self.seq()
        if self.i != len(self.t):
            raise ParseError(f"unsupported property syntax at {self.peek()!r}")
        return {"clock": clock, "edge": edge, "disable": disable, "ante": ante, "op": op,
                "cons": cons}

    def seq(self):
        items = []
        lo = hi = 0
        if self.peek() == "##":
            lo, hi = self.delay()
        if self.peek() == "(" and self._paren_has_delay():
            self.take("(")
            inner = self.seq()
            self.take(")")
            inner[0] = (inner[0][0] + lo, _add(inner[0][1], hi), inner[0][2])
            items.extend(inner)
        else:
            items.append((lo, hi, self.expr()))
        while self.peek() == "##":
            lo, hi = self.delay()
            items.append((lo, hi, self.expr()))
        if self.peek() in ("[*", "throughout", "within", "intersect", "and", "or"):
            raise ParseError(f"sequence operator {self.peek()!r} is not evaluated")
        return items

    def _paren_has_delay(self):
        depth = 0
        j = self.i
        while j < len(self.t):
            v = self.t[j][1]
            if v == "(":
                depth += 1
            elif v == ")":
                depth -= 1
                if depth == 0:
                    return False
            elif v == "##" and depth == 1:
                return True
            j += 1
        return False

    def delay(self):
        self.take("##")
        if self.peek() == "[":
            self.take("[")
            lo = self.expr()
            self.take(":")
            hi = "$" if self.peek() == "$" else None
            if hi:
                self.take("$")
            else:
                hi = self.expr()
            self.take("]")
            return lo, hi
        if self.peek() == "(":
            self.take("(")
            v = self.expr()
            self.take(")")
            return v, v
        v = self.primary()
        return v, v

    # expressions: precedence climbing
    BINARY = [("||",), ("&&",), ("|",), ("^", "~^", "^~"), ("&",), ("==", "!=", "===", "!=="),
              ("<", "<=", ">", ">="), ("<<", ">>", "<<<", ">>>"), ("+", "-"), ("*", "/", "%")]

    def expr(self):
        c = self.binary(0)
        if self.peek() == "?":
            self.take("?")
            a = self.expr()
            self.take(":")
            b = self.expr()
            return ("cond", c, a, b)
        return c

    def binary(self, level):
        if level >= len(self.BINARY):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek() in self.BINARY[level]:
            op = self.take()
            right = self.binary(level + 1)
            left = ("bin", op, left, right)
        return left

    def unary(self):
        if self.peek() in ("!", "~", "-", "&", "|", "^", "~&", "~|", "~^"):
            op = self.take()
            return ("un", op, self.unary())
        return self.primary()

    def primary(self):
        k, v = self.t[self.i] if self.i < len(self.t) else (None, None)
        if v is None:
            raise ParseError("unexpected end")
        if v == "(":
            self.take("(")
            e = self.expr()
            self.take(")")
            return self.postfix(e)
        if v == "{":
            self.take("{")
            items = [self.expr()]
            while self.peek() == ",":
                self.take(",")
                items.append(self.expr())
            self.take("}")
            return ("cat", items)
        if k == "num":
            self.take()
            return ("num",) + _sv_number(v)
        if k == "id":
            self.take()
            if v.startswith("$"):
                args = []
                if self.peek() == "(":
                    self.take("(")
                    if self.peek() != ")":
                        args.append(self.expr())
                        while self.peek() == ",":
                            self.take(",")
                            args.append(self.expr())
                    self.take(")")
                return ("call", v, args)
            name = v
            while self.peek() == "." and self.i + 1 < len(self.t) and self.t[self.i + 1][0] == "id":
                self.take(".")
                name += "." + self.take()
            return self.postfix(("id", name))
        raise ParseError(f"unexpected {v!r}")

    def postfix(self, e):
        while self.peek() == "[":
            self.take("[")
            msb = self.expr()
            lsb = msb
            if self.peek() == ":":
                self.take(":")
                lsb = self.expr()
            self.take("]")
            e = ("sel", e, msb, lsb)
        return e


def _add(a, b):
    if a == "$" or b == "$":
        return "$"
    return ("bin", "+", a, b) if not (isinstance(a, int) and isinstance(b, int)) else a + b


def _sv_number(text):
    t = text.replace("_", "")
    if t.startswith("'") and len(t) == 2:
        return (None if t[1] in "xXzZ" else int(t[1]), None)
    if "'" in t:
        size, rest = t.split("'", 1)
        rest = rest.lstrip("sS")
        base = {"b": 2, "o": 8, "d": 10, "h": 16}[rest[0].lower()]
        digits = rest[1:]
        if any(c in "xXzZ?" for c in digits):
            return (None, int(size) if size else 32)
        return (int(digits, base), int(size) if size else 32)
    return (int(t), 32)


# -- evaluation ---------------------------------------------------------------
class PropEval:
    """Evaluates one parsed property in one instance over the clock ticks."""

    def __init__(self, design, wave, inst, prop):
        self.d = design
        self.w = wave
        self.inst = inst
        self.p = prop
        self.consts = {}
        self.signals = []
        clk = prop["clock"]
        if clk is None or clk[0] != "id":
            raise ParseError("needs a clock: @(posedge clk)")
        sig = self.lookup(clk[1])
        if sig is None:
            raise ParseError(f"clock {clk[1]} is not in the waveform")
        self.clock_sig = sig
        want = "1" if prop["edge"] != "negedge" else "0"
        tr = sig.trace
        # every stored change to `want` is an edge, except the initial value
        self.ticks = [t for i, (t, v) in enumerate(zip(tr.times, tr.values))
                      if v == want and (i > 0 or t > 0)]
        self.cache = {}

    def lookup(self, name):
        path = f"{self.inst.path}.{name}"
        sig = self.w.find(path)
        if sig is not None:
            if path not in self.signals:
                self.signals.append(path)
            return sig
        return None

    def const(self, name):
        if name in self.consts:
            return self.consts[name]
        val = None
        if "::" in name:
            pkg, item = name.split("::", 1)
            mod = self.d.modules.get(pkg)
            if mod and item in mod.vars and mod.vars[item].value:
                val = const_value(mod.vars[item].value)
            if val is None:
                val = self._enum_item(item)
        else:
            mod = self.inst.module
            v = mod.vars.get(name)
            if v is not None and v.value:
                val = const_value(v.value)
            if val is None:
                val = self._enum_item(name)
        self.consts[name] = val
        return val

    def _enum_item(self, name):
        for node in self.d.types.values():
            if node.get("type") == "ENUMITEM" and node.get("name") == name:
                vals = as_list(node.get("valuep"))
                if vals and vals[0].get("type") == "CONST":
                    return const_value(vals[0].get("name", ""))
        return None

    def sample(self, sig, k):
        """Value of a signal sampled at tick k (just before the edge)."""
        if k < 0:
            return None, sig.width
        raw = sig.trace.before(self.ticks[k])
        if raw is None or "x" in raw or "z" in raw or raw[0] in "rs":
            return None, sig.width
        return int(raw, 2), sig.width

    def ev(self, e, k):
        kind = e[0]
        if kind == "num":
            return e[1], e[2]
        if kind == "id":
            sig = self.lookup(e[1])
            if sig is not None:
                return self.sample(sig, k)
            c = self.const(e[1])
            if c is not None:
                return c
            raise ParseError(f"unknown name {e[1]}")
        if kind == "un":
            a, w = self.ev(e[2], k)
            if a is None:
                return None, w
            op = e[1]
            mask = (1 << w) - 1 if w else -1
            if op == "!":
                return int(a == 0), 1
            if op == "~":
                return ~a & mask, w
            if op == "-":
                return -a & mask, w
            if op == "&":
                return int(a == mask), 1
            if op == "|":
                return int(a != 0), 1
            if op == "^":
                return bin(a).count("1") & 1, 1
            if op == "~&":
                return int(a != mask), 1
            if op == "~|":
                return int(a == 0), 1
            return None, w
        if kind == "bin":
            op = e[1]
            a, aw = self.ev(e[2], k)
            if op == "&&" and a == 0:
                return 0, 1
            if op == "||" and a:
                return 1, 1
            b, bw = self.ev(e[3], k)
            if op == "&&":
                return (None if a is None or b is None else int(bool(a and b))) if b != 0 else 0, 1
            if op == "||":
                return (None if a is None or b is None else int(bool(a or b))) if not b else 1, 1
            if a is None or b is None:
                return None, max(aw or 1, bw or 1)
            w = max(aw or 1, bw or 1)
            mask = (1 << w) - 1
            res = {"|": lambda: (a | b, w), "&": lambda: (a & b, w), "^": lambda: (a ^ b, w),
                   "==": lambda: (int(a == b), 1), "!=": lambda: (int(a != b), 1),
                   "===": lambda: (int(a == b), 1), "!==": lambda: (int(a != b), 1),
                   "<": lambda: (int(a < b), 1), "<=": lambda: (int(a <= b), 1),
                   ">": lambda: (int(a > b), 1), ">=": lambda: (int(a >= b), 1),
                   "<<": lambda: ((a << b) & mask, w), ">>": lambda: (a >> b, w),
                   "+": lambda: ((a + b) & mask, w), "-": lambda: ((a - b) & mask, w),
                   "*": lambda: ((a * b) & mask, w),
                   "/": lambda: ((a // b) if b else None, w),
                   "%": lambda: ((a % b) if b else None, w)}.get(op)
            if res is None:
                return None, w
            return res()
        if kind == "cond":
            c, _ = self.ev(e[1], k)
            if c is None:
                return None, None
            return self.ev(e[2] if c else e[3], k)
        if kind == "cat":
            val, width = 0, 0
            for item in e[1]:
                v, w = self.ev(item, k)
                if v is None or not w:
                    return None, None
                val = (val << w) | v
                width += w
            return val, width
        if kind == "sel":
            a, w = self.ev(e[1], k)
            msb, _ = self.ev(e[2], k)
            lsb, _ = self.ev(e[3], k)
            if a is None or msb is None or lsb is None:
                return None, None
            sw = abs(msb - lsb) + 1
            return (a >> min(msb, lsb)) & ((1 << sw) - 1), sw
        if kind == "call":
            return self.call(e[1], e[2], k)
        raise ParseError(f"cannot evaluate {kind}")

    def call(self, fn, args, k):
        if fn in ("$rose", "$fell", "$stable", "$changed"):
            a, w = self.ev(args[0], k)
            b, _ = self.ev(args[0], k - 1) if k > 0 else (None, w)
            if a is None:
                return None, 1
            prev = b or 0  # before the first tick, and x, count as 0 (as Verilator)
            if fn == "$rose":
                return int((a & 1) == 1 and (prev & 1) == 0), 1
            if fn == "$fell":
                return int((a & 1) == 0 and (prev & 1) == 1), 1
            if fn == "$stable":
                return (None if a is None or b is None else int(a == b)), 1
            return (None if a is None or b is None else int(a != b)), 1
        if fn == "$past":
            n = 1
            if len(args) > 1:
                n, _ = self.ev(args[1], k)
            return self.ev(args[0], k - (n or 1))
        if fn == "$sampled":
            return self.ev(args[0], k)
        if fn in ("$onehot", "$onehot0", "$countones"):
            a, w = self.ev(args[0], k)
            if a is None:
                return None, 1
            c = bin(a).count("1")
            return (int(c == 1), 1) if fn == "$onehot" else \
                (int(c <= 1), 1) if fn == "$onehot0" else (c, 32)
        if fn == "$isunknown":
            a, w = self.ev(args[0], k)
            return int(a is None), 1
        raise ParseError(f"{fn} is not evaluated")

    def truth(self, e, k):
        v, _ = self.ev(e, k)
        return bool(v) if v is not None else None

    def disabled(self, k):
        if self.p["disable"] is None:
            return False
        # disable iff uses current values: at the edge itself
        save = self.sample
        try:
            self.sample = self._current
            v = self.truth(self.p["disable"], k)
        finally:
            self.sample = save
        return bool(v)

    def _current(self, sig, k):
        if k < 0:
            return None, sig.width
        raw = sig.trace.at(self.ticks[k])
        if raw is None or "x" in raw or "z" in raw or raw[0] in "rs":
            return None, sig.width
        return int(raw, 2), sig.width

    def bound(self, v, k):
        if v == "$":
            return len(self.ticks)
        if isinstance(v, int):
            return v
        r, _ = self.ev(v, k)
        if r is None:
            raise ParseError("delay is not a constant")
        return r

    def match(self, seq, start):
        """Match a sequence starting at tick `start`: ('pass', end tick),
        ('fail', tick where it is known to fail) or ('pending', None)."""
        cur = {start}
        last = start
        for idx, (lo, hi, e) in enumerate(seq):
            lo = self.bound(lo, start)
            hi = self.bound(hi, start)
            nxt = set()
            pending = False
            for p in sorted(cur):
                for q in range(p + lo, p + hi + 1):
                    if q >= len(self.ticks):
                        pending = True
                        break
                    last = max(last, q)
                    tv = self.truth(e, q)
                    if tv:
                        nxt.add(q)
                        if idx == len(seq) - 1:
                            break  # first match is enough for the last element
            if not nxt:
                return ("pending", None) if pending else ("fail", last)
            cur = nxt
        return "pass", min(cur)

    def run(self, keep=100000):
        p = self.p
        res = {"attempts": 0, "pass": 0, "fail": 0, "vacuous": 0, "disabled": 0,
               "pending": 0, "failures": [], "spans": []}
        for k in range(len(self.ticks)):
            if self.disabled(k):
                res["disabled"] += 1
                continue
            if p["op"] is None:
                seq, start = p["ante"], k
            else:
                if len(p["ante"]) != 1 or p["ante"][0][0] != 0:
                    raise ParseError("sequence antecedents are not evaluated")
                a = self.truth(p["ante"][0][2], k)
                if not a:
                    res["vacuous"] += 1
                    continue
                seq, start = p["cons"], k + (1 if p["op"] == "|=>" else 0)
            res["attempts"] += 1
            if start >= len(self.ticks):
                res["pending"] += 1
                continue
            status, end = self.match(seq, start)
            if status != "pending" and p["disable"] is not None and \
                    any(self.disabled(j) for j in range(k, (end or k) + 1)):
                res["disabled"] += 1
                res["attempts"] -= 1
                continue
            res[status] += 1
            t0 = self.ticks[k]
            t1 = self.ticks[end] if end is not None else None
            if status == "fail":
                res["failures"].append(t1)
            if p["op"] is not None and len(res["spans"]) < keep:
                res["spans"].append((t0, t1, status))
        return res


# -- putting it together -------------------------------------------------------
def module_span(design, mod):
    if mod.loc is None:
        return None
    hi = mod.loc.line
    from .netlist import iter_nodes, parse_loc
    for n in iter_nodes(mod.node):
        loc = parse_loc(n.get("loc"))
        if loc is not None and loc.fid == mod.loc.fid:
            hi = max(hi, loc.eline)
    return mod.loc.fid, mod.loc.line, hi


def read_log(paths):
    """Assertion and $error/$warning/$fatal/$info messages with times."""
    out = []
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, errors="replace") as f:
            for line in f:
                m = LOG_LINE.match(line.rstrip("\n"))
                if m:
                    out.append({"time": int(m.group(1)), "severity": m.group(2).lower(),
                                "file": os.path.basename(m.group(3)), "line": int(m.group(4)),
                                "scope": m.group(5) or "", "message": m.group(6),
                                "log": os.path.basename(path)})
    return out


def collect(design, wave, logs=()):
    """All assertions of the design with log failures and, where the
    property form allows, evaluated attempts per instance."""
    messages = read_log(logs)
    result = []
    for mod in design.modules.values():
        span = module_span(design, mod)
        if span is None or not design.user_file(span[0]):
            continue
        fid, lo, hi = span
        text = "\n".join(design.source_lines(fid)[lo - 1:hi])
        found = find_assertions(text)
        if not found:
            continue
        insts = [i for i in design.instances.values() if i.module is mod]
        fname = design.file_name(fid)
        for a in found:
            a = dict(a)
            a["line"] += lo - 1
            a["eline"] += lo - 1
            a["file"] = fid
            a["file_name"] = fname
            a["module"] = mod.orig
            toks = a.pop("tokens")
            try:
                prop = Parser(toks).prop()
                parse_error = None
            except (ParseError, KeyError, ValueError) as e:
                prop, parse_error = None, str(e)
            a["instances"] = []
            for inst in insts:
                ia = {"path": inst.path, "log_failures": [
                    m["time"] for m in messages
                    if m["file"] == fname and a["line"] <= m["line"] <= a["eline"]
                    and (not m["scope"] or m["scope"].endswith(inst.path)
                         or inst.path.endswith(m["scope"].replace("TOP.", "")))]}
                if prop is not None and wave is not None:
                    try:
                        pe = PropEval(design, wave, inst, prop)
                        ia.update(pe.run())
                        ia["signals"] = pe.signals
                        ia["evaluated"] = True
                    except (ParseError, ZeroDivisionError, ValueError, IndexError) as e:
                        ia["evaluated"] = False
                        ia["why_not"] = str(e)
                else:
                    ia["evaluated"] = False
                    ia["why_not"] = parse_error or "no waveform"
                if ia.get("evaluated") and a["kind"] == "assert":
                    ours = sorted(ia["failures"])
                    theirs = sorted(ia["log_failures"])
                    ia["agrees_with_log"] = ours == theirs if logs else None
                a["instances"].append(ia)
            result.append(a)
    return result, messages


def main(args):
    from .netlist import Design
    from .vcd import Wave
    design = Design(args.tree, args.meta)
    wave = Wave(args.vcd) if args.vcd else None
    res, _msgs = collect(design, wave, args.log)
    if args.json:
        print(json.dumps(res, indent=1, default=str))
        return
    print(f"{'assertion':<12} {'where':<32} {'attempts':>8} {'pass':>6} {'fail':>5} "
          f"{'vacuous':>8} {'log fails':>9}  check")
    for a in res:
        for ia in a["instances"]:
            where = f"{a['file_name']}:{a['line']}"
            lf = len(ia["log_failures"])
            if ia.get("evaluated"):
                agree = {True: "matches log", False: "DIFFERS from log", None: ""}[
                    ia.get("agrees_with_log")]
                print(f"{a['label'] or a['kind']:<12} {where:<32} {ia['attempts']:>8} "
                      f"{ia['pass']:>6} {ia['fail']:>5} {ia['vacuous']:>8} {lf:>9}  {agree}")
            else:
                print(f"{a['label'] or a['kind']:<12} {where:<32} {'-':>8} {'-':>6} {'-':>5} "
                      f"{'-':>8} {lf:>9}  not evaluated: {ia.get('why_not')}")
