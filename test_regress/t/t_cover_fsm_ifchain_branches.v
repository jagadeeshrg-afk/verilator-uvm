// DESCRIPTION: Verilator: FSM coverage arcs from transitions inside if-chain branches
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// FSMs written as an if/else-if chain on the state rather than a case. A
// branch whose transitions are under an if with no else, a nested if/else-if
// chain, a nested case or nested ternaries, or after other statements gives
// arcs, as a case item does. A chain in which some branch has no constant
// target, or targets that cannot be known (a non-constant target, a write to
// part of the next-state variable, a task call), is still not an FSM.

module fsm_twoproc (
    input logic clk,
    input logic rst,
    input logic start,
    input logic stall,
    input logic done,
    output logic busy
);
  typedef enum logic [2:0] {
    IDLE = 3'd0,
    LOAD = 3'd1,
    RUN = 3'd2,
    WAIT = 3'd3,
    DONE = 3'd4
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    state_d = state_q;
    busy = 1'b0;
    // An if with no else
    if (state_q == IDLE) begin
      if (start) state_d = LOAD;
    end
    // Another statement first, then a ternary
    else if (state_q == LOAD) begin
      busy = 1'b1;
      state_d = stall ? WAIT : RUN;
    end
    // A nested if/else-if chain with an explicit hold
    else if (state_q == RUN) begin
      busy = 1'b1;
      if (done) state_d = DONE;
      else if (stall) state_d = WAIT;
      else state_d = state_q;
    end
    // A nested case on other signals
    else if (state_q == WAIT) begin
      case ({stall, done})
        2'b00: state_d = RUN;
        2'b01: state_d = DONE;
        default: state_d = state_q;
      endcase
    end
    // A default target, overridden under nested ifs
    else if (state_q == DONE) begin
      state_d = IDLE;
      if (start) begin
        if (stall) state_d = LOAD;
      end
    end
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

module fsm_oneblock (
    input logic clk,
    input logic rst,
    input logic start,
    input logic done,
    output logic [1:0] count
);
  typedef enum logic [1:0] {
    IDLE = 2'd0,
    RUN = 2'd1,
    DONE = 2'd2
  } state_t;

  state_t state_q;

  // Other statements around the transitions
  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else if (state_q == IDLE) begin
      count <= 2'd0;
      if (start) state_q <= RUN;
    end
    else if (state_q == RUN) begin
      count <= count + 2'd1;
      if (done || count == 2'd3) state_q <= DONE;
    end
    else if (state_q == DONE) state_q <= IDLE;
  end
endmodule

module fsm_localparam (
    input logic clk,
    input logic rst,
    input logic start,
    input logic err
);
  localparam logic [1:0] IDLE = 2'd0;
  localparam logic [1:0] BUSY = 2'd1;
  localparam logic [1:0] FAIL = 2'd2;

  logic [1:0] state_q, state_d;

  always_comb begin
    state_d = state_q;
    if (state_q == IDLE) begin
      if (start) state_d = BUSY;
    end
    else if (state_q == BUSY) begin
      // FAIL has no branch of its own, so only this target makes it a state
      if (err) state_d = FAIL;
      else if (!start) state_d = IDLE;
    end
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

// Ending the chain in else lets V3Const fold it, when line coverage is off,
// into one assignment of nested conditionals, branch bodies included
module fsm_folded (
    input logic clk,
    input logic rst,
    input logic start,
    input logic err
);
  typedef enum logic [1:0] {
    S0 = 2'd0,
    S1 = 2'd1,
    S2 = 2'd2,
    S3 = 2'd3
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    if (state_q == S0) begin
      if (start) begin
        if (err) state_d = S3;
        else state_d = S1;
      end
      else state_d = S0;
    end
    else if (state_q == S1) state_d = S2;
    else if (state_q == S2) state_d = err ? S3 : S0;
    else state_d = S0;
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= S0;
    else state_q <= state_d;
  end
endmodule

// The folded form written directly, with a nested ternary in one branch
module fsm_ternary_chain (
    input logic clk,
    input logic rst,
    input logic start,
    input logic err
);
  typedef enum logic [1:0] {
    S0 = 2'd0,
    S1 = 2'd1,
    S2 = 2'd2,
    S3 = 2'd3
  } state_t;

  state_t state_q, state_d;

  always_comb
    state_d = (state_q == S0) ? (start ? (err ? S3 : S1) : S0)
        : (state_q == S1) ? S2 : (state_q == S2) ? (err ? S3 : S0) : S0;

  always_ff @(posedge clk) begin
    if (rst) state_q <= S0;
    else state_q <= state_d;
  end
endmodule

module fsm_unknown_target_bad (
    input logic clk,
    input logic rst,
    input logic go,
    input logic [1:0] dyn
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    state_d = state_q;
    if (state_q == P) begin
      if (go) state_d = Q;
    end
    // A non-constant target on one path
    else if (state_q == Q) begin
      if (go) state_d = state_t'(dyn);
      else state_d = R;
    end
    else if (state_q == R) state_d = P;
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module fsm_task_bad (
    input logic clk,
    input logic rst,
    input logic go
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2
  } state_t;

  state_t state_q, state_d;

  task automatic pick(output state_t s);
    s = R;
  endtask

  always_comb begin
    state_d = state_q;
    if (state_q == P) begin
      if (go) state_d = Q;
    end
    // A task call, which may write the next-state variable
    else if (state_q == Q) begin
      pick(state_d);
      if (go) state_d = P;
    end
    else if (state_q == R) state_d = P;
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module fsm_part_select_bad (
    input logic clk,
    input logic rst,
    input logic go
);
  localparam logic [1:0] P = 2'd0;
  localparam logic [1:0] Q = 2'd1;
  localparam logic [1:0] R = 2'd2;

  logic [1:0] state_q, state_d;

  always_comb begin
    state_d = state_q;
    if (state_q == P) begin
      if (go) state_d = Q;
    end
    // A write to part of the next-state variable
    else if (state_q == Q) begin
      state_d[1] = 1'b1;
      if (go) state_d = P;
    end
    else if (state_q == R) state_d = P;
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module fsm_no_target_bad (
    input logic clk,
    input logic rst,
    input logic go,
    output logic busy
);
  typedef enum logic {
    P = 1'b0,
    Q = 1'b1
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    state_d = state_q;
    busy = 1'b0;
    if (state_q == P) begin
      if (go) state_d = Q;
    end
    // No constant target: every branch needs one, as before
    else if (state_q == Q) begin
      busy = 1'b1;
      state_d = state_q;
    end
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module t (
    input logic clk
);
  int cyc = 0;
  logic busy;
  logic busy_bad;
  logic [1:0] count;

  // Inputs as functions of the cycle, sampled at the next clock edge
  wire rst = cyc == 0;
  wire start = cyc == 1 || cyc == 8 || cyc == 11 || cyc == 14;
  wire stall = cyc == 4 || cyc == 9 || cyc == 11;
  wire done = cyc == 6 || cyc == 10 || cyc == 13;
  wire err = cyc == 9 || cyc == 10 || cyc == 14;

  fsm_twoproc twoproc_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .stall(stall),
      .done(done),
      .busy(busy)
  );
  fsm_oneblock oneblock_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .done(done),
      .count(count)
  );
  fsm_localparam localparam_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .err(err)
  );
  fsm_folded folded_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .err(err)
  );
  fsm_ternary_chain ternary_chain_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .err(err)
  );
  fsm_unknown_target_bad unknown_target_bad_u (
      .clk(clk),
      .rst(rst),
      .go(start),
      .dyn(2'd2)
  );
  fsm_task_bad task_bad_u (
      .clk(clk),
      .rst(rst),
      .go(start)
  );
  fsm_part_select_bad part_select_bad_u (
      .clk(clk),
      .rst(rst),
      .go(start)
  );
  fsm_no_target_bad no_target_bad_u (
      .clk(clk),
      .rst(rst),
      .go(start),
      .busy(busy_bad)
  );

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 20) begin
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule
