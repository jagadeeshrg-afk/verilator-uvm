// DESCRIPTION: Verilator: FSM coverage active-low reset two-process test
//
// This file ONLY is placed under the Creative Commons Public Domain.
// SPDX-FileCopyrightText: 2026 Wilson Snyder
// SPDX-License-Identifier: CC0-1.0

// Two-process FSM whose register process uses an active-low reset
// ('if (!rst_n)') and also updates a second register. Verilator canonicalizes
// that guard to 'if (rst_n) <commit> else <reset>', which the FSM extractor
// used to reject. The reset is asserted again while the FSM is in RUN, so the
// RUN->IDLE reset arc must be counted once; with the reset polarity inverted,
// normal clocks would be counted as reset arcs instead.

module fsm_active_low (
    input logic clk,
    input logic rst_n,
    input logic start
);
  typedef enum logic [1:0] {
    IDLE = 2'd0,
    RUN = 2'd1,
    DONE = 2'd2
  } state_t;

  state_t state_q, state_d;
  logic [7:0] timer_q, timer_d;

  always_comb begin
    state_d = state_q;
    timer_d = timer_q;
    case (state_q)
      IDLE: begin
        state_d = start ? RUN : IDLE;
        timer_d = 8'd2;
      end
      RUN: begin
        state_d = (timer_q == 8'd0) ? DONE : RUN;
        timer_d = timer_q - 8'd1;
      end
      DONE: state_d = IDLE;
      default: state_d = IDLE;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state_q <= IDLE;
      timer_q <= 8'd0;
    end
    else begin
      state_q <= state_d;
      timer_q <= timer_d;
    end
  end
endmodule

module t (
    input logic clk
);
  logic rst_n;
  logic start;
  integer cyc;

  fsm_active_low dut (
      .clk(clk),
      .rst_n(rst_n),
      .start(start)
  );

  initial begin
    rst_n = 1'b0;
    start = 1'b0;
    cyc = 0;
  end

  always @(posedge clk) begin
    cyc <= cyc + 1;
    if (cyc == 1) rst_n <= 1'b1;  // release reset
    if (cyc == 2) start <= 1'b1;  // IDLE -> RUN
    if (cyc == 3) start <= 1'b0;  // RUN counts down, then DONE -> IDLE
    if (cyc == 9) start <= 1'b1;  // IDLE -> RUN again
    if (cyc == 10) start <= 1'b0;
    if (cyc == 11) rst_n <= 1'b0;  // reset while in RUN: RUN -> IDLE reset arc
    if (cyc == 12) rst_n <= 1'b1;
    if (cyc == 16) begin
      $write("*-* All Finished *-*\n");
      $finish;
    end
  end

endmodule
