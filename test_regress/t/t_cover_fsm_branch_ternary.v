// DESCRIPTION: Verilator: FSM coverage arcs from ternaries that branch coverage rewrites
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// With branch coverage, Verilator rewrites a ternary into an if/else that
// sets a temporary, then copies the temporary into the next-state variable.
// Arcs still come from every constant the temporary may hold: nested
// ternaries, ternaries under an if or after other statements, in case items,
// if-chain branches and one-block FSMs. A value written by a nonblocking
// assignment, or a temporary not set on every path, still gives no arc.

module fsm_case (
    input logic clk,
    input logic rst,
    input logic start,
    input logic fast,
    input logic err,
    output logic busy
);
  typedef enum logic [2:0] {
    IDLE = 3'd0,
    LOAD = 3'd1,
    RUN = 3'd2,
    DONE = 3'd3,
    FAIL = 3'd4
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    state_d = state_q;
    busy = 1'b0;
    case (state_q)
      // A nested ternary
      IDLE: state_d = start ? (fast ? RUN : LOAD) : IDLE;
      // A ternary after another statement
      LOAD: begin
        busy = 1'b1;
        state_d = fast ? RUN : LOAD;
      end
      // A ternary under an if
      RUN: if (start) state_d = err ? FAIL : DONE;
      // A ternary of the state register and a constant
      DONE: state_d = start ? state_q : IDLE;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

module fsm_ifchain (
    input logic clk,
    input logic rst,
    input logic start,
    input logic fast,
    input logic err
);
  typedef enum logic [1:0] {
    IDLE = 2'd0,
    RUN = 2'd1,
    DONE = 2'd2,
    FAIL = 2'd3
  } state_t;

  state_t state_q, state_d;

  always_comb begin
    state_d = state_q;
    if (state_q == IDLE) begin
      if (start) state_d = fast ? DONE : RUN;
    end
    else if (state_q == RUN) state_d = err ? FAIL : (fast ? DONE : RUN);
    else if (state_q == DONE) state_d = IDLE;
    else if (state_q == FAIL) begin
      if (!err) state_d = IDLE;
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
    input logic valid,
    input logic last,
    input logic ready,
    input logic [3:0] data_i,
    output logic [3:0] data_o
);
  typedef enum logic [1:0] {
    WAITING = 2'd0,
    COLLECTING = 2'd1,
    SENDING = 2'd2
  } state_t;

  state_t state;

  always_ff @(posedge clk) begin
    if (rst) state <= WAITING;
    else if (state == WAITING) begin
      if (valid) begin
        data_o <= data_i;
        state <= last ? SENDING : COLLECTING;
      end
    end
    else if (state == COLLECTING) begin
      if (valid && last) state <= SENDING;
    end
    else if (state == SENDING) begin
      if (ready) state <= WAITING;
    end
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
    case (state_q)
      IDLE: if (start) state_d = BUSY;
      // FAIL has no item of its own, so only this ternary makes it a state
      BUSY: if (!start) state_d = err ? FAIL : IDLE;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

module fsm_user_temp (
    input logic clk,
    input logic rst,
    input logic go
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2
  } state_t;

  state_t state_q, state_d, next;

  always_comb begin
    state_d = state_q;
    next = state_q;
    case (state_q)
      // A next value worked out first, then copied
      P: begin
        next = go ? Q : R;
        state_d = next;
      end
      Q: state_d = R;
      R: state_d = P;
      default: state_d = P;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module fsm_nba_temp_bad (
    input logic clk,
    input logic rst
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2
  } state_t;

  state_t state, next;

  always_ff @(posedge clk) begin
    if (rst) begin
      state <= P;
      next <= P;
    end
    else begin
      case (state)
        P: state <= Q;
        // 'next' still holds its old value here, so this item gets no arc
        Q: begin
          next <= R;
          state <= next;
        end
        default: state <= P;
      endcase
    end
  end
endmodule

module fsm_partial_temp_bad (
    input logic clk,
    input logic rst,
    input logic go
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2
  } state_t;

  state_t state_q, state_d, next;

  always_comb begin
    state_d = state_q;
    next = state_q;
    case (state_q)
      P: state_d = Q;
      // 'next' is not set on every path through this item, so this item
      // gets no arc
      Q: begin
        if (go) next = R;
        state_d = next;
      end
      default: state_d = P;
    endcase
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
  logic [3:0] data_o;

  // Inputs as functions of the cycle, sampled at the next clock edge
  wire rst = cyc == 0;
  wire start = cyc == 1 || cyc == 5 || cyc == 9 || cyc == 11 || cyc == 12;
  wire fast = cyc == 5 || cyc == 11;
  wire err = cyc == 3 || cyc == 12 || cyc == 13;
  wire go = cyc == 3;
  wire valid = cyc == 1 || cyc == 2 || cyc == 6;
  wire last = cyc == 2 || cyc == 6;
  wire ready = cyc == 4 || cyc == 8;

  fsm_case case_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .fast(fast),
      .err(err),
      .busy(busy)
  );
  fsm_ifchain ifchain_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .fast(fast),
      .err(err)
  );
  fsm_oneblock oneblock_u (
      .clk(clk),
      .rst(rst),
      .valid(valid),
      .last(last),
      .ready(ready),
      .data_i(cyc[3:0]),
      .data_o(data_o)
  );
  fsm_localparam localparam_u (
      .clk(clk),
      .rst(rst),
      .start(start),
      .err(err)
  );
  fsm_user_temp user_temp_u (
      .clk(clk),
      .rst(rst),
      .go(go)
  );
  fsm_nba_temp_bad nba_temp_bad_u (
      .clk(clk),
      .rst(rst)
  );
  fsm_partial_temp_bad partial_temp_bad_u (
      .clk(clk),
      .rst(rst),
      .go(go)
  );

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 16) begin
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule
