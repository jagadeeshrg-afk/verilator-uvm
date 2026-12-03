// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 15.
class dut_base_test extends uvm_test;
  `uvm_component_utils(dut_base_test)

  dut_env     m_env;
  dut_env_cfg m_cfg;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    m_cfg = dut_env_cfg::type_id::create("m_cfg");
    if (!uvm_config_db #(virtual bus_if)::get(this, "", "bus_vif", m_cfg.m_bus_cfg.vif)) begin
      `uvm_fatal(get_type_name(), "bus_vif not found in config_db")
    end
    configure(m_cfg);
    uvm_config_db #(dut_env_cfg)::set(this, "m_env", "cfg", m_cfg);
    m_env = dut_env::type_id::create("m_env", this);
  endfunction

  // Derived tests override this to change configuration.
  virtual function void configure(dut_env_cfg cfg);
  endfunction

  virtual function void end_of_elaboration_phase(uvm_phase phase);
    super.end_of_elaboration_phase(phase);
    if (get_report_verbosity_level() >= UVM_HIGH) uvm_top.print_topology();
    uvm_top.set_timeout(10ms, 0);        // watchdog; overridable with +UVM_TIMEOUT (V33)
  endfunction

  // Derived tests override this to choose the top-level sequence.
  virtual task run_vseq();
    dut_smoke_vseq vseq = dut_smoke_vseq::type_id::create("vseq");
    vseq.start(m_env.m_vsqr);
  endtask

  virtual task run_phase(uvm_phase phase);
    phase.raise_objection(this, "test body");
    run_vseq();
    phase.get_objection().set_drain_time(this, 100ns);   // UVM 1.1d: phase.phase_done
    phase.drop_objection(this, "test body");
  endtask

  virtual function void report_phase(uvm_phase phase);
    uvm_report_server svr = uvm_report_server::get_server();
    super.report_phase(phase);
    if (svr.get_severity_count(UVM_FATAL) + svr.get_severity_count(UVM_ERROR) == 0) begin
      `uvm_info(get_type_name(), "TEST PASSED", UVM_NONE)
    end else begin
      `uvm_info(get_type_name(), "TEST FAILED", UVM_NONE)
    end
  endfunction
endclass

class dut_rand_test extends dut_base_test;
  `uvm_component_utils(dut_rand_test)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void configure(dut_env_cfg cfg);
    cfg.m_bus_cfg.max_delay = 10;
  endfunction

  virtual task run_vseq();
    dut_rand_vseq vseq = dut_rand_vseq::type_id::create("vseq");
    vseq.start(m_env.m_vsqr);
  endtask
endclass
