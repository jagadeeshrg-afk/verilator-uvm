package dut_env_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import bus_agent_pkg::*;

  `include "dut_env_cfg.sv"
  `include "dut_scoreboard.sv"
  `include "dut_cov.sv"
  `include "dut_env.sv"
  `include "dut_vseq_lib.sv"
endpackage
