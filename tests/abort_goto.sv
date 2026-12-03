// Experiment: sync_reject_on around a goto repetition. b is sampled true at posedges
// 4,5, 8,9, 12,13, ... Each abort fires at one posedge; every attempt started at or
// before that posedge is still in progress there (b[->5] needs five occurrences), so the
// IEEE-correct failure count equals the abort's posedge number.
module t;
  bit clk = 0;
  int cyc = 0;
  int edge_n = 0;
  bit b = 0, abrt7 = 0, abrt8 = 0, abrt9 = 0;
  int f7 = 0, f8 = 0, f9 = 0;
  always @(posedge clk) begin
    cyc <= cyc + 1;
    b <= cyc[1];
    abrt7 <= (cyc == 5);
    abrt8 <= (cyc == 6);
    abrt9 <= (cyc == 7);
  end
  always @(posedge clk) edge_n++;

  A7: assert property (@(posedge clk) sync_reject_on (abrt7) (b [-> 5]))
  else begin
    f7++;
    $display("A7 fail at posedge %0d", edge_n);
  end
  A8: assert property (@(posedge clk) sync_reject_on (abrt8) (b [-> 5]))
  else begin
    f8++;
    $display("A8 fail at posedge %0d", edge_n);
  end
  A9: assert property (@(posedge clk) sync_reject_on (abrt9) (b [-> 5]))
  else begin
    f9++;
    $display("A9 fail at posedge %0d", edge_n);
  end

  initial begin
    repeat (40) #5 clk = ~clk;
    $display("TOTAL A7=%0d (exp 7, b false at its abort edge)  A8=%0d (exp 8, b true)  A9=%0d (exp 9, b true)",
             f7, f8, f9);
    $finish;
  end
endmodule
