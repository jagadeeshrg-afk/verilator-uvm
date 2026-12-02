// DESCRIPTION: Verilator: FSM coverage of non-enum FSMs with transitions that keep the state
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// In an FSM without an enum, a case item that keeps the state
// ('state_d = state_q'), a ternary with the state register in one arm, and a
// nested ternary are all part of the FSM, not non-constant targets: a hold
// adds no arc and no state.

module fsm_localparam (
    input logic clk,
    input logic rst,
    input logic start,
    input logic done,
    input logic stall
);
  localparam logic [1:0] IDLE = 2'd0;
  localparam logic [1:0] RUN = 2'd1;
  localparam logic [1:0] WAIT = 2'd2;
  localparam logic [1:0] DONE = 2'd3;

  logic [1:0] state_q, state_d;

  always_comb begin
    state_d = state_q;
    case (state_q)
      IDLE: if (start) state_d = RUN;
      // A ternary with a hold in one arm
      RUN: state_d = done ? DONE : state_q;
      // The hold first, then a nested ternary
      WAIT: state_d = stall ? state_q : (done ? DONE : RUN);
      // A ternary of constants nested in a ternary
      DONE: state_d = start ? (stall ? WAIT : RUN) : IDLE;
      // An explicit hold
      default: state_d = state_q;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

module fsm_parameter #(
    parameter logic [1:0] A = 2'd0,
    parameter logic [1:0] B = 2'd1,
    parameter logic [1:0] C = 2'd2
) (
    input logic clk,
    input logic rst,
    input logic go
);
  logic [1:0] state;

  // One block, with nonblocking holds
  always_ff @(posedge clk) begin
    if (rst) state <= A;
    else begin
      case (state)
        A: state <= go ? B : state;
        B: state <= C;
        C: state <= go ? A : state;
        default: state <= state;
      endcase
    end
  end
endmodule

module fsm_forced (
    input logic clk,
    input logic rst,
    input logic go
);
  logic [1:0] state  /*verilator fsm_state*/;

  always_ff @(posedge clk) begin
    if (rst) state <= 2'd0;
    else begin
      case (state)
        2'd0: state <= go ? 2'd1 : state;
        2'd1: state <= 2'd2;
        2'd2: state <= go ? 2'd0 : state;
        // Never reached; it only keeps the state
        2'd3: state <= state;
        default: state <= 2'd0;
      endcase
    end
  end
endmodule

module t (
    input logic clk
);
  int cyc = 0;

  // Inputs as functions of the cycle, sampled at the next clock edge
  wire rst = cyc == 0;
  wire start = cyc == 1 || cyc == 4 || cyc == 8 || cyc == 12 || cyc == 14;
  wire done = cyc == 3 || cyc == 7 || cyc == 10 || cyc == 13 || cyc == 15;
  wire stall = cyc == 4 || cyc == 5 || cyc == 14;
  wire go = cyc == 2 || cyc == 5 || cyc == 9;

  fsm_localparam localparam_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .done(done),
      .stall(stall)
  );
  fsm_parameter parameter_u (
      .clk(clk),
      .rst(rst),
      .go(go)
  );
  fsm_forced forced_u (
      .clk(clk),
      .rst(rst),
      .go(go)
  );

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 18) begin
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule
