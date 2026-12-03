// DESCRIPTION: Verilator: OVS UVM debug hooks (base class)
//
// Included by an instrumented uvm_pkg when OVS_UVM_DEBUG is defined
// (verilator --uvm-debug).  The hook calls that nodist/ovs_uvm_instrument
// places in the UVM library go through uvm_ovs_hooks::m_inst; the class
// ovs_uvm_debug (ovs_uvm_debug.svh, included at the end of uvm_pkg)
// implements them and writes the captured data.  With no instance
// registered every hook is a null check.
//
// This program is free software; you can redistribute it and/or modify it
// under the terms of either the GNU Lesser General Public License Version 3
// or the Perl Artistic License Version 2.0.
// SPDX-FileCopyrightText: 2026-2026 Wilson Snyder
// SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

typedef class uvm_object;
typedef class uvm_object_wrapper;
typedef class uvm_factory_override;
typedef class uvm_sequencer_base;
typedef class uvm_sequence_base;
typedef class uvm_sequence_item;
typedef class uvm_sequence_request;
typedef class uvm_resource_base;
typedef class uvm_report_message;

// The default hooks ignore their arguments
// verilator lint_save
// verilator lint_off UNUSEDSIGNAL
virtual class uvm_ovs_hooks;
  static uvm_ovs_hooks m_inst;
  // The overrides the factory's lookup selected, one per step of the chain
  // (filled by the lookup functions, cleared and read by the create functions)
  uvm_factory_override m_trail[$];

  // Factory: one call per create_*_by_type / create_*_by_name.  chain holds the
  // overrides that matched, in the order the factory applied them.
  virtual function void factory_create(string what, string how, string requested, string path,
                                       uvm_object_wrapper result, uvm_object obj,
                                       uvm_factory_override chain[$]);
  endfunction
  // Factory: set_*_override_by_*.  outcome is added, replaced, kept (an existing
  // override won because replace=0), duplicate or identical (ignored).
  virtual function void factory_override(string kind, string how, string orig, string ovrd,
                                         string path, bit replace, string outcome,
                                         string previous);
  endfunction

  // Sequences and their items
  virtual function void seq_start(uvm_sequence_base seq, uvm_sequencer_base sqr,
                                  uvm_sequence_base parent, int prio);
  endfunction
  virtual function void seq_end(uvm_sequence_base seq);
  endfunction
  // what: request (start_item), grant, send (finish_item), done (item_done seen)
  virtual function void item_event(string what, uvm_sequence_base seq, uvm_sequence_item item,
                                   uvm_sequencer_base sqr);
  endfunction

  // Sequencer arbitration and locks
  virtual function void arb_request(uvm_sequencer_base sqr, uvm_sequence_base seq, int request_id,
                                    int item_priority, bit lock_request);
  endfunction
  virtual function void arb_grant(uvm_sequencer_base sqr, uvm_sequence_base seq, int request_id);
  endfunction
  virtual function void arb_select(uvm_sequencer_base sqr, uvm_sequence_request selected,
                                   uvm_sequence_request waiting[$]);
  endfunction
  // what: lock_request, lock_granted, grab_request, grab_granted, release
  virtual function void lock_event(string what, uvm_sequencer_base sqr, uvm_sequence_base seq);
  endfunction

  // Configuration database set/get (rsrc is null for a failed get)
  virtual function void config_db_access(string op, string cntxt, string scope, string field,
                                         uvm_resource_base rsrc, int candidates);
  endfunction

  // Every report message the report server executes
  virtual function void report_event(uvm_report_message msg);
  endfunction

  // uvm_analysis_port::write
  virtual function void analysis_write(string port, string type_name, string value);
  endfunction
endclass
// verilator lint_restore
