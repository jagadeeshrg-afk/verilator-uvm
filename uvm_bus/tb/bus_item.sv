// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 3.
class bus_item extends uvm_sequence_item;
  `uvm_object_utils(bus_item)

  // Stimulus
  rand bit        write;
  rand bit [15:0] addr;
  rand bit [31:0] wdata;
  rand int unsigned delay;          // idle cycles before the request

  // Response (filled by driver/monitor)
  bit [31:0] rdata;

  constraint delay_c { soft delay inside {[0:5]}; }
  constraint addr_align_c { addr[1:0] == 2'b00; }

  function new(string name = "bus_item");
    super.new(name);
  endfunction

  virtual function void do_copy(uvm_object rhs);
    bus_item rhs_;
    if (!$cast(rhs_, rhs)) `uvm_fatal(get_type_name(), "do_copy: cast failed")
    super.do_copy(rhs);
    write = rhs_.write;
    addr  = rhs_.addr;
    wdata = rhs_.wdata;
    delay = rhs_.delay;
    rdata = rhs_.rdata;
  endfunction

  virtual function bit do_compare(uvm_object rhs, uvm_comparer comparer);
    bus_item rhs_;
    if (!$cast(rhs_, rhs)) return 0;
    // delay is stimulus timing, not part of functional equality.
    return super.do_compare(rhs, comparer) &&
           (write == rhs_.write) &&
           (addr  == rhs_.addr)  &&
           (write ? (wdata == rhs_.wdata) : (rdata == rhs_.rdata));
  endfunction

  virtual function string convert2string();
    return $sformatf("%s addr=0x%04h %s=0x%08h",
                     write ? "WR" : "RD", addr,
                     write ? "wdata" : "rdata", write ? wdata : rdata);
  endfunction
endclass
