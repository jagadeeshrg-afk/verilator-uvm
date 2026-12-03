// Experiment: 'not' of a multi-cycle 'or', with pass and fail counters. Each
// line gives the IEEE-correct counts.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire x_at1 = (cyc == 6);
  wire never = 1'b0;
  wire y0 = (cyc == 5);
  wire y1 = (cyc == 6);

  int r1 = 0, p1 = 0, f1 = 0, p2 = 0, f2 = 0, p3 = 0, f3 = 0, r3 = 0, p4 = 0, f4 = 0;

  // Counts the implication attempts
  R1: assert property (@(posedge clk) a |-> 1'b1) r1++;
  // The inner 'or' matches at +1, so the attempt at cyc 5 fails there
  N1: assert property (@(posedge clk) a |-> not ((##1 x_at1) or (##2 never))) p1++;
  else f1++;
  // The inner 'or' fails at +2, so every attempt passes
  N2: assert property (@(posedge clk) a |-> not ((##1 never) or (##2 never))) p2++;
  else f2++;
  // Counts completed two-cycle attempts (the last one is still pending)
  R3: assert property (@(posedge clk) 1'b1 ##1 1'b1) r3++;
  // No implication: only the attempt at cyc 6 matches the inner 'or', at once
  N3: assert property (@(posedge clk) not ((cyc == 6) or (##1 cyc == 7))) p3++;
  else f3++;
  // No implication: the attempts at cyc 5 and 6 both see the inner 'or' fail on
  // the edge at cyc 7, so both pass there; the inner 'or' never matches, so
  // nothing may fail, and every completed attempt passes
  N4: assert property (@(posedge clk) not ((##1 never) or (y0 ##1 y1 ##1 never))) p4++;
  else f4++;

  initial begin
    // Report after the last edge's actions have run
    repeat (20) @(posedge clk);
    @(negedge clk);
    $display("N1 a |-> not (or), inner matches : passes=%0d (standard %0d) fails=%0d (standard 1)",
             p1, r1 - 1, f1);
    $display("N2 a |-> not (or), inner fails   : passes=%0d (standard %0d) fails=%0d (standard 0)",
             p2, r1, f2);
    $display("N3 not (or), one inner match     : passes=%0d (standard %0d) fails=%0d (standard 1)",
             p3, r3 - 1, f3);
    $display("N4 not (or), two fail one edge   : passes=%0d (standard %0d) fails=%0d (standard 0)",
             p4, r3, f4);
    $finish;
  end
endmodule
