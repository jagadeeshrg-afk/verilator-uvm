// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 12.
class dut_cov extends uvm_subscriber #(bus_item);
  `uvm_component_utils(dut_cov)

  protected bus_item m_tr;
  protected bit      m_prev_write;
  protected bit      m_prev_valid;

  covergroup bus_cg;
    option.per_instance = 1;
    // Testplan: BUS.01 both access types exercised
    cp_write: coverpoint m_tr.write { bins rd = {0}; bins wr = {1}; }
    // Testplan: BUS.02 address range including boundaries
    cp_addr: coverpoint m_tr.addr {
      bins first      = {16'h0000};
      bins last       = {16'hFFFC};
      bins low[4]     = {[16'h0004:16'h7FFC]};
      bins high[4]    = {[16'h8000:16'hFFF8]};
    }
    // Testplan: BUS.03 data corner values on writes
    cp_wdata: coverpoint m_tr.wdata iff (m_tr.write) {
      bins zeros = {32'h0000_0000};
      bins ones  = {32'hFFFF_FFFF};
      bins other = default;
    }
    // Testplan: BUS.04 access-type sequences
    cp_seq: coverpoint {m_prev_write, m_tr.write} iff (m_prev_valid) {
      bins rd_rd = {2'b00};
      bins rd_wr = {2'b01};
      bins wr_rd = {2'b10};
      bins wr_wr = {2'b11};
    }
    // Testplan: BUS.05 both access types at the address boundaries
    x_write_addr: cross cp_write, cp_addr;
  endgroup

  function new(string name, uvm_component parent);
    super.new(name, parent);
    bus_cg = new();                      // embedded covergroups are constructed in new()
  endfunction

  virtual function void write(bus_item t);
    m_tr = t;
    bus_cg.sample();
    m_prev_write = t.write;
    m_prev_valid = 1'b1;
  endfunction
endclass
