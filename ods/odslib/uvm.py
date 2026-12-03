"""UVM views from the simulation log and the testbench sources.

From the log: every UVM report (severity, file:line, time, component path,
ID, message), the sequences that ran (reports from "seqr@@name" contexts),
the report summary, and the components that reported.

From the sources: the classes (base class, kind), the factory registrations
(`uvm_component_utils / `uvm_object_utils), type_id::create calls (which
component builds which child, under which name), TLM connect() calls and
factory overrides. Together they give the component topology from
uvm_test_top down, without needing the testbench to print it (the DPI-free
UVM build ignores +UVM_* tracing options).
"""

import json
import os
import re

UVM_MSG = re.compile(r"^(UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL)\s+(\S+?)\((\d+)\)\s+@\s+"
                     r"(\d+):\s+(\S+)\s+\[([^\]]*)\]\s?(.*)$")
UVM_MSG_NOLOC = re.compile(r"^(UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL)\s+@\s+(\d+):\s+(\S+)\s+"
                           r"\[([^\]]*)\]\s?(.*)$")
CLASS_RE = re.compile(r"\bclass\s+(\w+)\s*(?:#\s*\([^;]*?\))?\s*extends\s+([\w:]+)", re.S)
UTILS_RE = re.compile(r"`uvm_(component|object)_(?:param_)?utils(?:_begin)?\s*\(\s*(\w+)")
CREATE_RE = re.compile(r"(\w+)\s*=\s*([\w:]+(?:\s*#\s*\([^;]*?\))?)\s*::\s*type_id\s*::\s*create\s*"
                       r"\(\s*\"([^\"]+)\"\s*(?:,\s*(\w+))?", re.S)
CONNECT_RE = re.compile(r"([\w.\[\]]+)\.connect\s*\(\s*([\w.\[\]]+)\s*\)")
METHOD_RE = re.compile(r"\b(?:function|task)\s+(?:[\w:#()\s]*?\s)?(\w+)::(\w+)\s*\(")
OVERRIDE_RE = re.compile(r"(set_(?:type|inst)_override\w*)\s*\(([^;]*)\)\s*;")
RUN_TEST_RE = re.compile(r"run_test\s*\(\s*\"(\w+)\"")

COMPONENT_BASES = {"uvm_component", "uvm_test", "uvm_env", "uvm_agent", "uvm_driver",
                   "uvm_monitor", "uvm_scoreboard", "uvm_sequencer", "uvm_push_driver",
                   "uvm_subscriber", "uvm_sequencer_base", "uvm_push_sequencer"}
SEQUENCE_BASES = {"uvm_sequence", "uvm_sequence_base", "uvm_reg_sequence"}
ITEM_BASES = {"uvm_sequence_item", "uvm_transaction"}


def read_log(paths):
    msgs = []
    summary = {}
    test = None
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, errors="replace") as f:
            lines = f.read().split("\n")
        cur = None
        in_counts = False
        for line in lines:
            m = UVM_MSG.match(line)
            m2 = None if m else UVM_MSG_NOLOC.match(line)
            if m or m2:
                if m:
                    sev, fn, ln, t, ctx, mid, text = m.groups()
                else:
                    sev, t, ctx, mid, text = m2.groups()
                    fn, ln = "", "0"
                cur = {"severity": sev[4:].lower(), "file": os.path.basename(fn), "line": int(ln),
                       "time": int(t), "context": ctx, "id": mid, "message": text,
                       "log": os.path.basename(path)}
                msgs.append(cur)
                mt = re.search(r"Running test (\w+)", text)
                if mt:
                    test = mt.group(1)
                continue
            if line.startswith("** Report counts by severity"):
                in_counts = True
                continue
            if in_counts:
                mc = re.match(r"(UVM_\w+)\s*:\s*(\d+)", line)
                if mc:
                    summary[mc.group(1)] = int(mc.group(2))
                    continue
                in_counts = False
            if cur is not None and line.startswith(("  ", "\t")) and not line.startswith("- "):
                cur["message"] += "\n" + line.strip()
            elif line.strip() == "":
                cur = None
    return msgs, summary, test


def sequences(msgs):
    """Sequences seen in report contexts (path@@name): start, end, count."""
    seqs = {}
    for m in msgs:
        ctx = m["context"]
        if "@@" not in ctx:
            continue
        seqr, name = ctx.split("@@", 1)
        s = seqs.setdefault(ctx, {"name": name, "sequencer": seqr, "start": m["time"],
                                  "end": m["time"], "messages": 0})
        s["start"] = min(s["start"], m["time"])
        s["end"] = max(s["end"], m["time"])
        s["messages"] += 1
    return sorted(seqs.values(), key=lambda s: (s["start"], s["name"]))


def read_sources(paths):
    """Classes, factory registrations, create() and connect() calls."""
    classes = {}
    creates = []
    connects = []
    overrides = []
    run_test = None
    for path in paths:
        try:
            with open(path, errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        clean = re.sub(r"//[^\n]*", "", text)
        clean = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), clean, flags=re.S)

        def line_of(pos):
            return clean.count("\n", 0, pos) + 1

        # class bodies: from "class X" to "endclass"
        spans = []
        for m in CLASS_RE.finditer(clean):
            end = clean.find("endclass", m.end())
            spans.append((m.start(), end if end > 0 else len(clean), m.group(1)))
            base = re.sub(r"\s*#.*", "", m.group(2))
            classes[m.group(1)] = {"name": m.group(1), "base": base.split("::")[-1],
                                   "file": os.path.basename(path), "path": path,
                                   "line": line_of(m.start()), "registered": None}
        for m in UTILS_RE.finditer(clean):
            if m.group(2) in classes:
                classes[m.group(2)]["registered"] = m.group(1)
        # methods defined outside the class body: function cls::name(
        methods = [(m.start(), m.group(1)) for m in METHOD_RE.finditer(clean)]

        def owner(pos):
            for s, e, name in spans:
                if s <= pos < e:
                    return name
            best = None
            for start, cls in methods:
                if start <= pos:
                    best = cls
            return best

        for m in CREATE_RE.finditer(clean):
            typ = re.sub(r"\s+", "", m.group(2))
            creates.append({"in_class": owner(m.start()), "var": m.group(1), "type": typ,
                            "name": m.group(3), "parent": m.group(4) or "",
                            "file": os.path.basename(path), "line": line_of(m.start())})
        for m in CONNECT_RE.finditer(clean):
            connects.append({"in_class": owner(m.start()), "from": m.group(1), "to": m.group(2),
                             "file": os.path.basename(path), "line": line_of(m.start())})
        for m in OVERRIDE_RE.finditer(clean):
            overrides.append({"call": m.group(1), "args": " ".join(m.group(2).split()),
                              "file": os.path.basename(path), "line": line_of(m.start())})
        rt = RUN_TEST_RE.search(clean)
        if rt:
            run_test = rt.group(1)
    for c in classes.values():
        c["kind"] = class_kind(classes, c["name"])
    return {"classes": classes, "creates": creates, "connects": connects,
            "overrides": overrides, "run_test": run_test}


def class_kind(classes, name, depth=0):
    c = classes.get(name)
    base = c["base"] if c else name
    base_plain = re.sub(r"#.*", "", base)
    if base_plain in COMPONENT_BASES or name in COMPONENT_BASES:
        return "component"
    if base_plain in SEQUENCE_BASES:
        return "sequence"
    if base_plain in ITEM_BASES:
        return "item"
    if base_plain in ("uvm_object",):
        return "object"
    if c is None or depth > 20:
        return "other"
    return class_kind(classes, base_plain, depth + 1)


def topology(src, test):
    """Component tree from uvm_test_top: each component's create() calls
    (including those its base classes make) give its children."""
    classes = src["classes"]
    by_class = {}
    for cr in src["creates"]:
        by_class.setdefault(cr["in_class"], []).append(cr)

    def creates_of(cls, depth=0):
        out = list(by_class.get(cls, []))
        c = classes.get(cls)
        if c and depth < 20 and c["base"] in classes:
            out = creates_of(c["base"], depth + 1) + out
        return out

    def node(name, cls, path, depth=0):
        kind = class_kind(classes, re.sub(r"#.*", "", cls).split("::")[-1])
        n = {"name": name, "type": cls, "path": path, "kind": kind, "children": []}
        if depth > 12:
            return n
        base_cls = re.sub(r"#.*", "", cls).split("::")[-1]
        seen = set()
        for cr in creates_of(base_cls):
            if cr["parent"] != "this" or cr["name"] in seen:
                continue
            ctype = re.sub(r"#.*", "", cr["type"]).split("::")[-1]
            ckind = class_kind(classes, ctype)
            if ckind not in ("component", "other") and ctype not in COMPONENT_BASES:
                continue
            seen.add(cr["name"])
            n["children"].append(node(cr["name"], cr["type"], f"{path}.{cr['name']}", depth + 1))
        return n

    if not test:
        return None
    return node("uvm_test_top", test, "uvm_test_top")


def collect(logs, srcs):
    msgs, summary, test = read_log(logs)
    src = read_sources(srcs) if srcs else {"classes": {}, "creates": [], "connects": [],
                                           "overrides": [], "run_test": None}
    test = test or src.get("run_test")
    if not test:
        for m in msgs:
            if m["context"] == "uvm_test_top" and m["file"]:
                for c in src["classes"].values():
                    if c["file"] == m["file"] and c["kind"] == "component":
                        test = c["name"]
    topo = topology(src, test)
    comps = {}
    for m in msgs:
        ctx = m["context"].split("@@")[0]
        c = comps.setdefault(ctx, {"info": 0, "warning": 0, "error": 0, "fatal": 0,
                                   "first": m["time"], "last": m["time"]})
        c[m["severity"]] = c.get(m["severity"], 0) + 1
        c["last"] = max(c["last"], m["time"])
    if not summary:
        for m in msgs:
            key = "UVM_" + m["severity"].upper()
            summary[key] = summary.get(key, 0) + 1
    factory = sorted(({"name": c["name"], "kind": c["kind"], "base": c["base"],
                       "registered": c["registered"], "file": c["file"], "line": c["line"]}
                      for c in src["classes"].values()), key=lambda c: (c["kind"], c["name"]))
    return {"test": test, "messages": msgs, "summary": summary, "sequences": sequences(msgs),
            "topology": topo, "components": comps, "factory": factory,
            "connections": src["connects"], "overrides": src["overrides"],
            "creates": src["creates"]}


def main(args):
    res = collect(args.log, args.uvm_src)
    if args.json:
        print(json.dumps(res, indent=1))
        return
    print(f"test: {res['test']}   report counts: " +
          ", ".join(f"{k}={v}" for k, v in res["summary"].items()))

    def show(n, pad=""):
        stats = res["components"].get(n["path"])
        extra = f"  [{stats['info']} info, {stats['warning']} warn, {stats['error']} err]" \
            if stats else ""
        print(f"{pad}{n['name']} ({n['type']}){extra}")
        for c in n["children"]:
            show(c, pad + "  ")

    if res["topology"]:
        print("\ntopology:")
        show(res["topology"], "  ")
    if res["connections"]:
        print("\nconnections:")
        for c in res["connections"]:
            print(f"  {c['in_class']}: {c['from']} -> {c['to']}  ({c['file']}:{c['line']})")
    print("\nsequences:")
    for s in res["sequences"]:
        print(f"  {s['name']:<16} on {s['sequencer']:<28} {s['start']} .. {s['end']}")
    print(f"\nfactory ({len(res['factory'])} classes):")
    for c in res["factory"]:
        reg = c["registered"] or "-"
        print(f"  {c['kind']:<10} {c['name']:<30} extends {c['base']:<24} {reg}")
    if res["overrides"]:
        print("\noverrides:")
        for o in res["overrides"]:
            print(f"  {o['call']}({o['args']})  {o['file']}:{o['line']}")
