// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 16.
module tb_top;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import dut_test_pkg::*;

  logic clk;
  logic rst_n;

  // Clock
  initial begin
    clk = 1'b0;
    forever #5ns clk = ~clk;
  end

  // Reset: asserted from time 0, released synchronously after a few cycles.
  initial begin
    rst_n = 1'b0;
    repeat (5) @(posedge clk);
    rst_n <= 1'b1;
  end

  bus_if bus_vif (.clk(clk), .rst_n(rst_n));

  dut u_dut (
    .clk_i   (clk),
    .rst_ni  (rst_n),
    .valid_i (bus_vif.valid),
    .ready_o (bus_vif.ready),
    .write_i (bus_vif.write),
    .addr_i  (bus_vif.addr),
    .wdata_i (bus_vif.wdata),
    .rdata_o (bus_vif.rdata)
  );

  initial begin
    // set before run_test() so every component's build_phase can see it (V36)
    uvm_config_db #(virtual bus_if)::set(null, "uvm_test_top", "bus_vif", bus_vif);
    run_test();                          // test chosen with +UVM_TESTNAME=<test>
  end
endmodule
