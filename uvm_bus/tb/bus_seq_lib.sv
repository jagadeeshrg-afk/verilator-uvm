// Extracted verbatim from the uvm-verification-guidelines skill, testbench-templates.md section 9.
// Base: common knobs and helper tasks.
class bus_base_seq extends uvm_sequence #(bus_item);
  `uvm_object_utils(bus_base_seq)
  `uvm_declare_p_sequencer(bus_sequencer)

  function new(string name = "bus_base_seq");
    super.new(name);
  endfunction

  // One write. local:: selects this task's arguments rather than the item's fields.
  virtual task bus_write(input bit [15:0] addr, input bit [31:0] data);
    req = bus_item::type_id::create("req");
    start_item(req);
    if (!req.randomize() with { write == 1'b1; addr == local::addr; wdata == local::data; }) begin
      `uvm_fatal(get_type_name(), "randomize failed")
    end
    finish_item(req);
  endtask

  // One read; returns data captured by the driver.
  virtual task bus_read(input bit [15:0] addr, output bit [31:0] data);
    req = bus_item::type_id::create("req");
    start_item(req);
    if (!req.randomize() with { write == 1'b0; addr == local::addr; }) begin
      `uvm_fatal(get_type_name(), "randomize failed")
    end
    finish_item(req);
    data = req.rdata;
  endtask
endclass

// Directed write followed by read of the same address. Checking is done by the scoreboard;
// rdata is exposed only for logging.
class bus_wr_rd_seq extends bus_base_seq;
  `uvm_object_utils(bus_wr_rd_seq)

  rand bit [15:0] addr;
  rand bit [31:0] data;
  bit [31:0]      rdata;

  constraint addr_align_c { addr[1:0] == 2'b00; }

  function new(string name = "bus_wr_rd_seq");
    super.new(name);
  endfunction

  virtual task body();
    bus_write(addr, data);
    bus_read(addr, rdata);
  endtask
endclass

// Constrained-random traffic.
class bus_rand_seq extends bus_base_seq;
  `uvm_object_utils(bus_rand_seq)

  rand int unsigned num_items;
  constraint num_items_c { soft num_items inside {[10:50]}; }

  function new(string name = "bus_rand_seq");
    super.new(name);
  endfunction

  virtual task body();
    repeat (num_items) begin
      req = bus_item::type_id::create("req");       // new object each iteration
      start_item(req);
      if (!req.randomize() with { delay <= local::p_sequencer.cfg.max_delay; }) begin
        `uvm_fatal(get_type_name(), "randomize failed")
      end
      finish_item(req);
    end
  endtask
endclass
