// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 4.
class bus_agent_cfg extends uvm_object;
  `uvm_object_utils(bus_agent_cfg)

  virtual bus_if vif;
  uvm_active_passive_enum is_active = UVM_ACTIVE;
  bit en_cov    = 1'b1;
  bit en_checks = 1'b1;

  // Knobs
  rand int unsigned max_delay = 5;
  constraint max_delay_c { soft max_delay inside {[0:20]}; }

  function new(string name = "bus_agent_cfg");
    super.new(name);
  endfunction
endclass
