// Experiment: when one attempt fails and another passes on the same clock edge, are both
// action blocks run? Only the attempt at cyc == 5 is non-vacuous and it fails at cyc == 6,
// the same edge on which the vacuous attempt started at cyc == 6 passes.
module t;
  logic clk = 0;
  always #5 clk = ~clk;
  int cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;
  wire a = (cyc == 5);
  int ref_n = 0, p = 0, f = 0;
  R: assert property (@(posedge clk) a |-> 1'b1) ref_n++;
  S: assert property (@(posedge clk) a |-> ##1 (cyc == 99)) p++; else f++;
  initial begin
    repeat (20) @(posedge clk);
    $display("attempts=%0d passes=%0d fails=%0d (per IEEE: passes = attempts-1, fails = 1)", ref_n, p, f);
    $finish;
  end
endmodule
