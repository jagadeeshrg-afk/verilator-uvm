// Experiment: how far does the 'or' gap reach? Each property is non-vacuous only
// at cyc == 5, and in each the IEEE-correct result is given.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  wire a = (cyc == 5);
  wire x_never = 1'b0;
  wire y_never = 1'b0;
  wire x_at1 = (cyc == 6);
  wire y_at2 = (cyc == 7);

  int o1 = 0, o2 = 0, o3 = 0, o4 = 0, o5 = 0, o6 = 0;
  int pp = 0, pf = 0;

  // Fixed-length branches, both fail: should FAIL once.
  O1: assert property (@(posedge clk) a |-> (##1 x_never) or (##2 y_never)) else o1++;
  // Fixed-length branches, the second matches: should PASS.
  O2: assert property (@(posedge clk) a |-> (##1 x_never) or (##2 y_at2)) else o2++;
  // Same length, both fail: should FAIL once.
  O3: assert property (@(posedge clk) a |-> (##1 x_never) or (##1 y_never)) else o3++;
  // Ranged branch, both fail: should FAIL once.
  O4: assert property (@(posedge clk) a |-> (##[1:2] x_never) or (##3 y_never)) else o4++;
  // Ranged branch, the first matches: should PASS.
  O5: assert property (@(posedge clk) a |-> (##[1:2] x_at1) or (##3 y_never)) else o5++;
  // Sequence 'or' with a boolean-first branch, both fail: should FAIL once.
  O6: assert property (@(posedge clk) a |-> (x_never ##1 1'b1) or (##2 y_never)) else o6++;
  // A pass action and no else: a failure should still be reported (IEEE 16.14.1: $error).
  P1: assert property (@(posedge clk) a |-> ##1 x_never) pp++;

  initial begin
    repeat (20) @(posedge clk);
    $display("O1 ##1 or ##2, both fail        : fails=%0d (standard 1)", o1);
    $display("O2 ##1 or ##2, second matches   : fails=%0d (standard 0)", o2);
    $display("O3 ##1 or ##1, both fail        : fails=%0d (standard 1)", o3);
    $display("O4 ##[1:2] or ##3, both fail    : fails=%0d (standard 1)", o4);
    $display("O5 ##[1:2] or ##3, first matches: fails=%0d (standard 0)", o5);
    $display("O6 x ##1 1 or ##2 y, both fail  : fails=%0d (standard 1)", o6);
    $display("P1 pass action only: passes=%0d (standard 19, and one $error printed)", pp);
    $finish;
  end
endmodule
