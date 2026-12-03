// DESCRIPTION: Verilator: --uvm-debug capture of factory overrides and
// conflicts, topology, sequences, arbitration, locks, configuration and
// resource databases, messages and analysis traffic
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// Test requires command line be passed uvm_pkg.sv before this filename

// verilator lint_off DECLFILENAME

module t;
  import uvm_pkg::*;
  // verilator lint_off UNUSEDSIGNAL
  // verilator lint_off WIDTHTRUNC

  class pkt extends uvm_sequence_item;
    bit [7:0] data;
    int src;
    `uvm_object_utils(pkt)
    function new(string name = "pkt");
      super.new(name);
    endfunction
    virtual function string convert2string();
      return $sformatf("src=%0d data=0x%02x", src, data);
    endfunction
  endclass

  // pkt -> big_pkt -> huge_pkt: a chain of two type overrides
  class big_pkt extends pkt;
    `uvm_object_utils(big_pkt)
    function new(string name = "big_pkt");
      super.new(name);
    endfunction
  endclass

  class huge_pkt extends big_pkt;
    `uvm_object_utils(huge_pkt)
    function new(string name = "huge_pkt");
      super.new(name);
    endfunction
  endclass

  class other_pkt extends pkt;
    `uvm_object_utils(other_pkt)
    function new(string name = "other_pkt");
      super.new(name);
    endfunction
  endclass

  class cfg_obj extends uvm_object;
    int n_items = 3;
    `uvm_object_utils(cfg_obj)
    function new(string name = "cfg_obj");
      super.new(name);
    endfunction
  endclass

  class cfg_obj2 extends cfg_obj;
    `uvm_object_utils(cfg_obj2)
    function new(string name = "cfg_obj2");
      super.new(name);
    endfunction
  endclass

  class never_made extends uvm_object;
    `uvm_object_utils(never_made)
    function new(string name = "never_made");
      super.new(name);
    endfunction
  endclass

  class pkt_seq extends uvm_sequence #(pkt);
    int src;
    `uvm_object_utils(pkt_seq)
    function new(string name = "pkt_seq");
      super.new(name);
    endfunction
    virtual task body();
      for (int i = 0; i < 3; i++) begin
        pkt p;
        p = pkt::type_id::create("p", , get_full_name());
        start_item(p);
        p.src = src;
        p.data = 8'(src * 16 + i);
        finish_item(p);
      end
    endtask
  endclass

  // Instance override targets for the sequence b
  class pkt_seq_slow extends pkt_seq;
    `uvm_object_utils(pkt_seq_slow)
    function new(string name = "pkt_seq_slow");
      super.new(name);
    endfunction
  endclass

  class pkt_seq_fast extends pkt_seq;
    `uvm_object_utils(pkt_seq_fast)
    function new(string name = "pkt_seq_fast");
      super.new(name);
    endfunction
  endclass

  class lock_seq extends uvm_sequence #(pkt);
    bit use_grab;
    `uvm_object_utils(lock_seq)
    function new(string name = "lock_seq");
      super.new(name);
    endfunction
    virtual task body();
      pkt p;
      if (use_grab) grab();
      else lock();
      repeat (2) begin
        p = pkt::type_id::create("p", , get_full_name());
        start_item(p);
        p.src = use_grab ? 9 : 8;
        p.data = 8'haa;
        finish_item(p);
      end
      if (use_grab) ungrab();
      else unlock();
    endtask
  endclass

  class top_seq extends uvm_sequence #(pkt);
    `uvm_object_utils(top_seq)
    function new(string name = "top_seq");
      super.new(name);
    endfunction
    virtual task body();
      pkt_seq a;
      pkt_seq b;
      lock_seq l;
      lock_seq g;
      a = pkt_seq::type_id::create("a", , get_full_name());
      b = pkt_seq::type_id::create("b", , get_full_name());
      l = lock_seq::type_id::create("l", , get_full_name());
      g = lock_seq::type_id::create("g", , get_full_name());
      a.src = 1;
      b.src = 2;
      g.use_grab = 1;
      fork
        a.start(m_sequencer, this, 100);
        b.start(m_sequencer, this, 200);
        begin
          #15;
          l.start(m_sequencer, this);
        end
        begin
          #35;
          g.start(m_sequencer, this);
        end
      join
    endtask
  endclass

  class drv extends uvm_driver #(pkt);
    uvm_analysis_port #(pkt) ap;
    `uvm_component_utils(drv)
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    virtual function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      ap = new("ap", this);
    endfunction
    virtual task run_phase(uvm_phase phase);
      forever begin
        seq_item_port.get_next_item(req);
        #10;
        ap.write(req);
        `uvm_info("DRV", req.convert2string(), UVM_LOW)
        seq_item_port.item_done();
      end
    endtask
  endclass

  class sb extends uvm_scoreboard;
    uvm_analysis_imp #(pkt, sb) imp;
    int count;
    `uvm_component_utils(sb)
    function new(string name, uvm_component parent);
      super.new(name, parent);
      imp = new("imp", this);
    endfunction
    function void write(pkt p);
      count++;
    endfunction
  endclass

  class agent extends uvm_agent;
    uvm_sequencer #(pkt) sqr;
    drv d;
    cfg_obj cfg;
    int knob;
    int missing;
    `uvm_component_utils(agent)
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    virtual function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      if (!uvm_config_db#(cfg_obj)::get(this, "", "cfg", cfg)) `uvm_error("CFG", "no cfg")
      if (!uvm_config_db#(int)::get(this, "", "knob", knob)) `uvm_error("CFG", "no knob")
      if (uvm_config_db#(int)::get(this, "", "missing_knob", missing)) `uvm_error("CFG", "unexpected")
      sqr = uvm_sequencer#(pkt)::type_id::create("sqr", this);
      d = drv::type_id::create("d", this);
    endfunction
    virtual function void connect_phase(uvm_phase phase);
      d.seq_item_port.connect(sqr.seq_item_export);
    endfunction
  endclass

  class env extends uvm_env;
    agent ag;
    sb s;
    `uvm_component_utils(env)
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    virtual function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      ag = agent::type_id::create("ag", this);
      s = sb::type_id::create("s", this);
    endfunction
    virtual function void connect_phase(uvm_phase phase);
      ag.d.ap.connect(s.imp);
    endfunction
  endclass

  class test extends uvm_test;
    env e;
    `uvm_component_utils(test)
    function new(string name, uvm_component parent = null);
      super.new(name, parent);
    endfunction
    virtual function void build_phase(uvm_phase phase);
      uvm_factory f;
      cfg_obj c;
      super.build_phase(phase);
      f = uvm_factory::get();
      // Type overrides: added (and chained), kept (replace=0), replaced, identical
      pkt::type_id::set_type_override(big_pkt::get_type());
      big_pkt::type_id::set_type_override(huge_pkt::get_type());
      pkt::type_id::set_type_override(other_pkt::get_type(), 0);
      never_made::type_id::set_type_override(cfg_obj::get_type());
      never_made::type_id::set_type_override(cfg_obj2::get_type());
      f.set_type_override_by_name("cfg_obj", "cfg_obj");
      // Instance overrides: used, duplicate, shadowed by the first one
      f.set_inst_override_by_type(pkt_seq::get_type(), pkt_seq_slow::get_type(), "*.top.b");
      f.set_inst_override_by_type(pkt_seq::get_type(), pkt_seq_slow::get_type(), "*.top.b");
      f.set_inst_override_by_type(pkt_seq::get_type(), pkt_seq_fast::get_type(), "*.b");
      // Configuration and resources
      c = cfg_obj::type_id::create("c", this);
      uvm_config_db#(cfg_obj)::set(this, "e.ag", "cfg", c);
      uvm_config_db#(int)::set(this, "e.*", "knob", 7);
      uvm_resource_db#(string)::set("shared", "mode", "fast", this);
      e = env::type_id::create("e", this);
    endfunction
    virtual task run_phase(uvm_phase phase);
      top_seq ts;
      string mode;
      phase.raise_objection(this, "running top_seq");
      e.ag.sqr.set_arbitration(UVM_SEQ_ARB_STRICT_FIFO);
      if (!uvm_resource_db#(string)::read_by_name("shared", "mode", mode, this))
        `uvm_error("RSRC", "no mode")
      ts = top_seq::type_id::create("top", , e.ag.sqr.get_full_name());
      ts.start(e.ag.sqr);
      // Too late: cfg_obj was created during build
      cfg_obj::type_id::set_type_override(cfg_obj2::get_type());
      phase.drop_objection(this, "running top_seq");
    endtask
    virtual function void report_phase(uvm_phase phase);
      super.report_phase(phase);
      if (e.s.count == 10) $write("*-* All Finished *-*\n");
      else $write("%%Error: scoreboard saw %0d items, expected 10\n", e.s.count);
    endfunction
  endclass

  initial begin
    // Set before run_test: the capture starts at static initialization
    uvm_config_db#(int)::set(null, "*", "early_knob", 1);
    run_test("test");
  end
endmodule
