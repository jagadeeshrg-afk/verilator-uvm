// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 14.
class dut_base_vseq extends uvm_sequence;
  `uvm_object_utils(dut_base_vseq)
  `uvm_declare_p_sequencer(dut_vsqr)

  function new(string name = "dut_base_vseq");
    super.new(name);
  endfunction

  // Common helper: wait for reset to be released, via the agent cfg's interface handle.
  virtual task wait_for_reset_done();
    virtual bus_if vif = p_sequencer.cfg.m_bus_cfg.vif;
    wait (vif.rst_n === 1'b1);
    repeat (2) @(posedge vif.clk);
  endtask
endclass

class dut_smoke_vseq extends dut_base_vseq;
  `uvm_object_utils(dut_smoke_vseq)

  function new(string name = "dut_smoke_vseq");
    super.new(name);
  endfunction

  virtual task body();
    bus_wr_rd_seq seq = bus_wr_rd_seq::type_id::create("seq");
    wait_for_reset_done();
    if (!seq.randomize()) `uvm_fatal(get_type_name(), "randomize failed")
    seq.start(p_sequencer.m_bus_sqr, this);
    `uvm_info(get_type_name(),
              $sformatf("smoke: wrote 0x%08h read 0x%08h at 0x%04h",
                        seq.data, seq.rdata, seq.addr), UVM_LOW)
  endtask
endclass

class dut_rand_vseq extends dut_base_vseq;
  `uvm_object_utils(dut_rand_vseq)

  function new(string name = "dut_rand_vseq");
    super.new(name);
  endfunction

  virtual task body();
    bus_rand_seq seq = bus_rand_seq::type_id::create("seq");
    wait_for_reset_done();
    if (!seq.randomize() with { num_items inside {[100:200]}; }) begin
      `uvm_fatal(get_type_name(), "randomize failed")
    end
    seq.start(p_sequencer.m_bus_sqr, this);
  endtask
endclass
