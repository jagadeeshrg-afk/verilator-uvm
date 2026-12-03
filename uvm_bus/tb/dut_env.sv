// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 13.
class dut_env extends uvm_env;
  `uvm_component_utils(dut_env)

  dut_env_cfg    cfg;
  bus_agent      m_bus_agent;
  dut_scoreboard m_scoreboard;
  dut_cov        m_cov;
  dut_vsqr       m_vsqr;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db #(dut_env_cfg)::get(this, "", "cfg", cfg)) begin
      `uvm_fatal(get_type_name(), "dut_env_cfg not found")
    end

    uvm_config_db #(bus_agent_cfg)::set(this, "m_bus_agent", "cfg", cfg.m_bus_cfg);
    m_bus_agent = bus_agent::type_id::create("m_bus_agent", this);

    if (cfg.en_scoreboard) m_scoreboard = dut_scoreboard::type_id::create("m_scoreboard", this);
    if (cfg.en_cov)        m_cov        = dut_cov::type_id::create("m_cov", this);
    m_vsqr = dut_vsqr::type_id::create("m_vsqr", this);
  endfunction

  virtual function void connect_phase(uvm_phase phase);
    super.connect_phase(phase);
    if (cfg.en_scoreboard) m_bus_agent.ap.connect(m_scoreboard.bus_export);
    if (cfg.en_cov)        m_bus_agent.ap.connect(m_cov.analysis_export);
    m_vsqr.cfg = cfg;
    if (cfg.m_bus_cfg.is_active == UVM_ACTIVE) m_vsqr.m_bus_sqr = m_bus_agent.m_sequencer;
  endfunction
endclass
