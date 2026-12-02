// DESCRIPTION: Verilator: FSM coverage arcs from transitions inside case-item branches
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// Transitions written under if/else, under a nested case, as nested ternaries,
// or after other statements in a case item all become arcs. Items whose
// targets cannot be known (a non-constant target, a write to part of the
// next-state variable, a task call) still get no arcs.

module fsm_twoproc (
    input logic clk,
    input logic rst_n,
    input logic start,
    input logic stop,
    input logic [1:0] cmd,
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
  logic [3:0] cnt_q, cnt_d;

  always_comb begin
    state_d = state_q;
    cnt_d = cnt_q;
    busy = 1'b0;
    case (state_q)
      IDLE: begin
        // Another statement first, then an if with no else
        cnt_d = 4'd0;
        if (start) state_d = LOAD;
      end
      LOAD: begin
        busy = 1'b1;
        // A nested case on another signal
        case (cmd)
          2'd0: state_d = RUN;
          2'd1: begin
            cnt_d = 4'd2;
            state_d = WAIT;
          end
          default: state_d = IDLE;
        endcase
      end
      RUN: begin
        busy = 1'b1;
        // An if/else-if chain with several statements per branch, and a hold
        if (stop) begin
          cnt_d = 4'd0;
          state_d = IDLE;
        end
        else if (cnt_q == 4'd3) begin
          cnt_d = 4'd0;
          state_d = DONE;
        end
        else begin
          cnt_d = cnt_q + 4'd1;
          state_d = state_q;
        end
      end
      WAIT: begin
        // A default target, overridden under nested ifs
        state_d = RUN;
        if (cnt_q != 4'd0) begin
          cnt_d = cnt_q - 4'd1;
          if (stop) state_d = DONE;
          else state_d = WAIT;
        end
      end
      // A nested ternary
      DONE: state_d = start ? LOAD : stop ? DONE : IDLE;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state_q <= IDLE;
      cnt_q <= 4'd0;
    end
    else begin
      state_q <= state_d;
      cnt_q <= cnt_d;
    end
  end
endmodule

module fsm_oneblock (
    input logic clk,
    input logic rst,
    input logic go,
    input logic [1:0] sel,
    output logic [1:0] seen
);
  typedef enum logic [1:0] {
    A = 2'd0,
    B = 2'd1,
    C = 2'd2
  } state_t;

  state_t state;

  always_ff @(posedge clk) begin
    if (rst) begin
      state <= A;
    end
    else begin
      case (state)
        A: begin
          seen <= 2'd0;
          if (go) state <= B;
        end
        B: begin
          seen <= sel;
          if (sel == 2'd1) state <= C;
          else if (sel == 2'd2) state <= A;
        end
        C: begin
          seen <= 2'd3;
          // A ternary whose other leaf holds the state
          state <= go ? A : state;
        end
        default: state <= A;
      endcase
    end
  end
endmodule

module fsm_localparam (
    input logic clk,
    input logic rst,
    input logic go,
    input logic abort,
    output logic flag
);
  localparam logic [1:0] IDLE = 2'd0;
  localparam logic [1:0] BUSY = 2'd1;
  localparam logic [1:0] DONE = 2'd2;
  localparam logic [1:0] FAIL = 2'd3;

  logic [1:0] state_q, state_d;

  always_comb begin
    state_d = state_q;
    flag = 1'b0;
    case (state_q)
      IDLE: begin
        flag = 1'b1;
        if (go) state_d = BUSY;
      end
      BUSY: begin
        // FAIL is only ever a nested target, so it must still be a state
        if (!go) state_d = DONE;
        else if (abort) state_d = FAIL;
      end
      DONE: state_d = IDLE;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= IDLE;
    else state_q <= state_d;
  end
endmodule

module fsm_unknown_targets (
    input logic clk,
    input logic rst,
    input logic go,
    input logic [1:0] dyn
);
  typedef enum logic [1:0] {
    P = 2'd0,
    Q = 2'd1,
    R = 2'd2,
    S = 2'd3
  } state_t;

  state_t state_q, state_d;

  task automatic pick(output state_t s);
    s = R;
  endtask

  always_comb begin
    state_d = state_q;
    case (state_q)
      // Supported, so the FSM is detected; only P->Q and R->S become arcs
      P: if (go) state_d = Q;
      // A non-constant target on one path
      Q: begin
        if (go) state_d = state_t'(dyn);
        else state_d = R;
      end
      R: state_d = S;
      // A task call, which may write the next-state variable
      S: pick(state_d);
      default: state_d = P;
    endcase
  end

  always_ff @(posedge clk) begin
    if (rst) state_q <= P;
    else state_q <= state_d;
  end
endmodule

module fsm_part_select (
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
    case (state_q)
      // Supported, so the FSM is detected; only P->Q and Q->R become arcs
      P: if (go) state_d = Q;
      Q: state_d = R;
      // A write to part of the next-state variable
      R: begin
        state_d[1] = 1'b0;
        if (go) state_d = P;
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
  logic flag;
  logic [1:0] seen;

  // Inputs as functions of the cycle, sampled at the next clock edge
  wire rst_n = cyc != 0;
  wire rst = cyc == 0;
  wire start = cyc == 2 || cyc == 10 || cyc == 14 || cyc == 16;
  wire stop = cyc == 8 || cyc == 13 || cyc == 21;
  wire [1:0] cmd = (cyc == 11 || cyc == 17) ? 2'd1 : cyc == 15 ? 2'd2 : 2'd0;
  wire go = cyc == 2 || cyc == 6 || cyc == 7 || cyc == 12 || cyc == 13;
  wire [1:0] sel = cyc == 4 ? 2'd1 : cyc == 8 ? 2'd2 : 2'd0;

  fsm_twoproc twoproc_u (
      .clk(clk),
      .rst_n(rst_n),
      .start(start),
      .stop(stop),
      .cmd(cmd),
      .busy(busy)
  );
  fsm_oneblock oneblock_u (
      .clk(clk),
      .rst(rst),
      .go(go),
      .sel(sel),
      .seen(seen)
  );
  fsm_localparam localparam_u (
      .clk(clk),
      .rst(rst),
      .go(go),
      .abort(stop),
      .flag(flag)
  );
  fsm_unknown_targets unknown_u (
      .clk(clk),
      .rst(rst),
      .go(go),
      .dyn(2'd3)
  );
  fsm_part_select part_select_u (
      .clk(clk),
      .rst(rst),
      .go(go)
  );

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 24) begin
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end
endmodule
