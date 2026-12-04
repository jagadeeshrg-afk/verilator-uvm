// DESCRIPTION: Verilator: --x-prop four-state simulation: X through
// operators, if, case, ports, functions and registers
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

`define STRINGIFY(x) `"x`"
// verilog_format: off
`define checkx(gotv, expv) \
  if ((gotv) !== (expv)) begin \
    $write("%%Error: %s:%0d: got %b (unknown %b), expected %b\n", `__FILE__, `__LINE__, \
           (gotv), $isunknown(gotv), (expv)); \
    $stop; \
  end
// verilog_format: on

`ifdef PESSIMISTIC
`define OPT_PESS(opt, pess) pess
`else
`define OPT_PESS(opt, pess) opt
`endif

module t (  /*AUTOARG*/
    // Inputs
    clk
);
  input clk;

  integer cyc = 0;

  logic [7:0] u;  // Never written, so X
  logic [7:0] a;
  logic xbit;
  logic [1:0] sel;
  logic [7:0] zero = 8'd0;
  logic [3:0] q;
  logic [7:0] o;
  logic [7:0] o2;
  logic [7:0] r_case;
  logic [7:0] r_casez;
  logic [7:0] r_casex;
  logic [7:0] r_if;
  logic [7:0] r_not;
  logic [7:0] r_empty;
  logic [7:0] r_cond;
  logic [7:0] r_wild;
  logic [6:0] d7 = 7'b1010101;
  logic [2:0] idx;
  logic [3:0] arr[3];
  logic [1:0] aidx;

  initial begin
    arr[0] = 4'd1;
    arr[1] = 4'd2;
    arr[2] = 4'd3;
  end

  sub u_sub (
      .in(a),
      .out(o)
  );
  // verilator lint_off PINCONNECTEMPTY
  sub u_open (
      .in(),
      .out(o2)
  );
  // verilator lint_on PINCONNECTEMPTY

  function automatic logic [7:0] inc(input logic [7:0] v);
    return v + 8'd1;
  endfunction

  // verilator lint_off CASEWITHX
  always_comb begin
    case (sel)
      2'b00: r_case = 8'd0;
      2'b01: r_case = 8'd1;
      2'b1x: r_case = 8'd5;
      default: r_case = 8'd7;
    endcase
  end
  // verilator lint_on CASEWITHX

  always_comb begin
    casez (sel)
      2'b1?: r_casez = 8'd1;
      default: r_casez = 8'd2;
    endcase
  end

  // verilator lint_off CASEX
  always_comb begin
    casex (sel)
      2'b?1: r_casex = 8'd3;
      default: r_casex = 8'd4;
    endcase
  end
  // verilator lint_on CASEX

  // A ? inside an item that is not a constant is a wildcard, not an unknown
  always_comb begin
    casez (2'b10)
      (idx[0] ? 2'b1? : 2'b01): r_wild = 8'd8;
      default: r_wild = 8'd9;
    endcase
  end

  always_comb begin
    if (xbit) r_if = 8'd1;
    else r_if = 8'd2;
  end

  // Kept as written until --x-prop has run, not swapped to if (xbit)
  always_comb begin
    if (!xbit) r_not = 8'd3;
    else r_not = 8'd4;
  end

  // Kept as written, not made into if (!xbit)
  always_comb begin
    r_empty = 8'd5;
    if (xbit) begin
    end
    else begin
      r_empty = 8'd6;
    end
  end

  assign r_cond = xbit ? 8'haa : 8'hab;

  always_ff @(posedge clk) begin
    if (cyc == 2) q <= 4'd0;
    else q <= q + 4'd1;
  end

`ifdef TRACE
  initial begin
    $dumpfile(`STRINGIFY(`TEST_DUMPFILE));
    $dumpvars();
  end
`endif

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 0) begin
      a <= 8'bxxxx_0101;
      xbit <= 1'bx;
      sel <= 2'b1x;
      idx <= 3'd7;
      aidx <= 2'd3;
    end
    else if (cyc == 1) begin
      `checkx(u, 8'bxxxx_xxxx);
      `checkx(a, 8'bxxxx_0101);
      `checkx($isunknown(a), 1'b1);
      `checkx($isunknown(a & 8'h0f), 1'b0);
      `checkx(a & 8'h0f, 8'b0000_0101);
      `checkx(a & 8'hf0, 8'bxxxx_0000);
      `checkx(a | 8'hf0, 8'b1111_0101);
      `checkx(a | 8'h0f, 8'bxxxx_1111);
      `checkx(a ^ 8'h0f, 8'bxxxx_1010);
      `checkx(~a, 8'bxxxx_1010);
      `checkx(|a, 1'b1);
      `checkx(&a, 1'b0);
      `checkx(^a, 1'bx);
      `checkx(a == 8'h05, 1'bx);
      `checkx(a == 8'h06, 1'b0);
      `checkx(a != 8'h06, 1'b1);
      `checkx(a + 8'd1, 8'bxxxx_xxxx);
      `checkx({a[3:0], a[7:4]}, 8'b0101_xxxx);
      `checkx(a << 4, 8'b0101_0000);
      `checkx(a >> 4, 8'b0000_xxxx);
      `checkx(8'h01 << xbit, 8'bxxxx_xxxx);
      `checkx(xbit && 1'b0, 1'b0);
      `checkx(xbit && 1'b1, 1'bx);
      `checkx(xbit || 1'b1, 1'b1);
      `checkx(!xbit, 1'bx);
      `checkx(8'd5 / zero, 8'bxxxx_xxxx);
      // Unknown bits are not counted
      `checkx($countones(a), 2);
      `checkx($onehot(a), 1'b0);
      `checkx($onehot0(a & 8'hf1), 1'b1);
      // A select past the end reads X
      `checkx(d7[idx], 1'bx);
      `checkx(d7[idx-3'd1+:2], 2'bx1);
      `checkx(d7[idx-3'd3+:2], 2'b01);
      `checkx(arr[aidx], 4'bxxxx);
      `checkx(arr[aidx-2'd1], 4'd3);
      // Items that are not constants, one of them past the end
      case (1'b0)
        d7[idx]: $stop;
        default: ;
      endcase
      case (1'b1)
        d7[idx-3'd1]: ;
        default: $stop;
      endcase
      `checkx(inc(8'd1), 8'd2);
      `checkx(inc(a), 8'bxxxx_xxxx);
      `checkx(q, 4'bxxxx);
      `checkx(o, 8'bxxxx_1010);
      `checkx(o2, 8'bxxxx_xxxx);
      // X condition
      `checkx(r_if, `OPT_PESS(8'd2, 8'bxxxx_xxxx));
      `checkx(r_not, `OPT_PESS(8'd4, 8'bxxxx_xxxx));
      `checkx(r_empty, `OPT_PESS(8'd6, 8'bxxxx_xxxx));
      `checkx(r_cond, `OPT_PESS(8'b1010_101x, 8'bxxxx_xxxx));
      `checkx(r_wild, 8'd8);
      // Nothing to set to X under these: an X takes the else branch, and an X
      // selector matches as with ===, in both modes (? is z, which no X matches)
      if (!xbit) $stop;
      // verilator lint_off CASEWITHX
      case (sel)
        2'b10: $stop;
        2'b1?: $stop;
        default: ;
      endcase
      // verilator lint_on CASEWITHX
      // sel = 1x
      `checkx(r_case, `OPT_PESS(8'd5, 8'bxxxx_xxxx));
      `checkx(r_casez, `OPT_PESS(8'd1, 8'bxxxx_xxxx));
      `checkx(r_casex, `OPT_PESS(8'd3, 8'bxxxx_xxxx));
      sel <= 2'bx1;
    end
    else if (cyc == 2) begin
      // sel = x1
      `checkx(r_case, `OPT_PESS(8'd7, 8'bxxxx_xxxx));
      `checkx(r_casez, `OPT_PESS(8'd2, 8'bxxxx_xxxx));
      `checkx(r_casex, `OPT_PESS(8'd3, 8'bxxxx_xxxx));
      sel <= 2'b01;
      xbit <= 1'b1;
    end
    else if (cyc == 3) begin
      `checkx(q, 4'd0);
      `checkx(r_case, 8'd1);
      `checkx(r_casez, 8'd2);
      `checkx(r_casex, 8'd3);
      `checkx(r_if, 8'd1);
      `checkx(r_not, 8'd4);
      `checkx(r_empty, 8'd5);
      `checkx(r_cond, 8'haa);
    end
    else if (cyc == 4) begin
      `checkx(q, 4'd1);
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule

module sub (
    input logic [7:0] in,
    output logic [7:0] out
);
  assign out = ~in;
endmodule
