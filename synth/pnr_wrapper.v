`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Pin wrapper for place and route (Fmax measurement only).
// The core has thousands of input and output bits, far more than any package
// has pins. A and B are shifted in one bit per cycle on two pins; C is loaded
// into a shift register when c_valid fires and shifted out on one pin. Every
// core input and output bit is therefore observable, so place and route keeps
// the whole core. Wrapper paths are one flip-flop or one 2:1 mux deep, so they
// should not set Fmax; resource counts come from synth/core_synth.v instead.
// -----------------------------------------------------------------------------
module pnr_wrapper #(
    parameter ARRAY_SIZE = 4,
    parameter DATA_WIDTH = 8,
    parameter ACC_WIDTH  = 26
) (
    input  clk,
    input  rst_n,
    input  start,
    input  shift_in_en,
    input  shift_out_en,
    input  sin_a,
    input  sin_b,
    output sout,
    output busy,
    output done
);

    localparam IN_W  = ARRAY_SIZE * ARRAY_SIZE * DATA_WIDTH;
    localparam OUT_W = ARRAY_SIZE * ARRAY_SIZE * ACC_WIDTH;

    reg  [IN_W-1:0]  a_sr;
    reg  [IN_W-1:0]  b_sr;
    reg  [OUT_W-1:0] c_sr;
    reg              start_q;
    wire [OUT_W-1:0] c_flat;
    wire             c_valid;

    always @(posedge clk) begin
        if (shift_in_en) begin
            a_sr <= {a_sr[IN_W-2:0], sin_a};
            b_sr <= {b_sr[IN_W-2:0], sin_b};
        end
        start_q <= start;
    end

    always @(posedge clk) begin
        if (c_valid) begin
            c_sr <= c_flat;
        end else if (shift_out_en) begin
            c_sr <= {c_sr[OUT_W-2:0], 1'b0};
        end
    end

    assign sout = c_sr[OUT_W-1];

    core_synth #(
        .ARRAY_SIZE(ARRAY_SIZE),
        .DATA_WIDTH(DATA_WIDTH),
        .ACC_WIDTH(ACC_WIDTH)
    ) u_core (
        .clk(clk),
        .rst_n(rst_n),
        .start(start_q),
        .a_matrix_flat(a_sr),
        .b_matrix_flat(b_sr),
        .busy(busy),
        .done(done),
        .c_valid(c_valid),
        .c_matrix_flat(c_flat)
    );

endmodule
