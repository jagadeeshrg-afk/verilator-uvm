"""ODS: an open debug suite around Verilator and GTKWave.

The modules read what a Verilator run leaves behind (the --json-only netlist,
a VCD waveform, coverage data, the simulation log) and build the debug views:
driver tracing, source-to-wave navigation, assertion and coverage views, UVM
and transaction views, schematics, and checkpoint-based time travel.
"""

__version__ = "0.1.0"
