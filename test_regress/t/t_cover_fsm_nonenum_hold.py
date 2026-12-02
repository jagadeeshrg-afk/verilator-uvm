#!/usr/bin/env python3
# DESCRIPTION: Verilator: FSM coverage of non-enum FSMs with transitions that keep the state
#
# This program is free software; you can redistribute it and/or modify it
# under the terms of either the GNU Lesser General Public License Version 3
# or the Perl Artistic License Version 2.0.
# SPDX-FileCopyrightText: 2026 Wilson Snyder
# SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0

import os

import vltest_bootstrap

test.scenarios('simulator')

# Without branch coverage the ternaries stay ternaries
test.compile(verilator_flags2=['--cc --coverage-fsm'])

test.execute()

# Check the fresh coverage data for arcs that only exist next to a hold: an
# annotated file left over from an earlier run would hide them.
test.file_grep(test.obj_dir + "/coverage.dat", r"RUN->DONE")
test.file_grep(test.obj_dir + "/coverage.dat", r"WAIT->RUN")
test.file_grep(test.obj_dir + "/coverage.dat", r"C->A")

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
