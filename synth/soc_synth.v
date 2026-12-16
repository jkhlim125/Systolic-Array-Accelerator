`timescale 1ns / 1ps
// Synthesis top for the SoC (S5): 128 KB RAM (firmware, weights and one batch
// of images fit), I/O port on pins, io_rdata from a free-running counter.
module soc_synth #(
    parameter RAM_WORDS = 32768
) (
    input         clk,
    input         rst_n,
    output        io_valid,
    output [3:0]  io_addr,
    output [31:0] io_wdata,
    output        trap
);
    reg [31:0] cycles;
    always @(posedge clk) cycles <= cycles + 32'd1;
    soc #(.RAM_WORDS(RAM_WORDS)) u_soc (
        .clk(clk), .rst_n(rst_n), .io_valid(io_valid), .io_addr(io_addr),
        .io_wdata(io_wdata), .io_rdata(cycles), .trap(trap));
endmodule
