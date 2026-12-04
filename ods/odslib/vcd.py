"""Read a VCD file into memory: the scope tree and every value change.

Values are kept as strings: '0', '1', 'x' or 'z' for one-bit signals, and
full-width binary strings (most significant bit first) for vectors. Real and
string values keep their VCD form ('r1.5', 's...').
"""

import bisect

_UNIT_EXP = {"s": 0, "ms": -3, "us": -6, "ns": -9, "ps": -12, "fs": -15}


class Trace:
    """Value changes of one VCD id code. Aliases (one code, several names)
    share a Trace."""

    __slots__ = ("width", "times", "values")

    def __init__(self, width):
        self.width = width
        self.times = []
        self.values = []

    def add(self, time, value):
        if self.times and self.times[-1] == time:
            # Several changes in one time step: the last one is what stays.
            self.values[-1] = value
            if len(self.values) > 1 and self.values[-2] == value:
                self.times.pop()
                self.values.pop()
            return
        if self.values and self.values[-1] == value:
            return
        self.times.append(time)
        self.values.append(value)

    def at(self, time):
        """Value in effect at `time`, after the changes made at `time`."""
        i = bisect.bisect_right(self.times, time) - 1
        return self.values[i] if i >= 0 else None

    def before(self, time):
        """Value just before `time` (what a clock edge at `time` samples)."""
        i = bisect.bisect_left(self.times, time) - 1
        return self.values[i] if i >= 0 else None

    def last_change(self, time):
        """Time of the last change at or before `time`, or None."""
        i = bisect.bisect_right(self.times, time) - 1
        return self.times[i] if i >= 0 else None

    def prev_change(self, time):
        """Time of the last change strictly before `time`, or None."""
        i = bisect.bisect_left(self.times, time) - 1
        return self.times[i] if i >= 0 else None

    def next_change(self, time):
        """Time of the first change strictly after `time`, or None."""
        i = bisect.bisect_right(self.times, time)
        return self.times[i] if i < len(self.times) else None

    def changed_at(self, time):
        i = bisect.bisect_left(self.times, time)
        return i < len(self.times) and self.times[i] == time


class Signal:
    """One named signal. `path` is the full dotted name without its range."""

    __slots__ = ("path", "scope", "name", "kind", "width", "range", "code", "trace")

    def __init__(self, path, scope, name, kind, width, rng, code, trace):
        self.path = path
        self.scope = scope
        self.name = name
        self.kind = kind
        self.width = width
        self.range = rng
        self.code = code
        self.trace = trace


def _extend(bits, width):
    """Left-extend a VCD vector value to `width` bits as the VCD rules say."""
    if len(bits) >= width:
        return bits[-width:] if len(bits) > width else bits
    fill = bits[0] if bits[0] in "xz" else "0"
    return fill * (width - len(bits)) + bits


class Wave:
    """A whole VCD file in memory. With `xmerge` (the default), the unknown-bit
    masks of a verilator --x-prop run (<name>__Vxp) show as x bits of their
    signals and are not listed themselves (see xmerge.py)."""

    def __init__(self, path, xmerge=True):
        self.path = path
        self.unit = "ps"
        self.factor = 1
        self.signals = {}  # path -> Signal
        self.traces = {}  # id code -> Trace
        self.scopes = {}  # scope path -> [signal paths]
        self.scope_kinds = {}
        self.end_time = 0
        self._parse()
        self.xmerged = 0  # Signals given their --x-prop masks
        if xmerge:
            from .xmerge import merge_wave
            self.xmerged = merge_wave(self)

    # -- parsing ---------------------------------------------------------
    def _parse(self):
        with open(self.path, encoding="ascii", errors="replace") as f:
            data = f.read()
        pos = data.find("$enddefinitions")
        if pos < 0:
            raise ValueError(f"{self.path}: not a VCD file (no $enddefinitions)")
        end = data.find("$end", pos + 15)
        self._header(data[:pos].split())
        self._body(data[end + 4:].split())

    def _header(self, tokens):
        scope = []
        i = 0
        n = len(tokens)
        while i < n:
            tok = tokens[i]
            if tok == "$timescale":
                j = tokens.index("$end", i)
                text = "".join(tokens[i + 1:j])
                num = "".join(c for c in text if c.isdigit())
                unit = text[len(num):]
                self.factor = int(num or 1)
                self.unit = unit if unit in _UNIT_EXP else "ps"
                i = j + 1
            elif tok == "$scope":
                kind, name = tokens[i + 1], tokens[i + 2]
                scope.append(name)
                path = ".".join(scope)
                self.scopes.setdefault(path, [])
                self.scope_kinds[path] = kind
                i += 4
            elif tok == "$upscope":
                scope.pop()
                i += 2
            elif tok == "$var":
                j = tokens.index("$end", i)
                kind, width, code, name = tokens[i + 1], int(tokens[i + 2]), tokens[i + 3], tokens[i + 4]
                rng = "".join(tokens[i + 5:j])
                if "[" in name and not rng and name.endswith("]") and ":" in name:
                    # 'bus[7:0]' written as one token
                    name, rng = name[:name.index("[")], name[name.index("["):]
                sc = ".".join(scope)
                path = f"{sc}.{name}" if sc else name
                trace = self.traces.get(code)
                if trace is None:
                    trace = self.traces[code] = Trace(width)
                self.signals[path] = Signal(path, sc, name, kind, width, rng, code, trace)
                self.scopes.setdefault(sc, []).append(path)
                i = j + 1
            elif tok.startswith("$"):
                # $date, $version, $comment ...: skip to $end
                try:
                    i = tokens.index("$end", i) + 1
                except ValueError:
                    break
            else:
                i += 1

    def _body(self, tokens):
        traces = self.traces
        time = 0
        i = 0
        n = len(tokens)
        while i < n:
            tok = tokens[i]
            c = tok[0]
            if c == "#":
                time = int(tok[1:])
                i += 1
            elif c in "01xzXZ":
                tr = traces.get(tok[1:])
                if tr is not None:
                    tr.add(time, c.lower())
                i += 1
            elif c in "bB":
                tr = traces.get(tokens[i + 1])
                if tr is not None:
                    tr.add(time, _extend(tok[1:].lower(), tr.width))
                i += 2
            elif c in "rR":
                tr = traces.get(tokens[i + 1])
                if tr is not None:
                    tr.add(time, "r" + tok[1:])
                i += 2
            elif c in "sS":
                tr = traces.get(tokens[i + 1])
                if tr is not None:
                    tr.add(time, "s" + tok[1:])
                i += 2
            elif tok == "$comment":
                while i < n and tokens[i] != "$end":
                    i += 1
                i += 1
            else:
                i += 1  # $dumpvars, $end, $dumpall ...
        self.end_time = time

    # -- queries ---------------------------------------------------------
    def find(self, name):
        """Signal by full path; also accepts a path with a [msb:lsb] suffix."""
        sig = self.signals.get(name)
        if sig is None and "[" in name:
            sig = self.signals.get(name[:name.index("[")].rstrip())
        return sig

    def time_unit_seconds(self):
        return self.factor * 10.0 ** _UNIT_EXP.get(self.unit, -12)

    def parse_time(self, text):
        """'405000' (waveform units), '405ns', '1.2 us' -> waveform units."""
        if text is None:
            return None
        s = str(text).replace(" ", "").lower()
        for unit in ("fs", "ps", "ns", "us", "ms", "s"):
            num = s[:-len(unit)]
            if s.endswith(unit) and num.replace(".", "", 1).isdigit():
                secs = float(num) * 10.0 ** _UNIT_EXP[unit]
                return int(round(secs / self.time_unit_seconds()))
        return int(float(s))

    def format_time(self, t):
        return f"{t * self.factor}{self.unit}"


def to_int(value):
    """Binary string or one-bit value to int; None for x/z, reals, strings."""
    if value is None or value[0] in "rs":
        return None
    if "x" in value or "z" in value:
        return None
    return int(value, 2)


def format_value(value, width, radix="hex", enum=None):
    """Display form of a value: enum name when known, else hex (or binary
    for one bit). x/z digits are shown as x/z."""
    if value is None:
        return "?"
    if value[0] in "rs":
        return value[1:]
    if width == 1:
        return value
    num = to_int(value)
    if enum and num is not None and num in enum:
        return enum[num]
    if radix == "bin":
        return value
    if radix == "dec" and num is not None:
        return str(num)
    if num is not None:
        return f"{num:x}"
    # hex digits from groups of 4 bits; a group with x/z shows x/z
    pad = (-len(value)) % 4
    bits = (value[0] if value[0] in "xz" else "0") * pad + value
    out = []
    for k in range(0, len(bits), 4):
        grp = bits[k:k + 4]
        if "x" in grp:
            out.append("x")
        elif "z" in grp:
            out.append("z")
        else:
            out.append(f"{int(grp, 2):x}")
    return "".join(out)
