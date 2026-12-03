#!/usr/bin/env python3
# DESCRIPTION: Verilator: Verilog Test driver/expect definition
#
# This program is free software; you can redistribute it and/or modify it
# under the terms of either the GNU Lesser General Public License Version 3
# or the Perl Artistic License Version 2.0.
# SPDX-FileCopyrightText: 2026 Wilson Snyder
# SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

import json

import vltest_bootstrap

test.priority(50)
test.scenarios('vlt')

if test.have_dev_gcov:
    test.skip("Test suite intended for full dev coverage without needing this test")

test.compile(v_flags2=[
    "--binary",
    test.build_jobs_groups,
    "--CFLAGS -O0",
    "-Wall",
    "--uvm-debug",
    "+incdir+t/uvm",  #
    "t/uvm/uvm_pkg_all_v2020_3_2_nodpi.svh",
])

jsonl = test.obj_dir + "/ovs_uvm_debug.jsonl"
test.execute(all_run_flags=['+UVM_NO_RELNOTES', '+OVS_UVM_DEBUG_FILE=' + jsonl])

test.file_grep(test.run_log_filename, r'\*-\* All Finished \*-\*')
test.file_grep(test.run_log_filename, r'\[OVS\] UVM debug: \d+ records in ')
test.file_grep(test.run_log_filename, r'\[OVS\] factory late: type override .cfg_obj.')

with open(jsonl, encoding='utf-8') as fh:
    recs = [json.loads(line) for line in fh]


def find(rec_kind, **want):
    return [r for r in recs if r['k'] == rec_kind and all(r.get(a) == v for a, v in want.items())]


def expect(cond, what):
    if not cond:
        test.error("ovs_uvm_debug.jsonl: expected " + what)


expect(recs[0]['k'] == 'header' and recs[-1]['k'] == 'end', "header first and end last")
expect(all(b['t'] >= 0 for b in recs), "non-negative times")

# Factory: replacement tracing through the chain pkt -> big_pkt -> huge_pkt
made = find('fcreate', req='pkt', res='huge_pkt')
expect(len(made) == 10, "10 pkt creations resolved to huge_pkt, got %d" % len(made))
expect([c['ovrd'] for c in made[0]['chain']] == ['big_pkt', 'huge_pkt'], "the two-step chain")
expect(find('fcreate', req='pkt_seq', res='pkt_seq_slow', path='uvm_test_top.e.ag.sqr.top.b'),
       "instance override of sequence b")
expect(find('fcreate', req='test', by='name', what='component'), "test created by name")
for outcome in ('added', 'kept', 'replaced', 'identical', 'duplicate'):
    expect(find('fovr', outcome=outcome), "an override with outcome " + outcome)
late = find('fovr', orig='cfg_obj', ovrd='cfg_obj2')
expect(late and 'late' in late[0], "cfg_obj override flagged late")
conflicts = {c['what'] for c in find('fconflict')}
for what in ('kept', 'replaced', 'identical', 'duplicate', 'late', 'shadowed', 'unused', 'chain'):
    expect(what in conflicts, "conflict " + what)
expect(find('fstate', kind='type', orig='pkt', ovrd='big_pkt'), "final type override table")
expect(find('ftypes') and 'huge_pkt' in find('ftypes')[0]['names'], "registered types")

# Topology with categories and port connections
cats = {c['path']: c['cat'] for c in find('comp')}
expect(cats.get('uvm_test_top') == 'test', "test component")
expect(cats.get('uvm_test_top.e.ag') == 'agent', "agent")
expect(cats.get('uvm_test_top.e.ag.sqr') == 'sequencer', "sequencer")
expect(cats.get('uvm_test_top.e.ag.d') == 'driver', "driver")
expect(cats.get('uvm_test_top.e.s') == 'scoreboard', "scoreboard")
ap = find('comp', path='uvm_test_top.e.ag.d.ap')
expect(ap and ap[0]['cat'] == 'port' and 'uvm_test_top.e.s.imp' in ap[0]['conn'],
       "analysis port connected to the scoreboard imp")
expect(find('phase', phase='run', state='UVM_PHASE_STARTED'), "run phase start")
expect(find('obj', op='raise', comp='uvm_test_top'), "objection raised by the test")

# Sequence tree, items, arbitration and locks
top = find('seq', op='start', type='top_seq')
expect(top, "top_seq started")
kids = [s for s in find('seq', op='start') if top and s['parent'] == top[0]['id']]
expect(len(kids) == 4, "four children of top_seq, got %d" % len(kids))
expect(len(find('seq', op='end')) == len(find('seq', op='start')), "every sequence ended")
for op in ('request', 'grant', 'send', 'done'):
    expect(len(find('item', op=op)) == 10, "10 item %s events" % op)
expect(find('item', op='send', val='src=1 data=0x10'), "item value from convert2string")
sel = find('arb', op='select', mode='UVM_SEQ_ARB_STRICT_FIFO')
expect(any(len(s['wait']) > 1 for s in sel), "an arbitration with competing requests")
for op in ('lock_request', 'lock_granted', 'grab_request', 'grab_granted', 'release'):
    expect(find('lock', op=op), "lock event " + op)

# Configuration and resource databases
expect(find('cfg', op='set', field='early_knob'), "config set before run_test")
expect(find('cfg', op='get', field='cfg', ok=1, cntxt='uvm_test_top.e.ag'), "successful get")
expect(find('cfg', op='get', field='missing_knob', ok=0), "failed get")
expect(find('rsrc', name='mode', val='"fast"'), "resource pool entry")
expect(find('lookup', name='mode', ok=1), "resource lookup trace")

# Messages and analysis traffic
expect(len(find('write', port='uvm_test_top.e.ag.d.ap')) == 10, "10 analysis writes")
drv = find('msg', id='DRV')
expect(len(drv) == 10 and drv[0]['file'].endswith('t_uvm_ovs_debug.v'), "driver messages with file")
expect(find('cstate', path='uvm_test_top.e.ag.sqr'), "sequencer runtime counters")

test.passes()
