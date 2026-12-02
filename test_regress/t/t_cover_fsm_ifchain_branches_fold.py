#!/usr/bin/env python3
# DESCRIPTION: Verilator: FSM coverage arcs from if-chain branches, without line coverage
#
# This program is free software; you can redistribute it and/or modify it
# under the terms of either the GNU Lesser General Public License Version 3
# or the Perl Artistic License Version 2.0.
# SPDX-FileCopyrightText: 2026 Wilson Snyder
# SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

import os

import vltest_bootstrap

test.scenarios('simulator')
test.top_filename = "t/t_cover_fsm_ifchain_branches.v"

# Without line coverage V3Const folds a chain that ends in else, branch bodies
# included, into one assignment of nested conditionals. The arcs are the same
# as in t_cover_fsm_ifchain_branches.
test.compile(verilator_flags2=['--cc --coverage-fsm'])

test.execute()

test.file_grep(test.obj_dir + "/coverage.dat", r"S0->S3")
test.file_grep(test.obj_dir + "/coverage.dat", r"DONE->LOAD")

test.run(cmd=[
    os.environ["VERILATOR_ROOT"] + "/bin/verilator_coverage",
    "--annotate",
    test.obj_dir + "/annotated",
    "--include-reset-arcs",
    test.obj_dir + "/coverage.dat",
],
         verilator_run=True)

test.files_identical(test.obj_dir + "/annotated/" + test.top_filename[2:], test.golden_filename)

test.passes()
