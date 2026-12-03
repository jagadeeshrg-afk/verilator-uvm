// Experiment: does goto repetition b[->N] accept a match of b in its first cycle?
// IEEE 1800-2023 16.9.2: b[->1] is (!b[*0:$] ##1 b). With an empty match of !b[*0:$] this
// reduces to b in the first cycle of the subsequence, so a first-cycle match is legal.
//
// Each assertion below is attempted every clock; all but the attempt at cyc==5 pass vacuously.
// R0 counts all attempts. For Gx: pass == R0 means the real attempt passed,
// pass == R0-1 with fail == 0 means it never completed, fail == 1 means it failed.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire b_at0 = (cyc == 5);                  // operand true in the start cycle only
  wire b_at1 = (cyc == 6);                  // operand true one cycle later only
  wire b_at0_3 = (cyc == 5) || (cyc == 8);  // start cycle and three cycles later
  wire b_at2_4 = (cyc == 7) || (cyc == 9);
  wire c_at1 = (cyc == 6);
  wire c_at2 = (cyc == 7);
  wire c_at4 = (cyc == 9);
  wire c_at5 = (cyc == 10);

  int r0 = 0;
  int p1 = 0, f1 = 0, p2 = 0, f2 = 0, p3 = 0, f3 = 0, p4 = 0, f4 = 0;
  int p5 = 0, f5 = 0, p6 = 0, f6 = 0, p7 = 0, f7 = 0, p8 = 0, f8 = 0;

  R0: assert property (@(posedge clk) a |-> 1'b1) r0++;

  // Overlapped implication: the consequent starts in the antecedent's cycle.
  G1: assert property (@(posedge clk) a |-> b_at0[->1]) p1++; else f1++;
  G2: assert property (@(posedge clk) a |-> b_at0[->1] ##1 c_at1) p2++; else f2++;
  G3: assert property (@(posedge clk) a |-> b_at0_3[->2] ##1 c_at4) p3++; else f3++;
  G4: assert property (@(posedge clk) a |-> b_at2_4[->2] ##1 c_at5) p4++; else f4++;
  // Non-overlapped implication: the consequent starts one cycle later.
  G5: assert property (@(posedge clk) a |=> b_at1[->1]) p5++; else f5++;
  G6: assert property (@(posedge clk) a |=> b_at1[->1] ##1 c_at2) p6++; else f6++;
  // After an explicit ##1: the goto subsequence starts one cycle after a.
  G7: assert property (@(posedge clk) a |-> 1'b1 ##1 b_at1[->1] ##1 c_at2) p7++; else f7++;
  // Reference without goto, same timing as G2, to show the harness works.
  G8: assert property (@(posedge clk) a |-> b_at0 ##1 c_at1) p8++; else f8++;

  function automatic string verdict(int p, int f);
    if (f != 0) return "FAILED";
    if (p == r0) return "passed";
    return "never completed";
  endfunction

  initial begin
    repeat (20) @(posedge clk);
    $display("attempts=%0d", r0);
    $display("G1 a |-> b[->1]            b in start cycle          : %s (standard: passed)", verdict(p1, f1));
    $display("G2 a |-> b[->1] ##1 c      b in start cycle, c at +1 : %s (standard: passed)", verdict(p2, f2));
    $display("G3 a |-> b[->2] ##1 c      b at +0,+3, c at +4       : %s (standard: passed)", verdict(p3, f3));
    $display("G4 a |-> b[->2] ##1 c      b at +2,+4, c at +5       : %s (standard: passed)", verdict(p4, f4));
    $display("G5 a |=> b[->1]            b at +1                   : %s (standard: passed)", verdict(p5, f5));
    $display("G6 a |=> b[->1] ##1 c      b at +1, c at +2          : %s (standard: passed)", verdict(p6, f6));
    $display("G7 a |-> 1 ##1 b[->1] ##1 c  b at +1, c at +2        : %s (standard: passed)", verdict(p7, f7));
    $display("G8 a |-> b ##1 c (no goto) b at +0, c at +1          : %s (standard: passed)", verdict(p8, f8));
    $finish;
  end
endmodule
