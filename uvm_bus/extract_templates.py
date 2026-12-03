#!/usr/bin/env python3
"""Extract the UVM testbench code blocks from the skill's testbench-templates.md, verbatim,
into tb/*.sv, and write the package wrappers around them.

usage: extract_templates.py <path-to-testbench-templates.md> <output-dir>
"""
import os
import re
import sys

SECTION_TO_FILE = {
    2: 'bus_if.sv',
    3: 'bus_item.sv',
    4: 'bus_agent_cfg.sv',
    5: 'bus_sequencer.sv',
    6: 'bus_driver.sv',
    7: 'bus_monitor.sv',
    8: 'bus_agent.sv',
    9: 'bus_seq_lib.sv',
    10: 'dut_env_cfg.sv',      # env cfg + virtual sequencer
    11: 'dut_scoreboard.sv',   # first block only (single-stream scoreboard)
    12: 'dut_cov.sv',
    13: 'dut_env.sv',
    14: 'dut_vseq_lib.sv',
    15: 'dut_tests.sv',        # first block only (base test + random test)
    16: 'tb_top.sv',
}

PACKAGES = {
    'bus_agent_pkg.sv': ('bus_agent_pkg', [],
                         ['bus_item.sv', 'bus_agent_cfg.sv', 'bus_sequencer.sv', 'bus_driver.sv',
                          'bus_monitor.sv', 'bus_agent.sv', 'bus_seq_lib.sv']),
    'dut_env_pkg.sv': ('dut_env_pkg', ['bus_agent_pkg'],
                       ['dut_env_cfg.sv', 'dut_scoreboard.sv', 'dut_cov.sv', 'dut_env.sv',
                        'dut_vseq_lib.sv']),
    'dut_test_pkg.sv': ('dut_test_pkg', ['bus_agent_pkg', 'dut_env_pkg'], ['dut_tests.sv']),
}


def first_blocks(md_path):
    """Return {section number: text of the first ```systemverilog block in that section}."""
    blocks = {}
    section = None
    in_fence = False
    fence_lang = ''
    cur = []
    with open(md_path, encoding='utf-8') as f:
        for raw in f:
            line = raw.rstrip('\n')
            if line.lstrip().startswith('```'):
                if not in_fence:
                    in_fence = True
                    fence_lang = line.strip()[3:].strip()
                    cur = []
                else:
                    in_fence = False
                    if fence_lang == 'systemverilog' and section is not None and section not in blocks:
                        blocks[section] = '\n'.join(cur) + '\n'
                continue
            if in_fence:
                cur.append(line)
                continue
            m = re.match(r'^## (\d+)\. ', line)
            if m:
                section = int(m.group(1))
    return blocks


def main():
    md_path, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    blocks = first_blocks(md_path)
    for sec, name in sorted(SECTION_TO_FILE.items()):
        if sec not in blocks:
            sys.exit('section %d has no systemverilog block' % sec)
        with open(os.path.join(out_dir, name), 'w', encoding='utf-8') as f:
            f.write('// Extracted verbatim from the uvm-verification-guidelines skill, '
                    'testbench-templates.md section %d.\n' % sec)
            f.write(blocks[sec])
        print('  section %2d -> %-20s %4d lines' % (sec, name, blocks[sec].count('\n')))
    for fname, (pkg, imports, includes) in PACKAGES.items():
        with open(os.path.join(out_dir, fname), 'w', encoding='utf-8') as f:
            f.write('package %s;\n  import uvm_pkg::*;\n  `include "uvm_macros.svh"\n' % pkg)
            for imp in imports:
                f.write('  import %s::*;\n' % imp)
            f.write('\n')
            for inc in includes:
                f.write('  `include "%s"\n' % inc)
            f.write('endpackage\n')
        print('  package    -> %s' % fname)
    # The flattened UVM file used by Verilator's tests already defines every UVM macro,
    # so the include of uvm_macros.svh only needs to resolve.
    with open(os.path.join(out_dir, 'uvm_macros.svh'), 'w', encoding='utf-8') as f:
        f.write('// Stub: the UVM macros are defined by the flattened uvm_pkg_all_*.svh file.\n')


if __name__ == '__main__':
    main()
