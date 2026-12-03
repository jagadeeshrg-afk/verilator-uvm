// Experiment: goto repetition inside negated properties and other wrappers.
// Only the attempt at cyc == 5 has a true; attempts with a false are decided at once.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire b_at0 = (cyc == 5);
  wire b_at2 = (cyc == 7);
  wire c_at1 = (cyc == 6);
  wire c_at3 = (cyc == 8);
  wire d_any = 1'b1;

  int n1 = 0, n2 = 0, n3 = 0, n4 = 0, o1 = 0, o2 = 0, w1 = 0, w2 = 0;

  // not (sequence): fails exactly when the sequence matches.
  N1: assert property (@(posedge clk) not (a ##0 b_at0 [-> 1] ##1 c_at1)) else n1++;  // matches: 1 fail
  N2: assert property (@(posedge clk) not (a ##0 b_at0 [-> 1] ##1 c_at3)) else n2++;  // no match: 0
  N3: assert property (@(posedge clk) not (a ##0 b_at2 [-> 1] ##1 c_at3)) else n3++;  // matches: 1 fail
  N4: assert property (@(posedge clk) a |-> not (b_at2 [-> 1] ##1 c_at1)) else n4++;   // no match: 0
  // or: one branch failing must not fail the property while the other passes.
  O1: assert property (@(posedge clk) a |-> (b_at2 [-> 1] ##1 c_at1) or (b_at2 [-> 1] ##1 c_at3)) else o1++;  // 0
  O2: assert property (@(posedge clk) a |-> (b_at2 [-> 1] ##1 c_at1) or (b_at0 [-> 1] ##1 c_at3)) else o2++;  // 1
  // and: both must hold.
  W1: assert property (@(posedge clk) a |-> (b_at2 [-> 1] ##1 c_at3) and (b_at0 [-> 1] ##1 c_at1)) else w1++;  // 0
  W2: assert property (@(posedge clk) a |-> (b_at2 [-> 1] ##1 c_at1) and (b_at0 [-> 1] ##1 c_at1)) else w2++;  // 1

  initial begin
    repeat (20) @(posedge clk);
    $display("N1 not, sequence matches        : fails=%0d (standard 1)", n1);
    $display("N2 not, sequence does not match : fails=%0d (standard 0)", n2);
    $display("N3 not, later occurrence matches: fails=%0d (standard 1)", n3);
    $display("N4 |-> not, no match            : fails=%0d (standard 0)", n4);
    $display("O1 or, second branch matches    : fails=%0d (standard 0)", o1);
    $display("O2 or, neither branch matches   : fails=%0d (standard 1)", o2);
    $display("W1 and, both branches match     : fails=%0d (standard 0)", w1);
    $display("W2 and, first branch fails      : fails=%0d (standard 1)", w2);
    $finish;
  end
endmodule
