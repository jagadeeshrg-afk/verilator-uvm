// Test DUT for the UVM bus testbench: a word-addressed register file behind a ready/valid
// request interface. A write stores wdata_i at addr_i; a read returns the stored word
// (zero if never written). ready_o drops pseudo-randomly to exercise back-pressure.
module dut (
  input  logic        clk_i,
  input  logic        rst_ni,
  input  logic        valid_i,
  output logic        ready_o,
  input  logic        write_i,
  input  logic [15:0] addr_i,
  input  logic [31:0] wdata_i,
  output logic [31:0] rdata_o
);
  localparam int unsigned Depth = 16384;  // indexed by addr_i[15:2]

  logic [31:0] mem [Depth];
  logic [7:0]  lfsr_q;

  initial begin
    for (int i = 0; i < Depth; i++) mem[i] = '0;
  end

  // Back-pressure generator: 8-bit LFSR, ready roughly three cycles out of four.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      lfsr_q <= 8'h5A;
    end else begin
      lfsr_q <= {lfsr_q[6:0], lfsr_q[7] ^ lfsr_q[5] ^ lfsr_q[4] ^ lfsr_q[3]};
    end
  end

  assign ready_o = rst_ni && (lfsr_q[1:0] != 2'b00);

  always_ff @(posedge clk_i) begin
    if (valid_i && ready_o && write_i) begin
      mem[addr_i[15:2]] <= wdata_i;
    end
  end

  assign rdata_o = mem[addr_i[15:2]];
endmodule
