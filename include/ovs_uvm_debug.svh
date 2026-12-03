// DESCRIPTION: Verilator: OVS UVM debug capture
//
// Included at the end of an instrumented uvm_pkg when OVS_UVM_DEBUG is
// defined (verilator --uvm-debug).  Implements the hooks declared in
// ovs_uvm_hooks.svh and writes one JSON object per line.
//
// Run-time arguments:
//   +OVS_UVM_DEBUG_FILE=<path>   output file (default ovs_uvm_debug.jsonl)
//   +OVS_UVM_DEBUG=0             do not capture
//
// Record kinds ("k"), each with "t", the simulation time in ns:
//   header     tool, format, UVM version, units_per_ns
//   fovr       a set_*_override_by_* call and its outcome (added, replaced,
//              kept, duplicate, identical), with "late" when the original
//              type had already been created where the override applies
//   fcreate    a factory creation: requested type, path, resulting type and
//              the chain of overrides that produced it
//   fstate     the final override tables with their use counts
//   ftypes     every type registered with the factory
//   fconflict  replaced, kept, duplicate, identical, late, shadowed, unused,
//              chain and loop findings, also printed at the end of the run
//   comp       the component topology at end_of_elaboration, with ports and
//              their connections
//   phase      phase state changes; obj  objection raise/drop per component
//   seq        sequence start/end with parent (the sequence tree)
//   item       sequence item request/grant/send/done
//   arb        arbitration requests, grants and decisions (with the queue)
//   lock       lock/grab requests, grants and releases
//   cfg        configuration database set/get; lookup  every resource lookup
//   rsrc       the resource pool contents with their accessors
//   msg        report messages; write  analysis port writes
//   cstate     per-component runtime counters; end  summary
//
// nodist/ods reads the file into the unified verification database.
//
// This program is free software; you can redistribute it and/or modify it
// under the terms of either the GNU Lesser General Public License Version 3
// or the Perl Artistic License Version 2.0.
// SPDX-FileCopyrightText: 2026-2026 Wilson Snyder
// SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

typedef class ovs_uvm_debug;

class ovs_uvm_debug_run_cb extends uvm_run_test_callback;
  ovs_uvm_debug m_dbg;
  function new(string name = "ovs_uvm_debug_run_cb");
    super.new(name);
  endfunction
  virtual function void pre_run_test();
    m_dbg.m_start();
  endfunction
  virtual function void post_run_test();
    m_dbg.m_finish("post_run_test");
  endfunction
  virtual function void pre_abort();
    m_dbg.m_finish("pre_abort");
  endfunction
endclass

class ovs_uvm_debug_phase_cb extends uvm_phase_cb;
  ovs_uvm_debug m_dbg;
  function new(string name = "ovs_uvm_debug_phase_cb");
    super.new(name);
  endfunction
  virtual function void phase_state_change(uvm_phase phase, uvm_phase_state_change change);
    m_dbg.m_phase_change(phase, change);
  endfunction
endclass

class ovs_uvm_debug_objection_cb extends uvm_objection_callback;
  ovs_uvm_debug m_dbg;
  function new(string name = "ovs_uvm_debug_objection_cb");
    super.new(name);
  endfunction
  // An objection is reported once per hierarchy level; keep the level it came from
  virtual function void raised(uvm_objection objection, uvm_object obj, uvm_object source_obj,
                               string description, int count);
    if (obj == source_obj) m_dbg.m_objection("raise", objection, obj, description, count);
  endfunction
  virtual function void dropped(uvm_objection objection, uvm_object obj, uvm_object source_obj,
                                string description, int count);
    if (obj == source_obj) m_dbg.m_objection("drop", objection, obj, description, count);
  endfunction
endclass

class ovs_uvm_debug extends uvm_ovs_hooks;
  int m_fd;
  string m_fname;
  real m_units_per_ns;
  int unsigned m_nrec;
  int unsigned m_kind_count[string];
  bit m_started;
  bit m_finished;
  bit m_topology_done;
  // Factory: first creation time and the paths created, per requested type name
  real m_first_create[string];
  string m_create_paths[string][$];
  bit m_late[string];  // "<kind>|<orig>|<ovrd>|<path>" already reported as late
  string m_conflicts[$];  // record bodies
  string m_conflict_lines[$];  // the same findings as text
  // Locks held, "<sequence id>@<sequencer>"
  bit m_locks[string];
  // Per-component runtime counters
  int unsigned m_ccount[string][string];

  function new();
    m_fname = "ovs_uvm_debug.jsonl";
  endfunction

  //--------------------------------------------------------------------
  // Registration: runs during static initialization, before any initial
  // block can call run_test(), so that configuration set before the test
  // starts is captured too.
  static function bit m_register();
    string v;
    ovs_uvm_debug d;
    ovs_uvm_debug_run_cb cb;
    if ($value$plusargs("OVS_UVM_DEBUG=%s", v) && (v == "0" || v == "off" || v == "no")) return 0;
    d = new();
    if (!d.m_open()) return 0;
    uvm_ovs_hooks::m_inst = d;
    cb = new();
    cb.m_dbg = d;
    void'(uvm_run_test_callback::add(cb));
    return 1;
  endfunction

  function bit m_open();
    void'($value$plusargs("OVS_UVM_DEBUG_FILE=%s", m_fname));
    m_fd = $fopen(m_fname, "w");
    if (m_fd == 0) begin
      $display("[OVS] UVM debug: cannot write %s; capture is off", m_fname);
      return 0;
    end
    m_units_per_ns = 1ns;
    emit("header", {",\"tool\":\"ovs_uvm_debug\",\"format\":1,\"uvm\":", js(uvm_revision_string()),
                    ",\"units_per_ns\":", $sformatf("%0g", m_units_per_ns), ",\"file\":", js(m_fname)},
         0.0);
    return 1;
  endfunction

  // pre_run_test: phase and objection callbacks need the UVM statics, so add them here
  function void m_start();
    ovs_uvm_debug_phase_cb pcb;
    ovs_uvm_debug_objection_cb ocb;
    if (m_started) return;
    m_started = 1;
    pcb = new();
    pcb.m_dbg = this;
    uvm_phase_cb_pool::add(null, pcb);
    ocb = new();
    ocb.m_dbg = this;
    uvm_objection_cbs_t::add(null, ocb);
    emit("run", ",\"op\":\"pre_run_test\"");
  endfunction

  // post_run_test or pre_abort
  function void m_finish(string why);
    if (m_finished || m_fd == 0) return;
    m_finished = 1;
    if (!m_topology_done) m_dump_topology();
    m_dump_factory();
    m_dump_resources();
    m_dump_component_state();
    emit("end", {",\"why\":", js(why), ",\"records\":", jn(m_nrec + 1)});
    $fclose(m_fd);
    m_fd = 0;
    $display("[OVS] UVM debug: %0d records in %s (%s)", m_nrec, m_fname, m_summary());
    foreach (m_conflict_lines[i]) $display("[OVS] factory %s", m_conflict_lines[i]);
  endfunction

  //--------------------------------------------------------------------
  // Output helpers
  static function string js(string s, int maxlen = 4000);
    string r;
    int start;
    if (s.len() > maxlen) s = {s.substr(0, maxlen - 1), "..."};
    r = "\"";
    start = 0;
    for (int i = 0; i < s.len(); i++) begin
      bit [7:0] c;
      string esc;
      c = s[i];
      if (c == 8'h22) esc = "\\\"";
      else if (c == 8'h5c) esc = "\\\\";
      else if (c == 8'h0a) esc = "\\n";
      else if (c == 8'h0d) esc = "\\r";
      else if (c == 8'h09) esc = "\\t";
      else if (c < 8'h20 || c == 8'h7f) esc = $sformatf("\\u%04x", c);
      else continue;
      if (i > start) r = {r, s.substr(start, i - 1)};
      r = {r, esc};
      start = i + 1;
    end
    if (start < s.len()) r = {r, s.substr(start, s.len() - 1)};
    return {r, "\""};
  endfunction

  static function string jn(int v);
    return $sformatf("%0d", v);
  endfunction

  static function string jb(bit b);
    return b ? "1" : "0";
  endfunction

  static function string tf(real t);
    return $sformatf("%0.3f", t);
  endfunction

  static function int m_id(uvm_object o);
    return (o == null) ? -1 : o.get_inst_id();
  endfunction

  static function string m_sqr_name(uvm_sequencer_base sqr);
    return (sqr == null) ? "" : sqr.get_full_name();
  endfunction

  static function int m_prio(uvm_sequence_base seq, int item_priority);
    if (item_priority != -1 || seq == null) return item_priority;
    return seq.get_priority();
  endfunction

  function real m_now();
    return $realtime / m_units_per_ns;
  endfunction

  function void emit(string kind, string body, real t = -1.0);
    if (m_fd == 0) return;
    if (t < 0.0) t = m_now();
    $fdisplay(m_fd, "{\"k\":\"%s\",\"t\":%s%s}", kind, tf(t), body);
    m_nrec++;
    m_kind_count[kind] += 1;
  endfunction

  function void m_count(string path, string what);
    if (path == "") path = "<top>";
    m_ccount[path][what] += 1;
  endfunction

  function void m_max(string path, string what, int unsigned v);
    if (path == "") path = "<top>";
    if (!m_ccount[path].exists(what) || m_ccount[path][what] < v) m_ccount[path][what] = v;
  endfunction

  function string m_summary();
    string s;
    s = "";
    foreach (m_kind_count[k]) begin
      if (k == "header" || k == "end" || k == "run") continue;
      s = {s, (s == "") ? "" : ", ", $sformatf("%0d %s", m_kind_count[k], k)};
    end
    return s;
  endfunction

  //--------------------------------------------------------------------
  // Factory
  static function string m_chain(uvm_factory_override chain[$]);
    string s;
    s = "[";
    foreach (chain[i]) begin
      if (i != 0) s = {s, ","};
      s = {s, "{\"kind\":", js((chain[i].full_inst_path == "") ? "type" : "inst"),
           ",\"orig\":", js(chain[i].orig.m_type_name), ",\"ovrd\":", js(chain[i].ovrd.m_type_name),
           ",\"path\":", js(chain[i].full_inst_path), "}"};
    end
    return {s, "]"};
  endfunction

  virtual function void factory_create(string what, string how, string requested, string path,
                                       uvm_object_wrapper result, uvm_object obj,
                                       uvm_factory_override chain[$]);
    string res;
    res = (result == null) ? "" : result.get_type_name();
    if (!m_first_create.exists(requested)) m_first_create[requested] = m_now();
    if (m_create_paths[requested].size() < 256) m_create_paths[requested].push_back(path);
    emit("fcreate", {",\"what\":", js(what), ",\"by\":", js(how), ",\"req\":", js(requested),
                     ",\"path\":", js(path), ",\"res\":", js(res), ",\"id\":", jn(m_id(obj)),
                     ",\"chain\":", m_chain(chain)});
  endfunction

  function void m_conflict(string what, string kind, string orig, string ovrd, string path,
                           string prev, string text);
    m_conflicts.push_back({",\"what\":", js(what), ",\"kind\":", js(kind), ",\"orig\":", js(orig),
                           ",\"ovrd\":", js(ovrd), ",\"path\":", js(path), ",\"prev\":", js(prev),
                           ",\"detail\":", js(text)});
    m_conflict_lines.push_back({what, ": ", text});
  endfunction

  virtual function void factory_override(string kind, string how, string orig, string ovrd,
                                         string path, bit replace, string outcome,
                                         string previous);
    string late;
    string what;
    late = "";
    what = (kind == "type") ? {"type override '", orig, "' -> '", ovrd, "'"}
                            : {"instance override '", orig, "' -> '", ovrd, "' at '", path, "'"};
    // Set after the original type was already created where it applies
    if ((outcome == "added" || outcome == "replaced") && m_first_create.exists(orig)) begin
      string paths[$];
      string hit;
      hit = "";
      paths = m_create_paths[orig];
      foreach (paths[i]) begin
        if (hit == "" && (kind == "type" || uvm_is_match(path, paths[i]))) hit = paths[i];
      end
      if (hit != "") begin
        late = {",\"late\":{\"first\":", tf(m_first_create[orig]), ",\"path\":", js(hit), "}"};
        m_late[{kind, "|", orig, "|", ovrd, "|", path}] = 1;
        m_conflict("late", kind, orig, ovrd, path, "",
                   {what, " set at ", tf(m_now()), " ns, after '", orig, "' was created at ", hit,
                    ", which did not get it"});
      end
    end
    if (outcome == "replaced")
      m_conflict(outcome, kind, orig, ovrd, path, previous,
                 {what, " replaced the earlier override to '", previous, "'"});
    else if (outcome == "kept")
      m_conflict(outcome, kind, orig, ovrd, path, previous,
                 {what, " ignored: '", orig, "' already produces '", previous, "' and replace=0"});
    else if (outcome == "duplicate")
      m_conflict(outcome, kind, orig, ovrd, path, previous, {what, " set more than once"});
    else if (outcome == "identical")
      m_conflict(outcome, kind, orig, ovrd, path, previous,
                 {what, " ignored: a type cannot override itself"});
    emit("fovr", {",\"kind\":", js(kind), ",\"by\":", js(how), ",\"orig\":", js(orig),
                  ",\"ovrd\":", js(ovrd), ",\"path\":", js(path), ",\"replace\":", jb(replace),
                  ",\"outcome\":", js(outcome), ",\"prev\":", js(previous), late});
  endfunction

  function void m_dump_override(string kind, uvm_factory_override o);
    emit("fstate", {",\"kind\":", js(kind), ",\"orig\":", js(o.orig.m_type_name),
                    ",\"ovrd\":", js(o.ovrd.m_type_name), ",\"path\":", js(o.full_inst_path),
                    ",\"replace\":", jb(o.replace), ",\"used\":", jn(o.used)});
    if (o.used == 0 && !m_late.exists({kind, "|", o.orig.m_type_name, "|", o.ovrd.m_type_name, "|",
                                       o.full_inst_path})) begin
      string paths[$];
      string hit;
      string what;
      hit = "";
      what = (kind == "type") ? {"type override '", o.orig.m_type_name, "' -> '", o.ovrd.m_type_name, "'"}
                              : {"instance override '", o.orig.m_type_name, "' -> '", o.ovrd.m_type_name,
                                 "' at '", o.full_inst_path, "'"};
      if (m_create_paths.exists(o.orig.m_type_name)) paths = m_create_paths[o.orig.m_type_name];
      foreach (paths[i]) begin
        if (hit == "" && (kind == "type" || uvm_is_match(o.full_inst_path, paths[i]))) hit = paths[i];
      end
      if (hit == "")
        m_conflict("unused", kind, o.orig.m_type_name, o.ovrd.m_type_name, o.full_inst_path, "",
                   {what, " never applied: no '", o.orig.m_type_name, "' was created",
                    (kind == "inst") ? " at a matching path" : ""});
      else
        m_conflict("shadowed", kind, o.orig.m_type_name, o.ovrd.m_type_name, o.full_inst_path, "",
                   {what, " never applied although '", o.orig.m_type_name, "' was created at ", hit,
                    ": another override took precedence"});
    end
  endfunction

  function void m_find_loops(uvm_factory_override tovr[$]);
    string next[string];
    foreach (tovr[i]) begin
      if (tovr[i].orig.m_type_name != "") next[tovr[i].orig.m_type_name] = tovr[i].ovrd.m_type_name;
    end
    foreach (next[a]) begin
      string cur;
      string trail;
      int steps;
      cur = next[a];
      trail = {a, " -> ", cur};
      steps = 0;
      while (next.exists(cur) && cur != a && steps < 32) begin
        cur = next[cur];
        trail = {trail, " -> ", cur};
        steps++;
      end
      if (cur == a)
        m_conflict("loop", "type", a, next[a], "", "", {"override loop ", trail});
      else if (steps > 0)
        m_conflict("chain", "type", a, cur, "", "", {"override chain ", trail});
    end
  endfunction

  function void m_dump_factory();
    uvm_coreservice_t cs;
    uvm_factory f;
    uvm_default_factory df;
    uvm_factory_override tovr[$];
    uvm_factory_override iovr[$];
    string types[$];
    string tl;
    cs = uvm_coreservice_t::get();
    f = cs.get_factory();
    if ($cast(df, f)) begin
      df.m_ovs_state(tovr, iovr, types);
      foreach (tovr[i]) m_dump_override("type", tovr[i]);
      foreach (iovr[i]) m_dump_override("inst", iovr[i]);
      types.sort();
      tl = "";
      foreach (types[i]) tl = {tl, (i == 0) ? "" : ",", js(types[i])};
      emit("ftypes", {",\"n\":", jn(types.size()), ",\"names\":[", tl, "]"});
      m_find_loops(tovr);
    end
    foreach (m_conflicts[i]) emit("fconflict", m_conflicts[i]);
  endfunction

  //--------------------------------------------------------------------
  // Topology and runtime state
  function void m_dump_topology();
    uvm_root top;
    uvm_component kids[$];
    m_topology_done = 1;
    top = uvm_root::get();
    top.get_children(kids);
    foreach (kids[i]) m_dump_comp(kids[i], 1);
  endfunction

  function void m_dump_comp(uvm_component c, int depth);
    uvm_component kids[$];
    uvm_component parent;
    uvm_port_component_base pc;
    uvm_sequencer_base sq;
    uvm_test tt;
    uvm_env ee;
    uvm_agent ag;
    uvm_monitor mo;
    uvm_scoreboard sb;
    string cat;
    string conn;
    string extra;
    cat = "component";
    conn = "";
    extra = "";
    if ($cast(pc, c)) begin
      uvm_port_list l;
      cat = pc.is_port() ? "port" : pc.is_export() ? "export" : pc.is_imp() ? "imp" : "portcomp";
      pc.get_connected_to(l);
      foreach (l[n]) conn = {conn, (conn == "") ? "" : ",", js(n)};
    end
    else if ($cast(sq, c)) begin
      cat = "sequencer";
      extra = {",\"arb\":", js(sq.get_arbitration().name())};
    end
    else if ($cast(tt, c)) cat = "test";
    else if ($cast(ee, c)) cat = "env";
    else if ($cast(ag, c)) begin
      cat = "agent";
      extra = {",\"active\":", js(ag.get_is_active().name())};
    end
    else if ($cast(mo, c)) cat = "monitor";
    else if ($cast(sb, c)) cat = "scoreboard";
    else if (c.has_child("seq_item_port") != 0) cat = "driver";
    parent = c.get_parent();
    emit("comp", {",\"path\":", js(c.get_full_name()), ",\"name\":", js(c.get_name()),
                  ",\"type\":", js(c.get_type_name()), ",\"cat\":", js(cat),
                  ",\"parent\":", js((parent == null) ? "" : parent.get_full_name()),
                  ",\"depth\":", jn(depth), ",\"id\":", jn(c.get_inst_id()), extra,
                  ",\"conn\":[", conn, "]"});
    c.get_children(kids);
    foreach (kids[i]) m_dump_comp(kids[i], depth + 1);
  endfunction

  function void m_phase_change(uvm_phase phase, uvm_phase_state_change change);
    uvm_phase_state st;
    if (phase.get_phase_type() != UVM_PHASE_NODE) return;
    st = change.get_state();
    emit("phase", {",\"phase\":", js(phase.get_name()), ",\"state\":", js(st.name()),
                   ",\"domain\":", js(phase.get_domain_name())});
    if (!m_topology_done && st == UVM_PHASE_ENDED && phase.get_name() == "end_of_elaboration")
      m_dump_topology();
  endfunction

  function void m_objection(string op, uvm_objection objection, uvm_object obj, string description,
                            int count);
    string path;
    path = (obj == null) ? "" : obj.get_full_name();
    if (op == "raise") m_count(path, "objections_raised");
    emit("obj", {",\"op\":", js(op), ",\"comp\":", js(path), ",\"objection\":", js(objection.get_name()),
                 ",\"desc\":", js(description), ",\"count\":", jn(count),
                 ",\"total\":", jn(objection.get_objection_count(obj))});
  endfunction

  function void m_dump_component_state();
    foreach (m_ccount[p]) begin
      int unsigned c[string];
      string body;
      c = m_ccount[p];
      body = "";
      foreach (c[n]) body = {body, (body == "") ? "" : ",", js(n), ":", jn(c[n])};
      emit("cstate", {",\"path\":", js(p), ",\"counts\":{", body, "}"});
    end
  endfunction

  //--------------------------------------------------------------------
  // Sequences, items, arbitration, locks
  virtual function void seq_start(uvm_sequence_base seq, uvm_sequencer_base sqr,
                                  uvm_sequence_base parent, int prio);
    string s;
    s = m_sqr_name(sqr);
    if (s != "") m_count(s, "sequences");
    emit("seq", {",\"op\":\"start\",\"id\":", jn(m_id(seq)), ",\"name\":", js(seq.get_full_name()),
                 ",\"type\":", js(seq.get_type_name()), ",\"sqr\":", js(s),
                 ",\"parent\":", jn(m_id(parent)), ",\"prio\":", jn(prio)});
  endfunction

  virtual function void seq_end(uvm_sequence_base seq);
    string prefix;
    string held[$];
    prefix = {jn(m_id(seq)), "@"};
    foreach (m_locks[k]) begin
      if (k.len() > prefix.len() && k.substr(0, prefix.len() - 1) == prefix) held.push_back(k);
    end
    // A lock still held when the sequence ends is released by the sequencer clean-up
    foreach (held[i]) begin
      m_locks.delete(held[i]);
      emit("lock", {",\"op\":\"release_at_end\",\"sqr\":",
                    js(held[i].substr(prefix.len(), held[i].len() - 1)), ",\"seq\":", jn(m_id(seq))});
    end
    emit("seq", {",\"op\":\"end\",\"id\":", jn(m_id(seq)),
                 ",\"state\":", js(seq.get_sequence_state().name())});
  endfunction

  virtual function void item_event(string what, uvm_sequence_base seq, uvm_sequence_item item,
                                   uvm_sequencer_base sqr);
    string extra;
    extra = "";
    if (what == "request" || what == "send") extra = {",\"type\":", js(item.get_type_name())};
    if (what == "send") begin
      string v;
      v = item.convert2string();
      if (v == "") v = $sformatf("%p", item);
      extra = {extra, ",\"val\":", js(v, 1500)};
      if (sqr != null) m_count(sqr.get_full_name(), "items");
    end
    emit("item", {",\"op\":", js(what), ",\"id\":", jn(m_id(item)),
                  ",\"tid\":", jn(item.get_transaction_id()), ",\"seq\":", jn(m_id(seq)),
                  ",\"sqr\":", js(m_sqr_name(sqr)), extra});
  endfunction

  virtual function void arb_request(uvm_sequencer_base sqr, uvm_sequence_base seq, int request_id,
                                    int item_priority, bit lock_request);
    emit("arb", {",\"op\":\"req\",\"sqr\":", js(m_sqr_name(sqr)), ",\"seq\":", jn(m_id(seq)),
                 ",\"rid\":", jn(request_id), ",\"prio\":", jn(m_prio(seq, item_priority)),
                 ",\"lock\":", jb(lock_request)});
  endfunction

  virtual function void arb_grant(uvm_sequencer_base sqr, uvm_sequence_base seq, int request_id);
    emit("arb", {",\"op\":\"grant\",\"sqr\":", js(m_sqr_name(sqr)), ",\"seq\":", jn(m_id(seq)),
                 ",\"rid\":", jn(request_id)});
  endfunction

  virtual function void arb_select(uvm_sequencer_base sqr, uvm_sequence_request selected,
                                   uvm_sequence_request waiting[$]);
    string w;
    string s;
    s = m_sqr_name(sqr);
    w = "";
    foreach (waiting[i]) begin
      uvm_sequence_request r;
      r = waiting[i];
      w = {w, (i == 0) ? "" : ",", "{\"rid\":", jn(r.request_id), ",\"seq\":", jn(m_id(r.sequence_ptr)),
           ",\"prio\":", jn(m_prio(r.sequence_ptr, r.item_priority)),
           ",\"lock\":", jb(r.request.name() == "SEQ_TYPE_LOCK"),
           ",\"blocked\":", jb((r.sequence_ptr != null) && sqr.is_blocked(r.sequence_ptr)), "}"};
    end
    m_count(s, "arbitrations");
    m_max(s, "max_waiting", waiting.size());
    emit("arb", {",\"op\":\"select\",\"sqr\":", js(s), ",\"mode\":", js(sqr.get_arbitration().name()),
                 ",\"rid\":", jn(selected.request_id), ",\"seq\":", jn(m_id(selected.sequence_ptr)),
                 ",\"prio\":", jn(m_prio(selected.sequence_ptr, selected.item_priority)),
                 ",\"wait\":[", w, "]"});
  endfunction

  virtual function void lock_event(string what, uvm_sequencer_base sqr, uvm_sequence_base seq);
    string key;
    key = {jn(m_id(seq)), "@", m_sqr_name(sqr)};
    if (what == "lock_granted" || what == "grab_granted") begin
      m_locks[key] = 1;
      m_count(m_sqr_name(sqr), "locks");
    end
    else if (what == "release") m_locks.delete(key);
    emit("lock", {",\"op\":", js(what), ",\"sqr\":", js(m_sqr_name(sqr)), ",\"seq\":", jn(m_id(seq))});
  endfunction

  //--------------------------------------------------------------------
  // Configuration and resource databases
  virtual function void config_db_access(string op, string cntxt, string scope, string field,
                                         uvm_resource_base rsrc, int candidates);
    string extra;
    extra = "";
    if (rsrc != null)
      extra = {",\"type\":", js(rsrc.m_value_type_name()), ",\"val\":", js(rsrc.m_value_as_string(), 500),
               ",\"prec\":", jn(rsrc.precedence), ",\"rscope\":", js(rsrc.get_scope())};
    m_count(cntxt, {"config_", op, (rsrc == null) ? "_miss" : ""});
    emit("cfg", {",\"op\":", js(op), ",\"cntxt\":", js(cntxt), ",\"scope\":", js(scope),
                 ",\"field\":", js(field), ",\"ok\":", jb(rsrc != null), ",\"n\":", jn(candidates), extra});
  endfunction

  function void m_dump_rsrc(string name, uvm_resource_base r);
    string acc;
    acc = "";
    if (r.dbg != null) begin
      uvm_resource_types::access_t a[string];
      a = r.dbg.access;
      foreach (a[who]) begin
        acc = {acc, (acc == "") ? "" : ",", "{\"who\":", js(who), ",\"r\":", jn(a[who].read_count),
               ",\"w\":", jn(a[who].write_count),
               ",\"rt\":", tf(real'(a[who].read_time) / m_units_per_ns),
               ",\"wt\":", tf(real'(a[who].write_time) / m_units_per_ns), "}"};
      end
    end
    emit("rsrc", {",\"name\":", js(name), ",\"scope\":", js(r.get_scope()),
                  ",\"type\":", js(r.m_value_type_name()), ",\"val\":", js(r.m_value_as_string(), 500),
                  ",\"prec\":", jn(r.precedence), ",\"ro\":", jb(r.is_read_only()),
                  ",\"access\":[", acc, "]"});
  endfunction

  function void m_dump_resources();
    uvm_resource_pool rp;
    uvm_resource_types::rsrc_shared_q_t rt[string];
    uvm_resource_types::rsrc_shared_q_t tt[uvm_resource_base];
    get_t gr[$];
    rp = uvm_resource_pool::get();
    rt = rp.rtab;
    foreach (rt[name]) begin
      uvm_resource_base q[$];
      if (rt[name] == null) continue;
      q = rt[name].value;
      foreach (q[i]) m_dump_rsrc(name, q[i]);
    end
    tt = rp.ttab;
    foreach (tt[th]) begin
      uvm_resource_base q[$];
      if (tt[th] == null) continue;
      q = tt[th].value;
      foreach (q[i]) begin
        if (q[i].get_name() == "") m_dump_rsrc("", q[i]);
      end
    end
    gr = rp.get_record;
    foreach (gr[i]) begin
      string extra;
      extra = "";
      if (gr[i].rsrc != null)
        extra = {",\"type\":", js(gr[i].rsrc.m_value_type_name()), ",\"rscope\":", js(gr[i].rsrc.get_scope()),
                 ",\"prec\":", jn(gr[i].rsrc.precedence)};
      emit("lookup", {",\"name\":", js(gr[i].name), ",\"scope\":", js(gr[i].scope),
                      ",\"ok\":", jb(gr[i].rsrc != null), extra}, real'(gr[i].t) / m_units_per_ns);
    end
  endfunction

  //--------------------------------------------------------------------
  // Messages and analysis traffic
  virtual function void report_event(uvm_report_message msg);
    uvm_report_object ro;
    string comp;
    string sev;
    string ctx;
    ro = msg.get_report_object();
    comp = (ro == null) ? "" : ro.get_full_name();
    sev = msg.get_severity().name();
    ctx = msg.get_context();
    m_count(comp, sev);
    emit("msg", {",\"sev\":", js(sev), ",\"id\":", js(msg.get_id()), ",\"comp\":", js(comp),
                 (ctx == "") ? "" : {",\"ctx\":", js(ctx)},
                 ",\"file\":", js(msg.get_filename()), ",\"line\":", jn(msg.get_line()),
                 ",\"msg\":", js(msg.get_message(), 1000)});
  endfunction

  virtual function void analysis_write(string port, string type_name, string value);
    m_count(port, "writes");
    emit("write", {",\"port\":", js(port), ",\"type\":", js(type_name), ",\"val\":", js(value, 1500)});
  endfunction
endclass

// Registered during static initialization (see m_register)
// verilator lint_save
// verilator lint_off UNUSEDSIGNAL
bit ovs_uvm_debug_registered = ovs_uvm_debug::m_register();
// verilator lint_restore
