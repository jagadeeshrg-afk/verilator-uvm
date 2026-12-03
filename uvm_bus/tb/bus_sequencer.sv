// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 5.
class bus_sequencer extends uvm_sequencer #(bus_item);
  `uvm_component_utils(bus_sequencer)

  bus_agent_cfg cfg;        // lets sequences read knobs via p_sequencer

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
endclass
