"""Four-state waveforms from verilator --x-prop.

With --x-prop, Verilator keeps the value and the unknown bits of a four-state
signal apart, and its VCD holds both: <name>, whose unknown bits read 0, and
<name>__Vxp, with a 1 for each unknown bit. This module puts each pair back
together, so <name> shows x where its mask is set and the masks are gone:

  merge_vcd(src, dst)   streams one VCD file into another (ods.py xmerge)
  merge_wave(wave)      does the same to a Wave in memory; Wave() calls it

A mask pairs with the signal of the same scope, name and width. A mask without
such a signal is left as it is.
"""

import itertools
import re

from .vcd import Trace, _extend

MASK = "__Vxp"
_HEADER_END = re.compile(r"\$enddefinitions\s+\$end")


def merge_bits(value, mask):
    """VCD bits of `value` with an x for each set bit of `mask` (same width)."""
    if "1" not in mask:
        return value
    return "".join("x" if m == "1" else v for v, m in zip(value, mask))


def _base(name):
    """Name without a '[7:0]' range written into the same token."""
    if name.endswith("]") and "[" in name and ":" in name[name.rindex("["):]:
        return name[:name.rindex("[")]
    return name


def _owner(name):
    """Name of the signal a mask belongs to, or None if `name` is no mask."""
    base = _base(name)
    if base.endswith(MASK) and len(base) > len(MASK):
        return base[:-len(MASK)]
    return None


# -- in memory -------------------------------------------------------------
def _merge_traces(vtrace, mtrace, width):
    out = Trace(width)
    for t in sorted(set(vtrace.times) | set(mtrace.times)):
        value = vtrace.at(t) or "x" * width
        if value[0] in "rs":
            out.add(t, value)
        else:
            out.add(t, merge_bits(value, mtrace.at(t) or "0" * width))
    return out


def merge_wave(wave):
    """Merge each mask of a Wave into its signal and drop the mask signals.
    Returns how many signals were merged."""
    merged = {}  # (value code, mask code) -> merged Trace
    count = 0
    for path, sig in list(wave.signals.items()):
        owner = _owner(sig.name)
        if owner is None:
            continue
        base = wave.signals.get(f"{sig.scope}.{owner}" if sig.scope else owner)
        if base is None or base.width != sig.width:
            continue
        code = base.code + MASK + sig.code  # Aliases share the merged trace
        trace = merged.get(code)
        if trace is None:
            trace = merged[code] = wave.traces[code] = _merge_traces(base.trace, sig.trace,
                                                                     sig.width)
        base.trace = trace
        base.code = code
        del wave.signals[path]
        names = wave.scopes.get(sig.scope)
        if names is not None and path in names:
            names.remove(path)
        count += 1
    if count:
        used = {s.code for s in wave.signals.values()}
        for code in [c for c in wave.traces if c not in used]:
            del wave.traces[code]
    return count


# -- streaming -------------------------------------------------------------
class _Var:
    __slots__ = ("scope", "kind", "width", "code", "name", "rng")

    def __init__(self, scope, toks):
        self.scope = scope
        self.kind, self.width, self.code, self.name = toks[0], int(toks[1]), toks[2], toks[3]
        self.rng = toks[4:]

    def decl(self, code):
        return " ".join(["$var", self.kind, str(self.width), code, self.name, *self.rng, "$end"])


def _statements(tokens):
    """(keyword, [tokens]) for each '$keyword ... $end' of a VCD header."""
    out = []
    i, n = 0, len(tokens)
    while i < n:
        if not tokens[i].startswith("$") or tokens[i] == "$end":
            i += 1
            continue
        try:
            j = tokens.index("$end", i + 1)
        except ValueError:
            j = n
        out.append((tokens[i], tokens[i + 1:j]))
        i = j + 1
    return out


def _fresh_codes(used):
    """Identifier codes not in `used`."""
    for n in itertools.count():
        k, code = n, ""
        while True:
            code = chr(33 + k % 94) + code
            k //= 94
            if not k:
                break
        if code not in used:
            used.add(code)
            yield code


class _Merger:
    """Header analysis and body rewriting for merge_vcd()."""

    def __init__(self, header_text):
        self.stmts = _statements(header_text.split())
        self.vars = []  # _Var per $var statement, in order
        scope = []
        for kw, toks in self.stmts:
            if kw == "$scope" and len(toks) >= 2:
                scope.append(toks[1])
            elif kw == "$upscope" and scope:
                scope.pop()
            elif kw == "$var" and len(toks) >= 4:
                self.vars.append(_Var(".".join(scope), toks))
        # Pair masks with their signals
        index = {}
        for k, var in enumerate(self.vars):
            index.setdefault((var.scope, _base(var.name)), k)
        self.pairs = {}  # signal var index -> mask var index
        for k, var in enumerate(self.vars):
            owner = _owner(var.name)
            vk = index.get((var.scope, owner)) if owner else None
            if vk is not None and vk not in self.pairs and self.vars[vk].width == var.width:
                self.pairs[vk] = k
        self.masks = set(self.pairs.values())
        # Codes written unchanged: the signals that are neither merged nor merged in
        self.plain = {var.code for k, var in enumerate(self.vars)
                      if k not in self.pairs and k not in self.masks}
        mask_codes = {self.vars[k].code for k in self.masks}
        fresh = _fresh_codes({var.code for var in self.vars})
        self.out_code = {}  # (signal code, mask code) -> code written
        self.var_code = {}  # signal var index -> code written
        self.width = {}  # code of a pair -> width
        self.keys_of = {}  # code of a pair -> pair keys it is in
        taken = self.plain | mask_codes  # Codes a merged signal may not reuse
        for vk, mk in self.pairs.items():
            key = (self.vars[vk].code, self.vars[mk].code)
            if key not in self.out_code:
                vcode = key[0]
                self.out_code[key] = next(fresh) if vcode in taken else vcode
                taken.add(vcode)
                for code in key:
                    self.width[code] = self.vars[vk].width
                    self.keys_of.setdefault(code, []).append(key)
            self.var_code[vk] = self.out_code[key]
        self.cur = {}  # code of a pair -> current bits
        self.last = {}  # code written -> last merged bits
        self.pending = {}  # pair keys changed in this time step, in order
        self.valtok = None  # vector, real or string value waiting for its code
        self.comment = False  # inside a $comment of the body

    def write_header(self, out):
        depth = 0
        k = -1
        for kw, toks in self.stmts:
            if kw == "$var" and len(toks) >= 4:
                k += 1
                if k not in self.masks:
                    var = self.vars[k]
                    out.write("  " * depth + var.decl(self.var_code.get(k, var.code)) + "\n")
                continue
            if kw == "$upscope":
                depth = max(0, depth - 1)
            out.write("  " * depth + " ".join([kw, *toks, "$end"]) + "\n")
            if kw == "$scope":
                depth += 1

    def change(self, out, valtok, code, scalar):
        if code in self.plain:
            out.write((valtok + code if scalar else valtok + " " + code) + "\n")
        keys = self.keys_of.get(code)
        if not keys or valtok[0] in "rRsS":
            return
        width = self.width[code]
        bits = valtok[1:].lower() if valtok[0] in "bB" else valtok.lower()
        self.cur[code] = _extend(bits, width) if bits else "x" * width
        for key in keys:
            self.pending[key] = True

    def flush(self, out):
        for key in self.pending:
            vcode, mcode = key
            width = self.width[vcode]
            merged = merge_bits(self.cur.get(vcode) or "x" * width,
                                self.cur.get(mcode) or "0" * width)
            code = self.out_code[key]
            if self.last.get(code) != merged:
                self.last[code] = merged
                out.write((merged + code if width == 1 else "b" + merged + " " + code) + "\n")
        self.pending.clear()

    def body(self, lines, out):
        for line in lines:
            for tok in line.split():
                if self.comment:
                    out.write(tok + "\n")
                    self.comment = tok != "$end"
                elif self.valtok is not None:
                    self.change(out, self.valtok, tok, False)
                    self.valtok = None
                elif tok[0] == "#":
                    self.flush(out)
                    out.write(tok + "\n")
                elif tok[0] in "01xzXZ" and len(tok) > 1:
                    self.change(out, tok[0], tok[1:], True)
                elif tok[0] in "bBrRsS":
                    self.valtok = tok
                elif tok == "$end":
                    self.flush(out)  # End of $dumpvars: its values go inside it
                    out.write(tok + "\n")
                else:  # $dumpvars, $dumpall, $dumpon, $dumpoff, $comment
                    self.comment = tok == "$comment"
                    out.write(tok + "\n")
        self.flush(out)


def merge_vcd(src, dst):
    """Write `dst`: the VCD `src` with each mask merged into its signal as x bits.
    Streams the value changes. Returns how many signals were merged."""
    with open(src, encoding="ascii", errors="replace") as f:
        parts = []
        size = 0
        start = -1  # offset of $enddefinitions, once read
        for line in f:
            if start < 0 and "$enddefinitions" in line:
                start = size + line.index("$enddefinitions")
            parts.append(line)
            size += len(line)
            if start >= 0:
                text = "".join(parts)
                m = _HEADER_END.search(text, start)
                if m:
                    break
        else:
            raise ValueError(f"{src}: not a VCD file (no $enddefinitions $end)")
        merger = _Merger(text[:m.end()])
        with open(dst, "w", encoding="ascii") as out:
            merger.write_header(out)
            merger.body(itertools.chain([text[m.end():]], f), out)
    return len(merger.pairs)
