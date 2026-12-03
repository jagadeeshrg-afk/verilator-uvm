// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 11.
class dut_scoreboard extends uvm_scoreboard;
  `uvm_component_utils(dut_scoreboard)

  uvm_analysis_imp #(bus_item, dut_scoreboard) bus_export;

  protected bit [31:0] m_mem [bit [15:0]];   // reference model state
  protected int unsigned m_num_checked;
  protected int unsigned m_num_mismatch;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    bus_export = new("bus_export", this);
  endfunction

  // Called by the monitor's analysis port. Must not block or modify tr (V39).
  virtual function void write(bus_item tr);
    if (tr.write) begin
      m_mem[tr.addr] = tr.wdata;
    end else begin
      bit [31:0] exp = m_mem.exists(tr.addr) ? m_mem[tr.addr] : '0;
      m_num_checked++;
      if (tr.rdata !== exp) begin
        m_num_mismatch++;
        `uvm_error(get_type_name(),
                   $sformatf("read mismatch addr=0x%04h exp=0x%08h act=0x%08h",
                             tr.addr, exp, tr.rdata))
      end else begin
        `uvm_info(get_type_name(), $sformatf("read ok %s", tr.convert2string()), UVM_HIGH)
      end
    end
  endfunction

  // Call from the env/test when reset is observed.
  virtual function void reset();
    m_mem.delete();
  endfunction

  virtual function void check_phase(uvm_phase phase);
    super.check_phase(phase);
    if (m_num_checked == 0) begin
      `uvm_error(get_type_name(), "scoreboard performed no checks")
    end
  endfunction

  virtual function void report_phase(uvm_phase phase);
    super.report_phase(phase);
    `uvm_info(get_type_name(),
              $sformatf("checked=%0d mismatches=%0d", m_num_checked, m_num_mismatch), UVM_LOW)
  endfunction
endclass
