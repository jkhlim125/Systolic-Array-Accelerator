`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Synthesis view of the accelerator core for resource counts.
// Exposes only the functional ports of top (start, A, B, busy, done, c_valid,
// C) so debug-only outputs do not keep extra logic alive. All functional
// inputs and outputs stay ports, so the synthesis tool cannot remove logic.
// -----------------------------------------------------------------------------
module core_synth #(
    parameter ARRAY_SIZE = 4,
    parameter DATA_WIDTH = 8,
    parameter ACC_WIDTH  = 26
) (
    input clk,
    input rst_n,
    input start,
    input [ARRAY_SIZE*ARRAY_SIZE*DATA_WIDTH-1:0] a_matrix_flat,
    input [ARRAY_SIZE*ARRAY_SIZE*DATA_WIDTH-1:0] b_matrix_flat,
    output busy,
    output done,
    output c_valid,
    output [ARRAY_SIZE*ARRAY_SIZE*ACC_WIDTH-1:0] c_matrix_flat
);

    top #(
        .ARRAY_SIZE(ARRAY_SIZE),
        .DATA_WIDTH(DATA_WIDTH),
        .ACC_WIDTH(ACC_WIDTH)
    ) u_top (
        .clk(clk),
        .rst_n(rst_n),
        .start(start),
        .keep_acc(1'b0),   // S1 measured the clear-every-run core
        .a_matrix_flat(a_matrix_flat),
        .b_matrix_flat(b_matrix_flat),
        .busy(busy),
        .done(done),
        .c_valid(c_valid),
        .c_matrix_flat(c_matrix_flat),
        .dbg_state(),
        .dbg_cycle(),
        .dbg_stream_cycle(),
        .dbg_a_row_data_flat(),
        .dbg_a_row_valid(),
        .dbg_b_col_data_flat(),
        .dbg_b_col_valid(),
        .dbg_pe_psum_flat(),
        .dbg_pe_mac_fire_flat(),
        .dbg_c_valid()
    );

endmodule
