// DESCRIPTION: Verilator: Verilog Test module
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 PlanV GmbH
// SPDX-License-Identifier: CC0-1.0

// verilog_format: off
`define stop $stop
`define checkh(gotv,expv) do if ((gotv) !== (expv)) begin $write("%%Error: %s:%0d:  got=%0x exp=%0x (%s !== %s)\n", `__FILE__,`__LINE__, (gotv), (expv), `"gotv`", `"expv`"); `stop; end while(0);
`define checkd(gotv,expv) do if ((gotv) !== (expv)) begin $write("%%Error: %s:%0d:  got=%0d exp=%0d\n", `__FILE__,`__LINE__, (gotv), (expv)); `stop; end while(0);
// verilog_format: on

module t (
    input clk
);

  int cyc;
  reg [63:0] crc;

  // Derive signals from non-adjacent CRC bits to avoid LFSR shift correlation
  wire a = crc[0];
  wire b = crc[4];
  wire c = crc[8];
  wire d = crc[12];

  int count_fail1 = 0;
  int count_fail2 = 0;
  int count_fail3 = 0;
  int count_fail4 = 0;
  int count_fail5 = 0;
  int count_fail6 = 0;
  int count_fail7 = 0;
  int count_fail8 = 0;
  int count_fail9 = 0;

  // Test: a[->2] |-> b (overlapping implication, 2 non-consecutive occurrences)
  assert property (@(posedge clk) a [-> 2] |-> b)
  else count_fail1 <= count_fail1 + 1;

  // Test: a[->1] |-> c (single occurrence, overlapping)
  assert property (@(posedge clk) a [-> 1] |-> c)
  else count_fail2 <= count_fail2 + 1;

  // Test: a[->3] |=> d (3 occurrences, non-overlapping implication)
  assert property (@(posedge clk) a [-> 3] |=> d)
  else count_fail3 <= count_fail3 + 1;

  // Test: standalone goto rep (no implication) -- exercises standalone visitor
  assert property (@(posedge clk) b [-> 2])
  else count_fail4 <= count_fail4 + 1;

  // Test: a[->1:2] |-> b -- basic range, NFA merge fan-out (M=1, N=2).
  assert property (@(posedge clk) a [-> 1: 2] |-> b)
  else count_fail5 <= count_fail5 + 1;

  // Test: a[->1:3] |-> c -- wider range.
  assert property (@(posedge clk) a [-> 1: 3] |-> c)
  else count_fail6 <= count_fail6 + 1;

  // Test: a[->2:5] |=> d -- non-overlapping implication, min > 1.
  assert property (@(posedge clk) a [-> 2: 5] |=> d)
  else count_fail7 <= count_fail7 + 1;

  // Test: a[->1:4] |-> b -- wider overlapping range.
  assert property (@(posedge clk) a [-> 1: 4] |-> b)
  else count_fail8 <= count_fail8 + 1;

  // Test: a[->2:2] is equivalent to a[->2].
  assert property (@(posedge clk) a [-> 2: 2] |-> b)
  else count_fail9 <= count_fail9 + 1;

  // Test: in a consequent, the first occurrence may be in the cycle the goto
  // repetition starts (IEEE 1800-2023 16.9.2: b[->1] is !b[*0:$] ##1 b, and
  // !b[*0:$] may match empty). Every attempt is vacuous except the one at
  // cyc == 10, so a pass count equal to count_ref means that attempt passed.
  wire start = (cyc == 10);
  wire occ_at_0_3 = (cyc == 10) || (cyc == 13);
  wire occ_at_1_3 = (cyc == 11) || (cyc == 13);
  wire occ_at_0_3_6 = (cyc == 10) || (cyc == 13) || (cyc == 16);
  int count_ref = 0;
  int count_pass_start = 0;
  int count_pass_nonovl = 0;
  int count_pass_second = 0;
  int count_fail_ok = 0;
  int count_fail_first_only = 0;

  assert property (@(posedge clk) start |-> 1'b1) count_ref++;
  // Occurrence in the start cycle, overlapping implication
  assert property (@(posedge clk) start |-> occ_at_0_3 [-> 1] ##1 (cyc == 11))
    count_pass_start++;
  else count_fail_ok++;
  // Occurrence in the first cycle of a non-overlapping consequent
  assert property (@(posedge clk) start |=> occ_at_1_3 [-> 1] ##1 (cyc == 12))
    count_pass_nonovl++;
  else count_fail_ok++;
  // Second occurrence counted from the start cycle
  assert property (@(posedge clk) start |-> occ_at_0_3_6 [-> 2] ##1 (cyc == 14))
    count_pass_second++;
  else count_fail_ok++;
  // b[->1] ends at the first occurrence only, so the later one at cyc == 13 must not match
  assert property (@(posedge clk) start |-> occ_at_0_3 [-> 1] ##1 (cyc == 14))
  else count_fail_first_only++;

  // Test: a failing check after an exact goto repetition in a consequent is
  // reported. b[->N] can end only at its N-th occurrence, so a false check after
  // it fails the attempt (only the attempt at cyc == 10 is non-vacuous).
  wire occ_at_2 = (cyc == 12);
  int count_fail_late = 0;
  int count_fail_nonovl = 0;
  int count_fail_second = 0;
  // Occurrence at cyc == 12, check at cyc == 13 is false
  assert property (@(posedge clk) start |-> occ_at_2 [-> 1] ##1 (cyc == 14))
  else count_fail_late++;
  // Non-overlapping: occurrence at cyc == 11, check at cyc == 12 is false
  assert property (@(posedge clk) start |=> occ_at_1_3 [-> 1] ##1 (cyc == 14))
  else count_fail_nonovl++;
  // Second occurrence at cyc == 13, check at cyc == 14 is false
  assert property (@(posedge clk) start |-> occ_at_0_3_6 [-> 2] ##1 (cyc == 11))
  else count_fail_second++;

  always @(posedge clk) begin
`ifdef TEST_VERBOSE
    $write("[%0t] cyc==%0d crc=%x a=%b b=%b c=%b d=%b\n", $time, cyc, crc, a, b, c, d);
`endif
    cyc <= cyc + 1;
    crc <= {crc[62:0], crc[63] ^ crc[2] ^ crc[0]};
    if (cyc == 0) begin
      crc <= 64'h5aef0c8d_d70a4497;
    end
    else if (cyc == 99) begin
      `checkh(crc, 64'hc77bb9b3784ea091);
      `checkd(count_fail1, 20);
      `checkd(count_fail2, 25);
      `checkd(count_fail3, 19);
      `checkd(count_fail4, 0);
      `checkd(count_fail5, 20);
      `checkd(count_fail6, 25);
      `checkd(count_fail7, 20);
      `checkd(count_fail8, 20);
      `checkd(count_fail9, count_fail1);
      `checkd(count_pass_start, count_ref);
      `checkd(count_pass_nonovl, count_ref);
      `checkd(count_pass_second, count_ref);
      `checkd(count_fail_ok, 0);
      `checkd(count_fail_first_only, 1);
      `checkd(count_fail_late, 1);
      `checkd(count_fail_nonovl, 1);
      `checkd(count_fail_second, 1);
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule
