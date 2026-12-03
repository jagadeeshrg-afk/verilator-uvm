#!/usr/bin/env python3
"""Write a GTKWave rtlbrowse "stems" file from Verilator's --json-only output.

GTKWave can jump from a waveform signal to its RTL source (rtlbrowse) when it
is given a stems file (gtkwave -t design.stems wave.vcd). GTKWave's own
xml2stems builds that file from Verilator's XML output, but Verilator removed
--xml-only in 5.046. This script builds the same file from --json-only output.

usage:
  verilator --json-only --top-module TOP [same sources and options as the build] --Mdir obj
  json2stems.py obj/VTOP.tree.json obj/VTOP.tree.meta.json design.stems

The output follows xml2stems' format: one "++ module" line per module with its
file and line range, one "++ comp" line per instance, and named begin blocks as
"++ begin"/"++ endbegin" with a pseudo-module, as xml2stems writes them.
File names are written as they were given to Verilator (paths with spaces
cannot be represented in the stems format and are reported as errors).
"""

import json
import sys

MODULE_TYPES = ("MODULE", "IFACE", "PRIMITIVE")


def parse_loc(loc):
    """'f,12:3,40:9' -> ('f', 12, 40); returns None for unknown locations."""
    try:
        fid, start, end = loc.split(",")
        return fid, int(start.split(":")[0]), int(end.split(":")[0])
    except (AttributeError, ValueError):
        return None


def max_line_in(node, fid):
    """Largest source line of any node below `node` that lies in file `fid`."""
    best = 0
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            loc = parse_loc(cur.get("loc"))
            if loc and loc[0] == fid:
                best = max(best, loc[2])
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            stack.extend(cur)
    return best


class StemsWriter:

    def __init__(self, files):
        self.files = files  # file id -> filename as given on the command line
        self.lines = []
        self.begin_count = 0
        self.errors = []

    def fname(self, fid):
        name = self.files.get(fid, {}).get("filename", "")
        if " " in name:
            self.errors.append("file name contains a space: " + name)
        return name

    def module(self, mod):
        loc = parse_loc(mod.get("loc"))
        if not loc or loc[0] not in self.files or self.files[loc[0]]["filename"].startswith("<"):
            return  # built-in or generated
        fid, start, _ = loc
        end = max(start, max_line_in(mod, fid))
        name = mod.get("origName") or mod["name"]
        self.lines.append(f"++ module {name} file {self.fname(fid)} lines {start} - {end}")
        self.children(mod.get("stmtsp", []), name, fid)

    def children(self, nodes, parent, fid):
        for node in nodes if isinstance(nodes, list) else [nodes]:
            if not isinstance(node, dict):
                continue
            kind = node.get("type")
            if kind == "CELL":
                self.lines.append(
                    f"++ comp {node.get('origName') or node['name']} type {node['modName']} parent {parent}"
                )
            elif kind in ("BEGIN", "GENBLOCK") and node.get("name"):
                self.begin(node, parent, fid)
            else:
                # Cells and named blocks may sit inside generate constructs or
                # other statements; keep looking below them.
                for key, val in node.items():
                    if isinstance(val, (list, dict)) and key not in ("dtypep", "childDTypep"):
                        self.children(val, parent, fid)

    def begin(self, node, parent, fid):
        name = node["name"]
        loc = parse_loc(node.get("loc"))
        line = loc[1] if loc else 0
        pseudo = f"{name}:G{self.begin_count}"
        self.begin_count += 1
        self.lines.append(f"++ begin {name} file {self.fname(fid)} line {line}")
        self.lines.append(f"++ comp {pseudo} type {pseudo} parent {parent}")
        self.lines.append(f"++ module {pseudo} file {self.fname(fid)} lines {line} - {line}")
        self.children(node.get("stmtsp", []), pseudo, fid)
        self.lines.append(f"++ endbegin {name}")


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    tree = json.load(open(sys.argv[1]))
    meta = json.load(open(sys.argv[2]))
    writer = StemsWriter(meta["files"])
    for mod in tree.get("modulesp", []):
        if isinstance(mod, dict) and mod.get("type") in MODULE_TYPES:
            writer.module(mod)
    if writer.errors:
        sys.exit("json2stems: " + "; ".join(sorted(set(writer.errors))))
    with open(sys.argv[3], "w") as out:
        out.write("\n".join(writer.lines) + "\n")
    print(f"json2stems: wrote {len(writer.lines)} lines to {sys.argv[3]}")


if __name__ == "__main__":
    main()
