// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 8.
class bus_agent extends uvm_agent;
  `uvm_component_utils(bus_agent)

  bus_agent_cfg cfg;
  bus_sequencer m_sequencer;
  bus_driver    m_driver;
  bus_monitor   m_monitor;
  uvm_analysis_port #(bus_item) ap;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db #(bus_agent_cfg)::get(this, "", "cfg", cfg)) begin
      `uvm_fatal(get_type_name(), "bus_agent_cfg not found")
    end
    // Make the same cfg visible to this agent's children.
    uvm_config_db #(bus_agent_cfg)::set(this, "*", "cfg", cfg);

    m_monitor = bus_monitor::type_id::create("m_monitor", this);
    if (cfg.is_active == UVM_ACTIVE) begin
      m_sequencer = bus_sequencer::type_id::create("m_sequencer", this);
      m_driver    = bus_driver::type_id::create("m_driver", this);
    end
  endfunction

  virtual function void connect_phase(uvm_phase phase);
    super.connect_phase(phase);
    ap = m_monitor.ap;                   // expose the monitor's port at agent level
    if (cfg.is_active == UVM_ACTIVE) begin
      m_driver.seq_item_port.connect(m_sequencer.seq_item_export);
      m_sequencer.cfg = cfg;
    end
  endfunction
endclass
