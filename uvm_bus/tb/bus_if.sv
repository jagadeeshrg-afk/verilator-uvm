// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 2.
interface bus_if #(
  parameter int unsigned AddrW = 16,
  parameter int unsigned DataW = 32
) (
  input logic clk,
  input logic rst_n
);
  logic             valid;
  logic             ready;
  logic             write;
  logic [AddrW-1:0] addr;
  logic [DataW-1:0] wdata;
  logic [DataW-1:0] rdata;

  // Driver view: outputs driven after the clock edge, inputs sampled just before it.
  clocking drv_cb @(posedge clk);
    default input #1step output #1;
    output valid, write, addr, wdata;
    input  ready, rdata;
  endclocking

  // Monitor view: everything sampled.
  clocking mon_cb @(posedge clk);
    default input #1step;
    input valid, ready, write, addr, wdata, rdata;
  endclocking

  modport drv (clocking drv_cb, input clk, rst_n);
  modport mon (clocking mon_cb, input clk, rst_n);

  // Protocol assertions (V21, V37). Active in simulation and usable in formal.
  ValidKnown_A: assert property (@(posedge clk) disable iff (!rst_n) !$isunknown(valid));
  ReqKnown_A:   assert property (@(posedge clk) disable iff (!rst_n)
      valid |-> !$isunknown({write, addr}));
  ReqStable_A:  assert property (@(posedge clk) disable iff (!rst_n)
      valid && !ready |=> valid && $stable({write, addr, wdata}));

  // Covers proving the assertions are not vacuous and back-pressure occurred.
  Stall_C:      cover property (@(posedge clk) disable iff (!rst_n) valid && !ready);
  BackToBack_C: cover property (@(posedge clk) disable iff (!rst_n)
      valid && ready ##1 valid && ready);
endinterface
