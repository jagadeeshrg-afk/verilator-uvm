// DESCRIPTION: Verilator: an attempt that passes on the edge where another fails runs its pass action
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// verilog_format: off
`define stop $stop
`define checkd(gotv,expv) do if ((gotv) !== (expv)) begin $write("%%Error: %s:%0d:  got=%0d exp=%0d\n", `__FILE__,`__LINE__, (gotv), (expv)); `stop; end while(0);
// verilog_format: on

// IEEE 1800-2023 16.12: every attempt runs its own action block, so when one
// attempt fails on a clock edge and another passes on it, both the fail and
// the pass action run.

module t (
    input clk
);
  int cyc = 0;
  int ref_imp = 0, ref_seq = 0;
  int p1 = 0, f1 = 0, p2 = 0, p3 = 0, f3 = 0, p4 = 0;

  wire a = cyc == 5;

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 20) begin
      `checkd(p1, ref_imp - 1);
      `checkd(f1, 1);
      `checkd(p2, ref_imp - 1);
      `checkd(p3, ref_seq - 2);
      `checkd(f3, 2);
      `checkd(p4, ref_seq - 2);
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end

  // Every attempt passes: counts the implication attempts
  R1: assert property (@(posedge clk) a |-> 1'b1) ref_imp++;
  // The attempt at cyc 5 fails at cyc 6, where the vacuous attempt at cyc 6 passes
  S1: assert property (@(posedge clk) a |-> ##1 cyc == 99) p1++;
  else f1++;
  // The same with no fail action
  S2: assert property (@(posedge clk) a |-> ##1 cyc == 99) p2++;

  // Every completed attempt passes: counts the two-cycle sequence attempts
  R3: assert property (@(posedge clk) 1'b1 ##1 1'b1) ref_seq++;
  // The attempt at cyc 6 fails at once, where the attempt at cyc 5 passes; the
  // attempt at cyc 7 fails at cyc 8
  S3: assert property (@(posedge clk) cyc != 6 ##1 cyc != 8) p3++;
  else f3++;
  // The same with no fail action
  S4: assert property (@(posedge clk) cyc != 6 ##1 cyc != 8) p4++;
endmodule
