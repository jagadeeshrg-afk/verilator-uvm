// Experiment: ranged goto repetition b[->M:N] followed by a check.
// Only the attempt at cyc == 5 is non-vacuous. b is true at +0 and +3 (and +6 for
// the three-occurrence cases). A ranged goto matches at each of its M..N
// occurrences, so the property fails once the Nth occurrence has passed without
// the check holding after any of them.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire b_at0_3 = (cyc == 5) || (cyc == 8);
  wire b_at0_3_6 = (cyc == 5) || (cyc == 8) || (cyc == 11);
  wire c_at1 = (cyc == 6);
  wire c_at2 = (cyc == 7);
  wire c_at4 = (cyc == 9);
  wire c_never = 1'b0;

  int r1 = 0, r2 = 0, r3 = 0, r4 = 0, r5 = 0, r6 = 0, r7 = 0;

  // Should PASS: c follows the first occurrence.
  R1: assert property (@(posedge clk) a |-> b_at0_3[->1:2] ##1 c_at1) else r1++;
  // Should PASS: c follows the second occurrence.
  R2: assert property (@(posedge clk) a |-> b_at0_3[->1:2] ##1 c_at4) else r2++;
  // Should FAIL once: c follows neither occurrence (decided at +4).
  R3: assert property (@(posedge clk) a |-> b_at0_3[->1:2] ##1 c_at2) else r3++;
  // Should FAIL once: c never true (decided at +4).
  R4: assert property (@(posedge clk) a |-> b_at0_3[->1:2] ##1 c_never) else r4++;
  // Should FAIL once: three occurrences, c never (decided at +7).
  R5: assert property (@(posedge clk) a |-> b_at0_3_6[->1:3] ##1 c_never) else r5++;
  // Should PASS: a third occurrence may still come, so a weak property never fails.
  R6: assert property (@(posedge clk) a |-> b_at0_3[->2:3] ##1 c_at1) else r6++;
  // Should PASS: c follows the third occurrence.
  R7: assert property (@(posedge clk) a |-> b_at0_3_6[->2:3] ##1 (cyc == 12)) else r7++;

  initial begin
    repeat (25) @(posedge clk);
    $display("R1 [->1:2], c after 1st         : fails=%0d (standard 0)", r1);
    $display("R2 [->1:2], c after 2nd         : fails=%0d (standard 0)", r2);
    $display("R3 [->1:2], c after neither     : fails=%0d (standard 1)", r3);
    $display("R4 [->1:2], c never             : fails=%0d (standard 1)", r4);
    $display("R5 [->1:3], 3 b's, c never      : fails=%0d (standard 1)", r5);
    $display("R6 [->2:3], only 2 b's          : fails=%0d (standard 0)", r6);
    $display("R7 [->2:3], c after 3rd         : fails=%0d (standard 0)", r7);
    $finish;
  end
endmodule
