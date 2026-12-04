#!/usr/bin/env python3
"""ODS tests: python3 -m unittest discover -s tests (from the ods folder).

The unit tests need nothing else. The traffic controller tests run when the
traffic flow's netlist and tb_simple's waveform exist (set ODS_TRAFFIC_JSON
and ODS_TRAFFIC_DIR, or use the default locations; wave.vcd from make
run-trace is the UVM testbench's) and are skipped otherwise.
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from odslib import coverage, sva, xmerge  # noqa: E402
from odslib.netlist import const_value, strip_comment  # noqa: E402
from odslib.vcd import Wave, format_value  # noqa: E402

VCD = """$timescale 1ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 4 " st [3:0] $end
$var wire 4 " st_alias [3:0] $end
$var wire 8 # bus [7:0] $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
b0 "
bx #
$end
#5
1!
b10 "
#10
0!
b1010x101 #
#15
1!
b11 "
#20
0!
"""


class VcdTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".vcd")
        with os.fdopen(fd, "w") as f:
            f.write(VCD)
        self.w = Wave(self.path)

    def tearDown(self):
        os.unlink(self.path)

    def test_values(self):
        st = self.w.find("top.st")
        self.assertEqual(st.trace.at(5), "0010")
        self.assertEqual(st.trace.before(5), "0000")
        self.assertEqual(st.trace.at(14), "0010")
        self.assertEqual(st.trace.last_change(14), 5)
        self.assertEqual(st.trace.next_change(5), 15)
        self.assertIs(self.w.find("top.st_alias").trace, st.trace)
        self.assertEqual(self.w.find("top.bus[7:0]").width, 8)
        self.assertEqual(self.w.end_time, 20)
        self.assertEqual(self.w.unit, "ns")
        self.assertEqual(self.w.parse_time("15ns"), 15)
        self.assertEqual(self.w.parse_time("0.01us"), 10)

    def test_format(self):
        bus = self.w.find("top.bus")
        self.assertEqual(format_value(bus.trace.at(0), 8), "xx")
        self.assertEqual(format_value(bus.trace.at(10), 8), "ax")
        self.assertEqual(format_value("0011", 4, enum={3: "THREE"}), "THREE")


# A verilator --x-prop trace: t.a and u.in are one net (code "), t.lone__Vxp has
# no signal, and v.raw shares a's code without a mask
XVCD = """$timescale 1ps $end
$scope module TOP $end
$scope module t $end
$var wire 1 ! clk $end
$var wire 8 " a [7:0] $end
$var wire 8 # a__Vxp [7:0] $end
$var wire 1 $ xbit $end
$var wire 1 % xbit__Vxp $end
$var wire 4 & lone__Vxp [3:0] $end
$scope module u $end
$var wire 8 " in [7:0] $end
$var wire 8 # in__Vxp [7:0] $end
$upscope $end
$upscope $end
$scope module v $end
$var wire 8 " raw [7:0] $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
b0 "
b11111111 #
0$
1%
b0 &
$end
#10
1!
b101 "
b11110000 #
1$
0%
#20
0!
b1010 #
"""


class XMergeTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".vcd")
        with os.fdopen(fd, "w") as f:
            f.write(XVCD)
        fd, self.out = tempfile.mkstemp(suffix=".vcd")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.path)
        os.unlink(self.out)

    def check(self, w):
        a = w.find("TOP.t.a")
        self.assertEqual([a.trace.at(t) for t in (0, 10, 20)],
                         ["xxxxxxxx", "xxxx0101", "0000x1x1"])
        self.assertEqual(w.find("TOP.t.u.in").trace.at(20), "0000x1x1")
        self.assertEqual([w.find("TOP.t.xbit").trace.at(t) for t in (0, 10)], ["x", "1"])
        self.assertEqual(w.find("TOP.v.raw").trace.at(10), "00000101")
        self.assertEqual(w.find("TOP.t.clk").trace.at(10), "1")
        self.assertIsNone(w.find("TOP.t.a__Vxp"))
        self.assertIsNone(w.find("TOP.t.u.in__Vxp"))
        self.assertIsNotNone(w.find("TOP.t.lone__Vxp"))

    def test_merge_wave(self):
        w = Wave(self.path)
        self.assertEqual(w.xmerged, 3)
        self.check(w)
        self.assertIsNotNone(Wave(self.path, xmerge=False).find("TOP.t.a__Vxp"))

    def test_merge_vcd(self):
        self.assertEqual(xmerge.merge_vcd(self.path, self.out), 3)
        w = Wave(self.out, xmerge=False)
        self.check(w)
        # The merged net keeps one code; raw needs its own
        self.assertIs(w.find("TOP.t.a").trace, w.find("TOP.t.u.in").trace)
        self.assertIsNot(w.find("TOP.t.a").trace, w.find("TOP.v.raw").trace)

    def test_merge_bits(self):
        self.assertEqual(xmerge.merge_bits("0101", "1001"), "x10x")

    def test_no_cause_note(self):
        from odslib import analysis
        note = analysis.no_cause_note({"initial": True, "driven": True, "unknown": True})
        self.assertIn("no assignment had run yet (X: nothing has written it)", note)
        note = analysis.no_cause_note({"initial": True, "driven": False, "unknown": True})
        self.assertIn("top-level input", note)
        self.assertEqual(xmerge.merge_bits("0101", "0000"), "0101")


class NetlistTest(unittest.TestCase):
    def test_const(self):
        self.assertEqual(const_value("4'h1"), (1, 4))
        self.assertEqual(const_value("32'sh1e"), (30, 32))
        self.assertEqual(const_value("1'bx"), (None, 1))
        self.assertEqual(const_value("8'd255"), (255, 8))

    def test_strip_comment(self):
        self.assertEqual(strip_comment('a = b; // note'), "a = b;")
        self.assertEqual(strip_comment('$display("a//b"); // c'), '$display("a//b");')


SV = """
module m (input clk, input rst_n, input a, input b);
  // a comment with assert property (fake)
  assert property (@(posedge clk) disable iff (!rst_n)
    $rose(a) |-> ##[1:3] !a)
    else $error("CHK_A: a stuck");
  L2: cover property (@(posedge clk) a ##1 b);
endmodule
"""


class SvaTest(unittest.TestCase):
    def test_find_and_parse(self):
        found = sva.find_assertions(SV)
        self.assertEqual([a["kind"] for a in found], ["assert", "cover"])
        self.assertEqual(found[0]["label"], "CHK_A")
        self.assertEqual(found[1]["label"], "L2")
        self.assertEqual(found[0]["line"], 4)
        p = sva.Parser(found[0]["tokens"]).prop()
        self.assertEqual(p["op"], "|->")
        self.assertEqual(p["edge"], "posedge")
        self.assertEqual(p["cons"][0][0], ("num", 1, 32))  # ##[1:3], bounds as expressions
        self.assertEqual(p["cons"][0][1], ("num", 3, 32))
        p2 = sva.Parser(found[1]["tokens"]).prop()
        self.assertIsNone(p2["op"])
        self.assertEqual(len(p2["ante"]), 2)

    def test_log(self):
        fd, path = tempfile.mkstemp(suffix=".log")
        with os.fdopen(fd, "w") as f:
            f.write("[295000] %Error: x_sva.sv:173: Assertion failed in top.sva: SVA_A21: long\n")
        try:
            msgs = sva.read_log([path])
        finally:
            os.unlink(path)
        self.assertEqual(msgs[0]["time"], 295000)
        self.assertEqual(msgs[0]["line"], 173)
        self.assertEqual(msgs[0]["scope"], "top.sva")


class CoverageTest(unittest.TestCase):
    def test_read(self):
        fd, path = tempfile.mkstemp(suffix=".dat")
        rec = "C '\x01f\x02a.sv\x01l\x0210\x01t\x02line\x01page\x02v_line/m\x01o\x02blk\x01h\x02top.m' 3\n"
        rec2 = "C '\x01f\x02a.sv\x01l\x0211\x01page\x02v_branch/m\x01o\x02if\x01h\x02top.m' 0\n"
        with os.fdopen(fd, "w", encoding="latin-1") as f:
            f.write("# SystemC::Coverage-3\n" + rec + rec2)
        try:
            pts, labels = coverage.load([path])
        finally:
            os.unlink(path)
        self.assertEqual(len(pts), 2)
        self.assertEqual(pts[0]["counts"], [3])
        self.assertEqual(pts[1]["type"], "branch")
        by_type, _ = coverage.summarize(pts)
        self.assertEqual(by_type["line"], [1, 1])
        self.assertEqual(by_type["branch"], [0, 1])


TRAFFIC_JSON = os.environ.get("ODS_TRAFFIC_JSON", os.path.expanduser(
    "~/.cache/traffic_vl/stems_tb_simple/Vsim_top.tree.json"))
TRAFFIC_DIR = os.environ.get("ODS_TRAFFIC_DIR", os.path.join(
    os.path.dirname(os.path.dirname(HERE)), "..", "nemotron", "projects", "traffic_controller",
    "sim", "verilator"))


def _traffic_skip_reason():
    """Why the traffic tests cannot run, or "" if they can.  They need
    tb_simple's waveform (make run-simple-trace): make run-trace writes
    wave.vcd from the UVM testbench, which the tb_simple netlist does not
    describe."""
    vcd = os.path.join(TRAFFIC_DIR, "wave.vcd")
    if not (os.path.exists(TRAFFIC_JSON) and os.path.exists(vcd)):
        return "traffic controller netlist or waveform not found"
    with open(vcd, errors="replace") as f:
        for line in f:
            if "$enddefinitions" in line:
                break
            if "$scope" in line and "uvm_pkg" in line:
                return ("wave.vcd is from the UVM testbench: run make run-simple-trace, "
                        "or set ODS_TRAFFIC_DIR to a folder with tb_simple's wave.vcd and run_simple.log")
    return ""


@unittest.skipIf(_traffic_skip_reason(), _traffic_skip_reason())
class TrafficTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from odslib.netlist import Design
        cls.d = Design(TRAFFIC_JSON)
        cls.w = Wave(os.path.join(TRAFFIC_DIR, "wave.vcd"))

    def test_drivers(self):
        net = self.d.nets["sim_top.tb.dut.state_q"]
        self.assertEqual({d.kind for d in net.drivers}, {"always_ff"})
        port = self.d.nets["sim_top.tb.dut.mode_i"]
        self.assertEqual([d.kind for d in port.drivers], ["port"])
        self.assertEqual(port.drivers[0].sources, ["sim_top.tb.vif.mode_i"])

    def test_why_chain(self):
        from odslib import analysis
        # the first EW green that times out: state_q becomes STATE_EW_YELLOW (2)
        tr = self.w.find("sim_top.tb.dut.state_q").trace
        t = next(t for t, v in zip(tr.times, tr.values) if v == "0010")
        chain = analysis.why(self.d, self.w, "sim_top.tb.dut.state_q", t, 3)
        self.assertEqual(chain[0]["value"], "STATE_EW_YELLOW")
        self.assertEqual(chain[1]["net"], "sim_top.tb.dut.state_d")
        self.assertEqual(chain[1]["causes"][0]["line"], 173)
        self.assertEqual(chain[2]["net"], "sim_top.tb.dut.timer_q")

    def test_no_clock_races(self):
        # tb_simple drives the DUT with nonblocking assignments, so no register
        # update may need inputs changed in the same time step as the edge
        from odslib.evaluate import Evaluator
        ev = Evaluator(self.d, self.w)
        for name in ("sim_top.tb.dut.state_q", "sim_top.tb.dut.timer_q"):
            for i, t in enumerate(self.w.find(name).trace.times):
                _te, causes = ev.causes(name, t)
                self.assertFalse(any(c.get("race") for c in causes), (name, t))
                # the value the run starts with comes from no clock edge
                self.assertEqual(bool(causes), i > 0, (name, t))

    def test_assertions_agree_with_log(self):
        res, _ = sva.collect(self.d, self.w, [os.path.join(TRAFFIC_DIR, "run_simple.log")])
        self.assertEqual(len(res), 29)
        for a in res:
            for ia in a["instances"]:
                self.assertTrue(ia["evaluated"], a["label"])
                self.assertTrue(ia["agrees_with_log"], a["label"])


if __name__ == "__main__":
    unittest.main()
