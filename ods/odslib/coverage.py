"""Verilator coverage data files (coverage.dat).

Each point is a line  C '<fields>' <count>  where the fields are pairs
\\x01<key>\\x02<value>: f file, l line, n column, t type (line, branch,
toggle, expr, fsm_state, fsm_arc, covergroup, user), page, o description,
h instance, and Fv/Ff/Ft (FSM variable, from- and to-state) for FSM points.

Several files (one per test, or merged) can be read together: a point's
counts are kept per file, so the viewer can show which test hit what.
"""

import json
import os

TYPE_ORDER = ("line", "branch", "expr", "toggle", "fsm_state", "fsm_arc", "covergroup", "user")


def read_dat(path):
    points = []
    with open(path, "rb") as f:
        data = f.read().decode("latin-1")
    for line in data.split("\n"):
        if not line.startswith("C '"):
            continue
        end = line.rfind("'")
        body = line[3:end]
        try:
            count = int(line[end + 1:].strip() or 0)
        except ValueError:
            count = 0
        fields = {}
        for part in body.split("\x01"):
            if "\x02" in part:
                k, v = part.split("\x02", 1)
                fields[k] = v
        points.append((body, fields, count))
    return points


def point_type(fields):
    t = fields.get("t")
    if t:
        return t
    page = fields.get("page", "")
    if page.startswith("v_"):
        return page[2:].split("/", 1)[0]
    return "user"


def load(paths):
    """Points of several files: [{type, file, line, col, hier, comment, page,
    extra, counts:[per file]}] and the file labels. The first file decides
    the order; points only in later files are appended."""
    order = []
    table = {}
    labels = []
    for k, path in enumerate(paths):
        labels.append(os.path.splitext(os.path.basename(path))[0])
        for key, fields, count in read_dat(path):
            pt = table.get(key)
            if pt is None:
                pt = {"type": point_type(fields), "file": fields.get("f", ""),
                      "line": int(fields.get("l", 0) or 0), "col": fields.get("n", ""),
                      "hier": fields.get("h", ""), "comment": fields.get("o", ""),
                      "page": fields.get("page", ""),
                      "extra": {k2: v for k2, v in fields.items()
                                if k2 not in ("f", "l", "n", "t", "h", "o", "page")},
                      "counts": [0] * len(paths)}
                table[key] = pt
                order.append(pt)
            pt["counts"][k] += count
    return order, labels


def summarize(points, which=0):
    by_type = {}
    by_inst = {}
    for p in points:
        hit = p["counts"][which] > 0
        t = p["type"]
        s = by_type.setdefault(t, [0, 0])
        s[0] += hit
        s[1] += 1
        si = by_inst.setdefault(p["hier"], {}).setdefault(t, [0, 0])
        si[0] += hit
        si[1] += 1
    return by_type, by_inst


def pct(h, t):
    return 100.0 * h / t if t else 100.0


def main(args):
    points, labels = load(args.dat)
    by_type, by_inst = summarize(points)
    if args.json:
        print(json.dumps({"labels": labels, "by_type": by_type, "by_instance": by_inst},
                         indent=1))
        return
    print(f"coverage from {', '.join(args.dat)} ({len(points)} points)")
    print(f"{'type':<12} {'hit':>6} {'total':>6} {'%':>6}")
    types = sorted(by_type, key=lambda t: TYPE_ORDER.index(t) if t in TYPE_ORDER else 99)
    for t in types:
        h, n = by_type[t]
        print(f"{t:<12} {h:>6} {n:>6} {pct(h, n):>6.1f}")
    print("\nby instance:")
    for inst in sorted(by_inst):
        parts = [f"{t} {pct(*by_inst[inst][t]):.0f}%" for t in types if t in by_inst[inst]]
        print(f"  {inst or '(none)':<34} " + ", ".join(parts))
    if len(labels) > 1:
        print("\nper file:")
        for k, lab in enumerate(labels):
            bt, _ = summarize(points, k)
            tot = sum(v[1] for v in bt.values())
            hit = sum(v[0] for v in bt.values())
            print(f"  {lab:<20} {hit}/{tot} points hit ({pct(hit, tot):.1f}%)")
    if args.uncovered:
        print("\nuncovered:")
        for p in points:
            if p["counts"][0] == 0:
                print(f"  {p['type']:<10} {os.path.basename(p['file'])}:{p['line']:<5} "
                      f"{p['hier']:<26} {p['comment']}")
