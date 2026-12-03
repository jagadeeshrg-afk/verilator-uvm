"""Transaction streams.

A stream is a list of transactions (start, end, label, attributes) shown as
boxes on a lane under the waveform and as a table.

  signal streams   from waveform signals: one transaction per interval in
                   which the signals keep their values (--txn NAME=SIG,SIG..);
                   state registers of enum type get a stream automatically
  sequence stream  the UVM sequences that ran, from the log
"""

from .evaluate import Evaluator


def signal_stream(design, wave, name, signals, idle=None, limit=200000):
    ev = Evaluator(design, wave)
    sigs = []
    for s in signals:
        sig = wave.find(s)
        if sig is None:
            raise KeyError(f"stream {name}: no signal {s} in the waveform")
        sigs.append(sig)
    times = sorted({t for s in sigs for t in s.trace.times})
    items = []
    prev = None
    start = 0
    short = [s.name for s in sigs]
    for t in times + [None]:
        vals = tuple(s.trace.at(t) for s in sigs) if t is not None else None
        if vals == prev:
            continue
        if prev is not None:
            end = t if t is not None else wave.end_time
            shown = [ev.show(s.path, v) for s, v in zip(sigs, prev)]
            if idle is None or not all(x == idle for x in shown):
                label = shown[0] if len(sigs) == 1 else " ".join(
                    f"{n}={v}" for n, v in zip(short, shown))
                items.append([start, end, label, dict(zip(short, shown))])
                if len(items) >= limit:
                    break
        prev = vals
        start = t if t is not None else start
    return {"name": name, "kind": "signals", "signals": [s.path for s in sigs], "items": items}


def auto_streams(design, wave):
    """A stream per enum-typed state register in the waveform."""
    out = []
    seen = set()
    for name, net in design.nets.items():
        if net.var is None or not design.enum_of(net.var.dtype):
            continue
        if not any(d.kind in ("always_ff", "always_latch") for d in net.drivers):
            continue
        sig = wave.find(name)
        if sig is None or sig.code in seen:
            continue
        seen.add(sig.code)
        out.append(signal_stream(design, wave, f"states {name}", [name]))
    return out


def sequence_stream(uvm):
    items = []
    for s in uvm.get("sequences", []):
        items.append([s["start"], s["end"], s["name"],
                      {"sequencer": s["sequencer"], "messages": s["messages"]}])
    return {"name": "UVM sequences", "kind": "uvm", "signals": [], "items": items}


def parse_spec(spec):
    """NAME=SIG[,SIG...][:idle=VALUE]"""
    idle = None
    if ":idle=" in spec:
        spec, idle = spec.split(":idle=", 1)
    name, _, sigs = spec.partition("=")
    if not sigs:
        sigs, name = name, name.rsplit(".", 1)[-1]
    return name, [s for s in sigs.split(",") if s], idle
