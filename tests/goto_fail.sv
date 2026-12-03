// Experiment: with the goto repetition fix, are failures after b[->N] still reported?
// Each property is non-vacuous only at cyc == 5. For each, the IEEE-correct outcome is given.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire b_at0_3 = (cyc == 5) || (cyc == 8);
  wire b_at2 = (cyc == 7);
  wire b_at1_3 = (cyc == 6) || (cyc == 8);
  wire b_at0_3_6 = (cyc == 5) || (cyc == 8) || (cyc == 11);
  wire c_at1 = (cyc == 6);
  wire c_at2 = (cyc == 7);
  wire c_at4 = (cyc == 9);
  wire c_never = 1'b0;

  int f1 = 0, f2 = 0, f3 = 0, f4 = 0, f5 = 0, f6 = 0, f7 = 0, f8 = 0;

  // Should FAIL: first b at +0, so c is needed at +1.
  F1: assert property (@(posedge clk) a |-> b_at0_3[->1] ##1 c_at4) else f1++;
  // Should FAIL: first b at +2, c never true.
  F2: assert property (@(posedge clk) a |-> b_at2[->1] ##1 c_never) else f2++;
  // Should FAIL: consequent starts at +1, first b at +1, so c is needed at +2.
  F3: assert property (@(posedge clk) a |=> b_at1_3[->1] ##1 c_at4) else f3++;
  // Should FAIL: second b at +3, so c is needed at +4; c is only at +1.
  F4: assert property (@(posedge clk) a |-> b_at0_3_6[->2] ##1 c_at1) else f4++;
  // Should PASS (fail count 0): first b at +0, c at +1.
  P5: assert property (@(posedge clk) a |-> b_at0_3[->1] ##1 c_at1) else f5++;
  // Should PASS: consequent starts at +1, first b at +1, c at +2.
  P6: assert property (@(posedge clk) a |=> b_at1_3[->1] ##1 c_at2) else f6++;
  // Should PASS: second b at +3, c at +4.
  P7: assert property (@(posedge clk) a |-> b_at0_3_6[->2] ##1 c_at4) else f7++;
  // Reference without goto: should FAIL.
  F8: assert property (@(posedge clk) a |-> c_at4) else f8++;

  initial begin
    repeat (25) @(posedge clk);
    $display("F1 b[->1] at +0, c only at +4      : fails=%0d (standard 1)", f1);
    $display("F2 b[->1] at +2, c never           : fails=%0d (standard 1)", f2);
    $display("F3 |=> b[->1] at +1, c only at +4  : fails=%0d (standard 1)", f3);
    $display("F4 b[->2] at +0,+3, c only at +1   : fails=%0d (standard 1)", f4);
    $display("P5 b[->1] at +0, c at +1           : fails=%0d (standard 0)", f5);
    $display("P6 |=> b[->1] at +1, c at +2       : fails=%0d (standard 0)", f6);
    $display("P7 b[->2] at +0,+3, c at +4        : fails=%0d (standard 0)", f7);
    $display("F8 no goto, c only at +4           : fails=%0d (standard 1)", f8);
    $finish;
  end
endmodule
