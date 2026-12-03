// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 10.
class dut_env_cfg extends uvm_object;
  `uvm_object_utils(dut_env_cfg)

  rand bus_agent_cfg m_bus_cfg;
  bit en_scoreboard = 1'b1;
  bit en_cov        = 1'b1;

  function new(string name = "dut_env_cfg");
    super.new(name);
    m_bus_cfg = bus_agent_cfg::type_id::create("m_bus_cfg");
  endfunction
endclass

class dut_vsqr extends uvm_sequencer;
  `uvm_component_utils(dut_vsqr)

  dut_env_cfg   cfg;
  bus_sequencer m_bus_sqr;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
endclass
