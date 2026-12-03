// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 6.
class bus_driver extends uvm_driver #(bus_item);
  `uvm_component_utils(bus_driver)

  bus_agent_cfg  cfg;
  virtual bus_if vif;
  protected bit  m_item_in_flight;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db #(bus_agent_cfg)::get(this, "", "cfg", cfg)) begin
      `uvm_fatal(get_type_name(), "bus_agent_cfg not found")
    end
    if (cfg.vif == null) `uvm_fatal(get_type_name(), "cfg.vif is null")
    vif = cfg.vif;
  endfunction

  virtual task run_phase(uvm_phase phase);
    forever begin
      drive_idle();
      wait (vif.rst_n === 1'b1);
      // The outer fork/join isolates "disable fork" so it only kills these two threads.
      fork begin
        fork
          get_and_drive();
          @(negedge vif.rst_n);
        join_any
        disable fork;
      end join
      // Reset arrived mid-item: finish the handshake so the sequence is not left blocked.
      if (m_item_in_flight) begin
        seq_item_port.item_done();
        m_item_in_flight = 1'b0;
      end
    end
  endtask

  // Idle values are applied immediately (asynchronously) so pins are defined during reset.
  protected virtual task drive_idle();
    vif.valid <= 1'b0;
    vif.write <= 1'b0;
    vif.addr  <= '0;
    vif.wdata <= '0;
  endtask

  protected virtual task get_and_drive();
    @(vif.drv_cb);
    forever begin
      seq_item_port.get_next_item(req);
      m_item_in_flight = 1'b1;
      drive_item(req);
      m_item_in_flight = 1'b0;
      seq_item_port.item_done();
    end
  endtask

  protected virtual task drive_item(bus_item item);
    repeat (item.delay) @(vif.drv_cb);
    vif.drv_cb.valid <= 1'b1;
    vif.drv_cb.write <= item.write;
    vif.drv_cb.addr  <= item.addr;
    vif.drv_cb.wdata <= item.wdata;
    // Hold until accepted.
    do @(vif.drv_cb); while (vif.drv_cb.ready !== 1'b1);
    item.rdata = vif.drv_cb.rdata;       // response back to the sequence
    vif.drv_cb.valid <= 1'b0;
    `uvm_info(get_type_name(), $sformatf("drove %s", item.convert2string()), UVM_HIGH)
  endtask
endclass
