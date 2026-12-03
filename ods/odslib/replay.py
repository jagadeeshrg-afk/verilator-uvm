"""Checkpoint-based time travel.

replay-build takes one instance of a simulation (usually the DUT) and:
  1. writes its recorded inputs (stim.txt) and outputs (expect.txt) from the VCD
  2. builds the module alone with Verilator --savable --trace and a generated
     harness (replay/ods_replay.cpp.in); --savable does not combine with
     --timing, which testbenches need, but a synthesizable DUT does not
  3. replays the whole run, saving a checkpoint every --every time units, and
     checks the replay against the recorded outputs (which also settles in
     what order inputs that change at a clock edge were applied)

replay-run restores the checkpoint nearest before --goto, re-simulates up to
--until with every signal of the module traced (a window VCD), optionally
with what-if input values (--force PORT=VALUE@TIME), and reports the values
at --goto and, for what-if runs, where the outputs first differ from the
recorded run.
"""

import json
import os
import shutil
import subprocess
import sys

from . import analysis
from .netlist import Design, const_value
from .vcd import Wave, format_value

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "replay", "ods_replay.cpp.in")


def _verilator(args):
    if args.verilator:
        return args.verilator
    root = os.environ.get("VERILATOR_ROOT")
    if root and os.path.exists(os.path.join(root, "bin", "verilator")):
        return os.path.join(root, "bin", "verilator")
    return shutil.which("verilator") or "verilator"


def _ctype(width):
    return "CData" if width <= 8 else "SData" if width <= 16 else "IData" if width <= 32 \
        else "QData" if width <= 64 else f"VlWide<{(width + 31) // 32}>"


def port_table(ports):
    names = ", ".join(f'"{p["name"]}"' for p in ports)
    widths = ", ".join(str(p["width"]) for p in ports)
    inputs = ", ".join("true" if p["dir"] == "input" else "false" for p in ports)
    clocks = ", ".join("true" if p["clock"] else "false" for p in ports)
    lines = [f"static const int kNumPorts = {len(ports)};",
             f"static const char* const kNames[] = {{{names}}};",
             f"static const int kWidths[] = {{{widths}}};",
             f"static const bool kIsInput[] = {{{inputs}}};",
             f"static const bool kIsClock[] = {{{clocks}}};",
             "static void setBits(@VMOD@* top, int port, const std::string& bits) {",
             "    switch (port) {"]
    for k, p in enumerate(ports):
        if p["dir"] != "input":
            continue
        if p["width"] > 64:
            lines.append(f"    case {k}: wideFromBits(top->{p['name']}, bits); break;")
        else:
            lines.append(f"    case {k}: top->{p['name']} = fromBits<uint64_t>(bits); break;")
    lines += ["    default: break;", "    }", "}",
              "static std::string getBits(@VMOD@* top, int port) {", "    switch (port) {"]
    for k, p in enumerate(ports):
        if p["width"] > 64:
            lines.append(f"    case {k}: return wideToBits(top->{p['name']}, {p['width']});")
        else:
            lines.append(f"    case {k}: return toBits(top->{p['name']}, {p['width']});")
    lines += ["    default: return \"\";", "    }", "}"]
    return "\n".join(lines)


def _module_files(design, inst):
    """Source files of the instance's module, the modules below it, and the
    packages, packages first."""
    fids = []
    todo = [inst]
    while todo:
        i = todo.pop()
        if i.module.loc and i.module.loc.fid not in fids:
            fids.append(i.module.loc.fid)
        todo.extend(i.children)
    pkgs = [m.loc.fid for m in design.modules.values()
            if m.kind == "PACKAGE" and m.loc and design.user_file(m.loc.fid)]
    out = []
    for fid in pkgs + fids:
        path = design.file_path(fid)
        if design.user_file(fid) and path and path not in out:
            out.append(path)
    return out


def _bits(value, width):
    v = value.replace("_", "").lower()
    if v.startswith("'h") or v.startswith("0x"):
        n = int(v[2:], 16)
    elif v.startswith("'b") or v.startswith("0b"):
        n = int(v[2:], 2)
    elif "'" in v:
        n = const_value(v)[0]
    else:
        n = int(v)
    return format(n & ((1 << width) - 1), f"0{width}b")


def _write_changes(path, ports, wave, inst_path, which):
    events = {}
    for k, p in enumerate(ports):
        if (p["dir"] == "input") != (which == "input"):
            continue
        sig = wave.find(f"{inst_path}.{p['name']}")
        if sig is None:
            raise KeyError(f"{inst_path}.{p['name']} is not in the waveform")
        for t, v in zip(sig.trace.times, sig.trace.values):
            if which == "input":
                v = v.replace("x", "0").replace("z", "0")
            events.setdefault(t, []).append((k, v))
    with open(path, "w") as f:
        f.write(f"# {which}s of {inst_path}\n")
        for t in sorted(events):
            f.write(f"T {t}\n")
            for k, v in events[t]:
                f.write(f"{k} {v}\n")
    return len(events)


def build(args):
    design = Design(args.tree, args.meta)
    wave = Wave(args.vcd)
    inst = design.instances.get(args.instance)
    if inst is None:
        hits = [p for p in design.instances if p.endswith("." + args.instance)]
        if len(hits) != 1:
            sys.exit(f"ods replay-build: no single instance {args.instance!r}")
        inst = design.instances[hits[0]]
    mod = inst.module
    os.makedirs(args.out, exist_ok=True)
    out = os.path.abspath(args.out)
    # Clocks: sensitivity signals the process body does not read. One it
    # reads (if (!rst_ni)) is an asynchronous set or reset, applied with the
    # other inputs, not with the clock edge.
    clocks = set()
    for proc in mod.procs:
        if not proc.sens:
            continue
        body = {r.name for r in design.refs(mod, proc.body)}
        for _e, ref in proc.sens:
            if ref.name not in body:
                clocks.add(ref.name)
    ports = []
    for v in sorted(mod.vars.values(), key=lambda v: (v.loc.line if v.loc else 0)):
        if v.direction not in ("INPUT", "OUTPUT"):
            continue
        sig = wave.find(f"{inst.path}.{v.name}")
        width = sig.width if sig else (design.width(v.dtype) or 1)
        ports.append({"name": v.name, "dir": v.direction.lower(), "width": width,
                      "clock": v.name in clocks and v.direction == "INPUT"})
    if any(p["dir"] == "inout" for p in ports):
        sys.exit("ods replay-build: inout ports are not supported")
    n_in = _write_changes(os.path.join(out, "stim.txt"), ports, wave, inst.path, "input")
    _write_changes(os.path.join(out, "expect.txt"), ports, wave, inst.path, "output")
    params = []
    for v in mod.vars.values():
        if v.vartype == "GPARAM" and v.value:
            num = const_value(v.value)[0]
            if num is not None:
                params.append(f"-G{v.name}={num}")
    vmod = "V" + mod.orig
    with open(TEMPLATE) as f:
        code = f.read()
    code = code.replace("@PORT_TABLE@", port_table(ports)).replace("@VMOD@", vmod)
    with open(os.path.join(out, "ods_replay.cpp"), "w") as f:
        f.write(code)
    files = _module_files(design, inst)
    cmd = [_verilator(args), "--cc", "--exe", "--build", "-j", "4", "--savable", "--trace",
           "--assert", "-Wno-fatal", "--top-module", mod.orig, "--Mdir", os.path.join(out, "obj"),
           "-o", "ods_replay", "-CFLAGS", "-O1"] + params + files + \
          [os.path.join(out, "ods_replay.cpp")]
    print("ods replay-build: " + " ".join(cmd[:14]) + " ...", file=sys.stderr)
    res = subprocess.run(cmd, capture_output=True, text=True)
    with open(os.path.join(out, "build.log"), "w") as f:
        f.write(res.stdout + res.stderr)
    if res.returncode != 0:
        sys.exit(f"ods replay-build: Verilator build failed, see {out}/build.log\n"
                 + res.stderr[-1500:])
    every = _time(args.every, wave)
    exe = os.path.join(out, "obj", "ods_replay")
    ck = os.path.join(out, "checkpoints")
    best = None
    for order in ("clock", "data"):
        if os.path.isdir(ck):
            shutil.rmtree(ck)
        os.makedirs(ck)
        r = subprocess.run([exe, "--stim", os.path.join(out, "stim.txt"), "--expect",
                            os.path.join(out, "expect.txt"), "--ckpt-dir", ck, "--every",
                            str(every), "--order", order], capture_output=True, text=True)
        info = _parse_run(r.stdout)
        info["order"] = order
        if r.returncode != 0:
            info["error"] = r.stderr[-800:]
        print(f"ods replay-build: order={order}: {info.get('check')}", file=sys.stderr)
        if best is None or (info.get("mismatches", 1 << 60) < best.get("mismatches", 1 << 60)):
            best = info
        if info.get("mismatches") == 0:
            break
    if best["order"] != order:
        # re-record the checkpoints with the better order
        shutil.rmtree(ck)
        os.makedirs(ck)
        r = subprocess.run([exe, "--stim", os.path.join(out, "stim.txt"), "--expect",
                            os.path.join(out, "expect.txt"), "--ckpt-dir", ck, "--every",
                            str(every), "--order", best["order"]], capture_output=True, text=True)
        best = dict(_parse_run(r.stdout), order=best["order"])
    meta = {"instance": inst.path, "module": mod.orig, "every": every, "order": best["order"],
            "exe": exe, "stim": os.path.join(out, "stim.txt"),
            "expect": os.path.join(out, "expect.txt"), "vcd": os.path.abspath(args.vcd),
            "unit": wave.unit, "factor": wave.factor, "ports": ports, "input_steps": n_in,
            "checkpoints": best.get("checkpoints", []),
            "check": {"ok": best.get("mismatches") == 0, "mismatches": best.get("mismatches"),
                      "first_diff": best.get("first_diff"), "detail": best.get("check")}}
    with open(os.path.join(out, "replay.json"), "w") as f:
        json.dump(meta, f, indent=1)
    ok = "matches the recorded run" if meta["check"]["ok"] else \
        f"DIFFERS from the recording ({best.get('check')})"
    print(f"replay of {inst.path} ({mod.orig}): {len(meta['checkpoints'])} checkpoints every "
          f"{wave.format_time(every)}; inputs applied {'after' if best['order'] == 'clock' else 'before'}"
          f" clock edges; replay {ok}")
    print(f"wrote {out}/replay.json")


def _time(text, wave):
    return wave.parse_time(text)


def _parse_run(stdout):
    info = {"checkpoints": [], "ports": {}}
    for line in stdout.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "checkpoint":
            info["checkpoints"].append({"time": int(parts[1]), "file": parts[2]})
        elif parts[0] == "check":
            info["mismatches"] = int(parts[2])
            info["check"] = line
            if len(parts) > 4 and parts[3] == "first":
                info["first_diff"] = int(parts[4])
        elif parts[0] == "replay":
            info["last"] = int(parts[-1])
        elif parts[0] == "port":
            info["ports"][parts[1]] = parts[2]
    return info


def run(args):
    with open(os.path.join(args.dir, "replay.json")) as f:
        meta = json.load(f)
    rec = Wave(meta["vcd"])
    goto = _time(args.goto, rec) if args.goto else rec.end_time
    until = _time(args.until, rec) if args.until else goto
    ck = [c for c in meta["checkpoints"] if c["time"] <= goto]
    if not ck:
        sys.exit("ods replay-run: no checkpoint before that time")
    start = ck[-1]
    out_vcd = os.path.abspath(args.vcd or os.path.join(args.dir, "window.vcd"))
    cmd = [meta["exe"], "--stim", meta["stim"], "--restore", start["file"], "--until", str(until),
           "--vcd", out_vcd, "--order", meta["order"]]
    widths = {p["name"]: p["width"] for p in meta["ports"]}
    for spec in args.force:
        port, _, rest = spec.partition("=")
        value, _, when = rest.partition("@")
        if port not in widths:
            sys.exit(f"ods replay-run: no port {port}")
        t = _time(when, rec) if when else goto
        cmd += ["--force", f"{port}={_bits(value, widths[port])}@{t}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ods replay-run: harness failed: {r.stderr[-800:]}")
    info = _parse_run(r.stdout)
    win = Wave(out_vcd)
    inst = meta["instance"]
    # window VCD scopes: TOP.<module>.<signal> -> instance path
    values = {}
    for name, sig in win.signals.items():
        parts = name.split(".")
        if len(parts) >= 3 and parts[0] == "TOP":
            local = ".".join(parts[2:])
            values[local] = format_value(sig.trace.at(goto), sig.width)
    res = {"instance": inst, "from_checkpoint": start["time"], "goto": goto, "until": until,
           "window_vcd": out_vcd, "forces": args.force, "values": values}
    if args.force:
        res["divergence"] = _divergence(rec, win, inst, meta["ports"], start["time"], until)
    if args.json:
        print(json.dumps(res, indent=1))
        return
    print(f"restored {inst} from the checkpoint at {rec.format_time(start['time'])}, "
          f"re-simulated to {rec.format_time(until)}; window waveform: {out_vcd}")
    print(f"values at {rec.format_time(goto)}:")
    for k in sorted(values):
        print(f"  {k:<24} {values[k]}")
    if args.force:
        d = res["divergence"]
        if d:
            print(f"what-if: outputs first differ from the recorded run at "
                  f"{rec.format_time(d['time'])}: " +
                  ", ".join(f"{p} {a} -> {b}" for p, a, b in d["ports"]))
        else:
            print("what-if: outputs match the recorded run in this window")


def _divergence(rec, win, inst, ports, t0, t1):
    outs = [p for p in ports if p["dir"] == "output"]
    times = set()
    for p in outs:
        for w, name in ((rec, f"{inst}.{p['name']}"), (win, None)):
            sig = w.find(name) if name else _win_sig(win, p["name"])
            if sig:
                times.update(t for t in sig.trace.times if t0 <= t <= t1)
    for t in sorted(times):
        diffs = []
        for p in outs:
            a = rec.find(f"{inst}.{p['name']}")
            b = _win_sig(win, p["name"])
            if a is None or b is None:
                continue
            va, vb = a.trace.at(t), b.trace.at(t)
            if va != vb and va is not None and vb is not None:
                diffs.append((p["name"], format_value(va, a.width), format_value(vb, b.width)))
        if diffs:
            return {"time": t, "ports": diffs}
    return None


def _win_sig(win, port):
    for name, sig in win.signals.items():
        parts = name.split(".")
        if len(parts) == 3 and parts[0] == "TOP" and parts[2] == port:
            return sig
    return None


__all__ = ["build", "run", "analysis"]
