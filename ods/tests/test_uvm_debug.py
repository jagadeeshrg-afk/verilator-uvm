#!/usr/bin/env python3
"""Tests of the simulator's UVM capture (odslib.uvmdebug), the unified
verification database (odslib.vdb) and the debugger page built from them:
python3 -m unittest discover -s tests (from the ods folder).

Fixture: data/ovs_uvm_debug.jsonl, written by Verilator's t_uvm_ovs_debug test
(verilator --uvm-debug), and that test's source, data/t_uvm_ovs_debug.v.

VdbScaleTest builds a synthetic testbench-sized database and checks the
targets: open in under 10 s, indexed search in under 1 s.  It runs a small
configuration by default; ODS_BENCH=1 runs the large one (20k signals, 2M
value changes, 50k sequence items) and prints the timings.
"""

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from odslib import uvmdebug, vdb  # noqa: E402
from odslib.uvmdebug import UvmDebug  # noqa: E402

DATA = os.path.join(HERE, "data")
CAPTURE = os.path.join(DATA, "ovs_uvm_debug.jsonl")
TB_SRC = os.path.join(DATA, "t_uvm_ovs_debug.v")
ODS = os.path.join(os.path.dirname(HERE), "ods.py")
SQR = "uvm_test_top.e.ag.sqr"

VCD = """$timescale 1ns $end
$scope module top $end
$scope module u $end
$var wire 1 ! clk $end
$var wire 4 " st [3:0] $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
b0 "
#5
1!
b10 "
#10
0!
#15
1!
b11 "
"""


def db_args(out, **kw):
    a = argparse.Namespace(out=out, tree=None, meta=None, vcd=None, log=[], cov=[], uvm_debug=None,
                           uvm_src=[], max_changes=None, quiet=True)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def run_ods(*args):
    return subprocess.run([sys.executable, ODS, *args], capture_output=True, text=True, timeout=300)


class CaptureTest(unittest.TestCase):
    """The views built from the capture, checked against what the test bench did."""

    @classmethod
    def setUpClass(cls):
        cls.d = UvmDebug(CAPTURE)

    def test_read(self):
        d = self.d
        self.assertTrue(d.complete)
        self.assertEqual(d.bad, 0)
        self.assertEqual(len(d.all) + 2, d.end["records"])  # the count includes header and end
        self.assertEqual(d.header["units_per_ns"], 1000)
        self.assertAlmostEqual(d.last_time(), 0.1)
        self.assertEqual(d.counts()["fcreate"], 174)

    def test_values_cleaned(self):
        self.assertFalse([r for r in self.d.all if "__V" in str(r.get("val", ""))])

    def test_factory(self):
        f = self.d.factory()
        self.assertEqual(len(f["overrides"]), 10)
        self.assertEqual({o["outcome"] for o in f["overrides"]},
                         {"added", "kept", "replaced", "identical", "duplicate"})
        late = [o for o in f["overrides"] if "late" in o]
        self.assertEqual([(o["orig"], o["ovrd"]) for o in late], [("cfg_obj", "cfg_obj2")])
        pkt = next(g for g in f["creates"] if g["req"] == "pkt")
        self.assertEqual(pkt["results"], {"huge_pkt": 10})
        self.assertEqual(pkt["chains"], ["pkt -> big_pkt -> huge_pkt"])
        self.assertEqual({c["what"] for c in f["conflicts"]},
                         {"kept", "replaced", "identical", "duplicate", "late", "shadowed",
                          "unused", "chain"})
        used = {(o["orig"], o["ovrd"]): o["used"] for o in f["overrides"] if o["used"] is not None}
        self.assertEqual(used[("pkt", "big_pkt")], 10)
        self.assertIn("huge_pkt", f["types"])

    def test_replacement_trace(self):
        rows = self.d.replacement_trace("big_pkt")
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(r["res"] == "huge_pkt" for r in rows))
        inst = self.d.replacement_trace("uvm_test_top.e.ag.sqr.top.b")
        self.assertEqual([(r["req"], r["res"]) for r in inst], [("pkt_seq", "pkt_seq_slow")])
        # the instance override as the test bench set it: a pattern
        self.assertEqual(uvmdebug.chain_text(inst[0]), "pkt_seq -> pkt_seq_slow @*.top.b")

    def test_topology(self):
        t = self.d.topology()
        self.assertEqual(t["roots"], ["uvm_test_top"])
        n = t["nodes"]
        self.assertEqual(n["uvm_test_top.e.ag"]["cat"], "agent")
        self.assertIn(SQR, n["uvm_test_top.e.ag"]["children"])
        self.assertIn(["uvm_test_top.e.ag.d.ap", "uvm_test_top.e.s.imp"], t["connections"])
        self.assertEqual(self.d.drivers_of_sequencers(), {SQR: ["uvm_test_top.e.ag.d"]})
        self.assertIn("counts", n[SQR])

    def test_sequences_and_items(self):
        seqs, items = self.d.sequence_tree()
        self.assertEqual(len(seqs), 5)
        top = next(s for s in seqs if s["type"] == "top_seq")
        self.assertEqual(sorted(seqs[k]["type"] for k in top["children"]),
                         ["lock_seq", "lock_seq", "pkt_seq", "pkt_seq_slow"])
        self.assertTrue(all(s["end"] is not None for s in seqs))
        self.assertEqual(len(items), 10)
        self.assertEqual(sum(s["items"] for s in seqs), 10)
        for it in items:
            self.assertTrue(it["request"] <= it["grant"] <= it["send"] <= it["done"], it)
            # each item carries exactly the driver message printed while it was in flight
            self.assertEqual([m["msg"] for m in it["msgs"]], [it["val"]], it)

    def test_arbitration_and_locks(self):
        (a,) = self.d.arbitration()
        self.assertEqual((a["sqr"], a["mode"], a["requests"], a["grants"]),
                         (SQR, "UVM_SEQ_ARB_STRICT_FIFO", 10, 10))
        self.assertEqual(a["max_waiting"], 3)
        self.assertAlmostEqual(a["wait_max"], 0.07)
        kinds = sorted((x["kind"], x["how"]) for x in self.d.locks())
        self.assertEqual(kinds, [("grab", "release"), ("lock", "release")])
        self.assertTrue(all(x["request"] <= x["granted"] <= x["released"] for x in self.d.locks()))

    def test_resources(self):
        r = self.d.resources()
        self.assertEqual((len(r["config"]), len(r["pool"]), len(r["lookups"])), (23, 4, 1))
        trace = self.d.lookup_trace("knob")
        self.assertEqual([(x["op"], x["ok"]) for x in trace], [("set", 1), ("get", 1)])
        self.assertEqual([x["src"] for x in self.d.lookup_trace("mode")], ["lookup"])
        miss = [x for x in r["config"] if x["field"] == "missing_knob"]
        self.assertEqual([x["ok"] for x in miss], [0])
        mode = next(x for x in r["pool"] if x["name"] == "mode")
        self.assertEqual(mode["val"], '"fast"')

    def test_phases_and_objections(self):
        names = [p["phase"] for p in self.d.phases()]
        self.assertLess(names.index("build"), names.index("run"))
        self.assertTrue(any(o["comp"] == "uvm_test_top" and o["raised"] >= 1
                            for o in self.d.objections()))

    def test_streams(self):
        streams = {s["name"]: s for s in self.d.streams(lambda t: round(t * 1000), 101)}
        items = streams["items " + SQR]["items"]
        self.assertEqual(len(items), 10)
        self.assertEqual([i[0] for i in items], sorted(i[0] for i in items))
        self.assertTrue(all(i[3]["driver"] == "uvm_test_top.e.ag.d" for i in items))
        for name, s in streams.items():
            if s["kind"] in ("uvm-seq", "uvm-phase"):  # lanes are packed without overlap
                for a, b in zip(s["items"], s["items"][1:]):
                    self.assertLessEqual(a[1], b[0], name)
        self.assertIn("locks " + SQR, streams)
        self.assertEqual(len(streams["writes uvm_test_top.e.ag.d.ap"]["items"]), 10)

    def test_viewer_data_is_json(self):
        v = self.d.viewer_data(lambda t: round(t * 1000))
        json.dumps(v)
        self.assertEqual(v["summary"]["sequences"], 5)
        self.assertEqual(v["arb"][0]["wait_max"], 70)

    def test_reports(self):
        for view in uvmdebug.VIEWS:
            out = []
            uvmdebug.report(self.d, view, {"trace": "pkt", "lookups": "mode"}.get(view),
                            out=out.append)
            self.assertTrue(out, view)
        out = []
        uvmdebug.report(self.d, "trace", "pkt", out=out.append)
        self.assertIn("[pkt -> big_pkt -> huge_pkt]", "\n".join(out))

    def test_partial_capture(self):
        """A run cut short: no end record and a broken last line."""
        with open(CAPTURE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(lines[:300]) + "\n" + lines[300][:20])
        try:
            d = UvmDebug(path)
            self.assertFalse(d.complete)
            self.assertEqual(d.bad, 1)
            self.assertEqual(len(d.all), 299)
            d.summary()
            d.streams(lambda t: t, 1.0)
        finally:
            os.unlink(path)


class VdbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.vcd = os.path.join(cls.tmp, "w.vcd")
        with open(cls.vcd, "w") as f:
            f.write(VCD)
        cls.path = os.path.join(cls.tmp, "run.vdb")
        vdb.build(db_args(cls.path, vcd=cls.vcd, uvm_debug=CAPTURE, uvm_src=[TB_SRC]))
        cls.db = vdb.Vdb(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.db.con.close()
        for n in os.listdir(cls.tmp):
            os.unlink(os.path.join(cls.tmp, n))
        os.rmdir(cls.tmp)

    def test_tables(self):
        t = self.db.tables()
        self.assertEqual(t["uvm_records"], 659)
        self.assertEqual((t["uvm_components"], t["uvm_sequences"], t["uvm_items"]), (23, 5, 10))
        self.assertEqual((t["uvm_overrides"], t["uvm_conflicts"], t["uvm_creates"]), (10, 8, 174))
        self.assertEqual((t["uvm_config"], t["uvm_resources"], t["uvm_lookups"]), (23, 4, 1))
        self.assertEqual(t["signals"], 2)
        self.assertEqual(t["scopes"], 2)
        self.assertGreater(t["transactions"], 10)
        self.assertEqual(self.db.meta["wave_unit"], "ns")

    def test_search(self):
        rows, secs = self.db.search("huge_pkt")
        kinds = {r[0] for r in rows}
        self.assertIn("class", kinds)  # from the test bench source
        self.assertLess(secs, 1.0)
        rows, _ = self.db.search("knob", kind="uvm_config")
        self.assertTrue(rows and all(r[0] == "uvm_config" for r in rows))
        rows, _ = self.db.search("seq_item_port", kind="uvm_component")
        self.assertIn("uvm_test_top.e.ag.d.seq_item_port", [r[1] for r in rows])
        rows, _ = self.db.search("st", kind="signal")  # shorter than a trigram: LIKE
        self.assertEqual([r[1] for r in rows], ["top.u.st"])
        rows, _ = self.db.search("top.u", kind="scope")
        self.assertEqual([r[1] for r in rows], ["top.u"])

    def test_values(self):
        db = self.db
        self.assertEqual(db.value_at("top.u.st", db.parse_time("7ns"))[1:], ("0010", 5))
        self.assertEqual(db.value_at("u.clk", 10)[1:], ("0", 10))
        self.assertEqual(db.parse_time("1.5us"), 1500)
        with self.assertRaises(KeyError):
            db.value_at("nope", 0)

    def test_uvm_round_trip(self):
        back = self.db.uvm_debug()
        orig = UvmDebug(CAPTURE)
        a, b = back.summary(), orig.summary()
        self.assertEqual(os.path.realpath(a.pop("file")), os.path.realpath(b.pop("file")))
        self.assertEqual(a, b)
        self.assertEqual(back.factory()["creates"], orig.factory()["creates"])

    def test_fill_args(self):
        a = argparse.Namespace(tree=None, vcd=None, uvm_debug=None, log=[], cov=[], uvm_src=[])
        self.db.fill_args(a)
        self.assertEqual(os.path.realpath(a.vcd), os.path.realpath(self.vcd))
        self.assertEqual(os.path.realpath(a.uvm_debug), os.path.realpath(CAPTURE))
        self.assertEqual([os.path.realpath(p) for p in a.uvm_src], [os.path.realpath(TB_SRC)])

    def test_missing_input_refused(self):
        out = os.path.join(self.tmp, "bad.vdb")
        with self.assertRaises(SystemExit):
            vdb.build(db_args(out, vcd=self.vcd, uvm_src=[os.path.join(self.tmp, "no_such.sv")]))
        self.assertFalse(os.path.exists(out))

    def test_cli(self):
        r = run_ods("db", "search", self.path, "pkt_seq_slow", "--limit", "3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("matches in", r.stdout)
        r = run_ods("uvm-debug", "--db", self.path, "factory")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pkt -> big_pkt -> huge_pkt", r.stdout)
        r = run_ods("db", "query", self.path, "select count(*) as n from uvm_items", "--json")
        self.assertEqual(json.loads(r.stdout), [{"n": 10}])


class PageTest(unittest.TestCase):
    """ods.py html from the capture alone: the data the page is built on."""

    @classmethod
    def setUpClass(cls):
        fd, cls.out = tempfile.mkstemp(suffix=".html")
        os.close(fd)
        r = run_ods("html", "--uvm-debug", CAPTURE, "--uvm-src", TB_SRC, "--out", cls.out)
        if r.returncode:
            raise AssertionError(r.stderr)
        with open(cls.out, encoding="utf-8") as f:
            page = f.read()
        m = re.search(r'<script id="ods-data" type="application/json">(.*?)</script>', page, re.S)
        cls.D = json.loads(m.group(1))

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.out)

    def test_units(self):
        self.assertEqual((self.D["meta"]["unit"], self.D["meta"]["end"]), ("ps", 101))

    def test_items_correlate_to_source(self):
        fid = next(k for k, f in self.D["files"].items() if f["name"] == "t_uvm_ovs_debug.v")
        st = next(s for s in self.D["txn"] if s["name"] == "items " + SQR)
        for t0, t1, label, at in st["items"]:
            self.assertEqual((at["type"], at["src"]), ("huge_pkt", [fid, 38]))  # class huge_pkt
            self.assertEqual(at["seqsrc"][0], fid)
            self.assertTrue(label.startswith("huge_pkt "))
            self.assertEqual([(m[2], m[3], m[4]) for m in at["msgs"]], [(176, at["val"], fid)])
            self.assertTrue(t0 <= at["send"] <= t1)

    def test_resource_views(self):
        u = self.D["uvmdbg"]
        self.assertEqual(len(u["config"]), 23)
        self.assertEqual({r["name"] for r in u["pool"]}, {"cfg", "early_knob", "knob", "mode"})
        self.assertTrue(all(isinstance(r["t"], int) for r in u["config"]))


# -- scale ----------------------------------------------------------------------
def vcd_code(i):
    s = ""
    while True:
        s += chr(33 + i % 94)
        i //= 94
        if not i:
            return s


def write_vcd(path, n_signals, n_changes, per_scope=100):
    codes = [vcd_code(i) for i in range(n_signals)]
    widths = [8 if i % 4 == 0 else 1 for i in range(n_signals)]
    with open(path, "w") as f:
        f.write("$timescale 1ps $end\n$scope module tb $end\n")
        for i in range(n_signals):
            if i % per_scope == 0:
                f.write(("$upscope $end\n" if i else "") + f"$scope module blk{i // per_scope} $end\n")
            rng = " [7:0]" if widths[i] == 8 else ""
            f.write(f"$var wire {widths[i]} {codes[i]} sig{i}{rng} $end\n")
        f.write("$upscope $end\n$upscope $end\n$enddefinitions $end\n")
        step = max(1, n_signals // 10)  # signals that change at each time
        t = k = 0
        while k < n_changes:
            out = [f"#{t * 10}\n"]
            base = (t * step) % n_signals
            for j in range(min(step, n_changes - k)):
                i = (base + j) % n_signals
                if widths[i] == 1:  # each signal changes every 10th step: toggle each time
                    out.append(f"{(t // 10 + i) & 1}{codes[i]}\n")
                else:
                    out.append(f"b{(t * 31 + i) & 255:b} {codes[i]}\n")
            k += len(out) - 1
            t += 1
            f.write("".join(out))
    return t * 10


def write_capture(path, n_agents, n_items):
    """A synthetic --uvm-debug capture: n_agents agents, n_items items in all."""
    def rec(f, **r):
        f.write(json.dumps(r, separators=(",", ":")) + "\n")
    n = 0
    with open(path, "w") as f:
        rec(f, k="header", t=0.0, tool="ovs_uvm_debug", format=1, uvm="synthetic",
            units_per_ns=1000, file=path)
        rec(f, k="comp", t=0.0, path="uvm_test_top", name="uvm_test_top", type="test", cat="test",
            parent="", depth=0, id=0, conn=[])
        for a in range(n_agents):
            ag = f"uvm_test_top.ag{a}"
            for path_, name, typ, cat, parent, conn in (
                    (ag, f"ag{a}", "agent", "agent", "uvm_test_top", []),
                    (ag + ".sqr", "sqr", "sequencer", "sequencer", ag, []),
                    (ag + ".sqr.seq_item_export", "seq_item_export", "export", "port", ag + ".sqr",
                     []),
                    (ag + ".d", "d", "driver", "driver", ag, []),
                    (ag + ".d.seq_item_port", "seq_item_port", "port", "port", ag + ".d",
                     [ag + ".sqr.seq_item_export"])):
                rec(f, k="comp", t=0.0, path=path_, name=name, type=typ, cat=cat, parent=parent,
                    depth=path_.count("."), id=n, conn=conn)
                n += 1
            rec(f, k="cfg", t=0.0, op="set", cntxt="uvm_test_top", scope=ag + ".*",
                field=f"knob{a}", ok=1, n=1, type="int", val=str(a))
            rec(f, k="seq", t=0.0, op="start", id=a + 1, name=f"{ag}.sqr.s{a}", type="pkt_seq",
                sqr=ag + ".sqr", parent=0, prio=100)
        for i in range(n_items):
            a, t = i % n_agents, i * 0.01
            sqr, val = f"uvm_test_top.ag{a}.sqr", f"n={i} data=0x{i & 255:x}"
            for op, dt in (("request", 0.0), ("grant", 0.001), ("send", 0.002)):
                rec(f, k="item", t=t + dt, op=op, id=100000 + i, tid=i, seq=a + 1, sqr=sqr,
                    type="pkt", val=val)
            rec(f, k="msg", t=t + 0.005, sev="UVM_INFO", id="DRV", comp=f"uvm_test_top.ag{a}.d",
                file="tb.sv", line=42, msg=val)
            rec(f, k="item", t=t + 0.009, op="done", id=100000 + i, tid=i, seq=a + 1, sqr=sqr,
                type="pkt", val=val)
        end = n_items * 0.01
        for a in range(n_agents):
            rec(f, k="seq", t=end, op="end", id=a + 1, state="FINISHED")
        rec(f, k="end", t=end, why="post_run_test", records=0)


class VdbScaleTest(unittest.TestCase):
    """Testbench-scale database: open in under 10 s, indexed search in under 1 s."""

    def test_scale(self):
        big = os.environ.get("ODS_BENCH") == "1"
        n_sig, n_chg, n_items = (20000, 2000000, 50000) if big else (2000, 200000, 5000)
        tmp = tempfile.mkdtemp()
        try:
            vcd, cap, out = (os.path.join(tmp, n) for n in ("w.vcd", "c.jsonl", "big.vdb"))
            t0 = time.perf_counter()
            write_vcd(vcd, n_sig, n_chg)
            write_capture(cap, 50, n_items)
            t_gen = time.perf_counter() - t0
            t0 = time.perf_counter()
            vdb.build(db_args(out, vcd=vcd, uvm_debug=cap))
            t_build = time.perf_counter() - t0
            t0 = time.perf_counter()
            db = vdb.Vdb(out)
            tables = db.tables()
            t_open = time.perf_counter() - t0
            searches = {}
            for text, kind in (("sig1234", None), ("blk7", "scope"), ("knob42", None),
                               ("n=4321 ", "message"), ("ag17.d", "uvm_component")):
                rows, secs = db.search(text, kind=kind)
                self.assertTrue(rows, text)
                searches[text] = secs
            t0 = time.perf_counter()
            full, val, _at = db.value_at("tb.blk3.sig301", n_chg // 2)
            t_value = time.perf_counter() - t0
            self.assertEqual(full, "tb.blk3.sig301")
            self.assertIsNotNone(val)
            t0 = time.perf_counter()
            items = db.query("SELECT COUNT(*) FROM uvm_items WHERE sqr = ?",
                             ("uvm_test_top.ag7.sqr",))[1][0][0]
            t_items = time.perf_counter() - t0
            self.assertEqual(items, n_items // 50)
            db.con.close()
            size = os.path.getsize(out) / 2 ** 20
            self.assertEqual(tables["changes"], n_chg)
            self.assertLess(t_open, 10.0)
            self.assertLess(max(searches.values()), 1.0)
            self.assertLess(t_value, 1.0)
            report = (f"\nvdb scale: {n_sig} signals, {tables['changes']} changes, "
                      f"{tables['uvm_records']} UVM records ({size:.0f} MB): generate {t_gen:.1f}s, "
                      f"build {t_build:.1f}s, open {t_open * 1000:.0f} ms, search "
                      f"{max(searches.values()) * 1000:.1f} ms max, value {t_value * 1000:.1f} ms, "
                      f"items of one sequencer {t_items * 1000:.1f} ms\n")
            sys.stderr.write(report)
        finally:
            for n in os.listdir(tmp):
                os.unlink(os.path.join(tmp, n))
            os.rmdir(tmp)


if __name__ == "__main__":
    unittest.main()
