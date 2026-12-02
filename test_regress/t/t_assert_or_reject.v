// DESCRIPTION: Verilator: an 'or' of multi-cycle sequences fails when every operand fails
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// verilog_format: off
`define stop $stop
`define checkd(gotv,expv) do if ((gotv) !== (expv)) begin $write("%%Error: %s:%0d:  got=%0d exp=%0d\n", `__FILE__,`__LINE__, (gotv), (expv)); `stop; end while(0);
// verilog_format: on

// IEEE 1800-2023 16.9.7: 'seq1 or seq2' matches when either operand matches,
// so a property that requires it fails on the clock edge where the last
// operand fails. Unless noted, only the attempt at cyc 5 (the posedge at time
// 55) is non-vacuous; later posedges are at 65, 75 and 85.

module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = cyc == 5;
  wire a_twice = cyc == 5 || cyc == 6;
  wire never = 1'b0;
  wire x_at0 = cyc == 5;
  wire x_at0_1 = cyc == 5 || cyc == 6;
  wire x_at1 = cyc == 6;
  wire y_at2 = cyc == 7;
  wire y_at3 = cyc == 8;

  // Failures of each property, and the time of its last failure; passes up to
  // the edge at 95, well before the checks
  int n[1:15];
  time t_last[1:15];
  int p[1:15];
  initial
    for (int i = 1; i <= 15; ++i) begin
      n[i] = 0;
      p[i] = 0;
    end
  function automatic void failed(int i);
    n[i]++;
    t_last[i] = $time;
  endfunction
  function automatic void passed(int i);
    if ($time < 100) p[i]++;
  endfunction

  // Both fixed-length operands fail: fails at +2 (75)
  O1: assert property (@(posedge clk) a |-> (##1 never) or (##2 never)) else failed(1);
  // The longer operand holds: passes
  O2: assert property (@(posedge clk) a |-> (##1 never) or (##2 y_at2)) else failed(2);
  // Equal lengths, both fail: fails at +1 (65)
  O3: assert property (@(posedge clk) a |-> (##1 never) or (##1 x_at0)) else failed(3);
  // A ranged operand: fails at +3 (85)
  O4: assert property (@(posedge clk) a |-> (##[1:2] never) or (##3 never)) else failed(4);
  // A ranged operand that holds: passes
  O5: assert property (@(posedge clk) a |-> (##[1:2] x_at1) or (##3 never)) else failed(5);
  // The first operand fails at once, the second at +2 (75)
  O6: assert property (@(posedge clk) a |-> (never ##1 1'b1) or (##2 never)) else failed(6);
  // Non-overlapped implication: the consequent starts at +1, fails at +2 (75)
  O7: assert property (@(posedge clk) a |=> (##1 never) or never) else failed(7);
  // A repetition fails at +1, the delay at +3 (85)
  O8: assert property (@(posedge clk) a |-> (x_at0[*2]) or (##3 never)) else failed(8);
  // The repetition holds: passes
  O9: assert property (@(posedge clk) a |-> (x_at0_1[*2]) or (##3 never)) else failed(9);
  // No implication, an attempt on every edge: only the attempt at cyc 6
  // fails, at cyc 7 (75)
  O10: assert property (@(posedge clk) (cyc != 6) or (##1 cyc != 7)) else failed(10);
  // Three operands, the last to end holds: passes
  O11: assert property (@(posedge clk) a |-> (##1 never) or (##3 y_at3) or (##2 never))
  else failed(11);
  // Two attempts, at cyc 5 and 6: they fail at 75 and 85
  O12: assert property (@(posedge clk) a_twice |-> (##1 never) or (##2 never)) else failed(12);
  // The 'or' matches at +1, so its negation fails there (65) and runs no pass
  // action for that attempt: 9 passes up to 95, all vacuous
  O13: assert property (@(posedge clk) a |-> not ((##1 x_at1) or (##2 never)))
    passed(13);
  else failed(13);
  // Disabled while the attempt is in flight: never fails
  O14: assert property (@(posedge clk) disable iff (cyc == 7) a |-> (##1 never) or (##2 never))
  else failed(14);
  // No implication, an attempt on every edge: the 'or' never matches, so its
  // negation never fails; the attempts at cyc 5 and 6 both pass at cyc 7 (75),
  // and every other attempt one edge after it starts: 9 passes up to 95
  O15: assert property (@(posedge clk) not ((##1 never) or (x_at0 ##1 x_at1 ##1 never)))
    passed(15);
  else failed(15);

  initial begin
    repeat (14) @(posedge clk);
    `checkd(n[1], 1);
    `checkd(t_last[1], 75);
    `checkd(n[2], 0);
    `checkd(n[3], 1);
    `checkd(t_last[3], 65);
    `checkd(n[4], 1);
    `checkd(t_last[4], 85);
    `checkd(n[5], 0);
    `checkd(n[6], 1);
    `checkd(t_last[6], 75);
    `checkd(n[7], 1);
    `checkd(t_last[7], 75);
    `checkd(n[8], 1);
    `checkd(t_last[8], 85);
    `checkd(n[9], 0);
    `checkd(n[10], 1);
    `checkd(t_last[10], 75);
    `checkd(n[11], 0);
    `checkd(n[12], 2);
    `checkd(t_last[12], 85);
    `checkd(n[13], 1);
    `checkd(t_last[13], 65);
    `checkd(p[13], 9);
    `checkd(n[14], 0);
    `checkd(n[15], 0);
    `checkd(p[15], 9);
    $write("*-* All Finished *-*\n");
    $finish;
  end
endmodule
