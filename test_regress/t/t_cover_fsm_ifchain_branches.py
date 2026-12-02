#!/usr/bin/env python3
# DESCRIPTION: Verilator: FSM coverage arcs from transitions inside if-chain branches
#
# This program is free software; you can redistribute it and/or modify it
# under the terms of either the GNU Lesser General Public License Version 3
# or the Perl Artistic License Version 2.0.
# SPDX-FileCopyrightText: 2026 Wilson Snyder
# SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

import os

import vltest_bootstrap

test.scenarios('simulator')

# With line coverage every branch also ends with a coverage counter, and the
# chains stay if statements
test.compile(verilator_flags2=['--cc --coverage-line --coverage-fsm'])

test.execute()

# Check the fresh coverage data for arcs that only exist under a branch: an
# annotated file left over from an earlier run would hide missing arcs.
test.file_grep(test.obj_dir + "/coverage.dat", r"RUN->WAIT")
test.file_grep(test.obj_dir + "/coverage.dat", r"DONE->LOAD")
test.file_grep(test.obj_dir + "/coverage.dat", r"BUSY->FAIL")
test.file_grep(test.obj_dir + "/coverage.dat", r"S0->S3")

test.run(cmd=[
    os.environ["VERILATOR_ROOT"] + "/bin/verilator_coverage",
    "--annotate",
    test.obj_dir + "/annotated",
    "--include-reset-arcs",
    test.obj_dir + "/coverage.dat",
],
         verilator_run=True)

test.files_identical(test.obj_dir + "/annotated/" + test.name + ".v", test.golden_filename)

test.passes()
