// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 7.
class bus_monitor extends uvm_monitor;
  `uvm_component_utils(bus_monitor)

  bus_agent_cfg  cfg;
  virtual bus_if vif;
  uvm_analysis_port #(bus_item) ap;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    ap = new("ap", this);                // ports are constructed with new(), not the factory
    if (!uvm_config_db #(bus_agent_cfg)::get(this, "", "cfg", cfg)) begin
      `uvm_fatal(get_type_name(), "bus_agent_cfg not found")
    end
    if (cfg.vif == null) `uvm_fatal(get_type_name(), "cfg.vif is null")
    vif = cfg.vif;
  endfunction

  virtual task run_phase(uvm_phase phase);
    forever begin
      wait (vif.rst_n === 1'b1);
      fork begin
        fork
          collect();
          @(negedge vif.rst_n);          // drop any partial transaction on reset
        join_any
        disable fork;
      end join
    end
  endtask

  protected virtual task collect();
    forever begin
      @(vif.mon_cb);
      if (vif.mon_cb.valid === 1'b1 && vif.mon_cb.ready === 1'b1) begin
        bus_item tr = bus_item::type_id::create("tr");   // new object per transfer (V19)
        tr.write = vif.mon_cb.write;
        tr.addr  = vif.mon_cb.addr;
        tr.wdata = vif.mon_cb.wdata;
        tr.rdata = vif.mon_cb.rdata;
        `uvm_info(get_type_name(), $sformatf("observed %s", tr.convert2string()), UVM_HIGH)
        ap.write(tr);
      end
    end
  endtask
endclass
