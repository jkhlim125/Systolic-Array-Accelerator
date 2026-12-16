`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Per-cycle trace of one run, for the wavefront video (scripts/make_videos.py).
// Reads case CASE from the hex files of ref/gen_vectors.py, runs it, and writes
// one line per cycle from start to done:
//   cycle state a_valid b_valid mac_fire psum[0] ... psum[N*N-1]
// (valid and fire masks in hex, bit i = row i / column i / PE i; psums signed).
// Checks the final C against the expected values and ends with $fatal on a
// mismatch, so a video is only made from a correct run.
//
// Plusargs: +a=<a.hex> +b=<b.hex> +c=<c.hex> +out=<trace.txt>
// -----------------------------------------------------------------------------
module trace_tb;
    parameter ARRAY_SIZE = 8;
    parameter DATA_WIDTH = 8;
    parameter ACC_WIDTH  = 24;
    parameter NUM_CASES  = 1;
    parameter CASE       = 0;
    localparam N2 = ARRAY_SIZE * ARRAY_SIZE;

    reg clk = 0, rst_n = 0, start = 0;
    reg [N2*DATA_WIDTH-1:0] a_flat, b_flat;
    wire busy, done, c_valid;
    wire [N2*ACC_WIDTH-1:0] c_flat, psum_flat;
    wire [N2-1:0] fire;
    wire [ARRAY_SIZE-1:0] a_v, b_v;
    wire [2:0] state;

    reg [DATA_WIDTH-1:0] a_mem [0:NUM_CASES*N2-1];
    reg [DATA_WIDTH-1:0] b_mem [0:NUM_CASES*N2-1];
    reg [ACC_WIDTH-1:0]  c_mem [0:NUM_CASES*N2-1];
    reg [8*512-1:0] fa, fb, fc, fo;
    integer fd, i, cyc, errors;

    top #(.ARRAY_SIZE(ARRAY_SIZE), .DATA_WIDTH(DATA_WIDTH), .ACC_WIDTH(ACC_WIDTH)) dut (
        .clk(clk), .rst_n(rst_n), .start(start), .keep_acc(1'b0),
        .a_matrix_flat(a_flat), .b_matrix_flat(b_flat),
        .busy(busy), .done(done), .c_valid(c_valid), .c_matrix_flat(c_flat),
        .dbg_state(state), .dbg_cycle(), .dbg_stream_cycle(),
        .dbg_a_row_data_flat(), .dbg_a_row_valid(a_v),
        .dbg_b_col_data_flat(), .dbg_b_col_valid(b_v),
        .dbg_pe_psum_flat(psum_flat), .dbg_pe_mac_fire_flat(fire), .dbg_c_valid()
    );

    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("a=%s", fa) || !$value$plusargs("b=%s", fb) ||
            !$value$plusargs("c=%s", fc) || !$value$plusargs("out=%s", fo))
            $fatal(1, "need +a +b +c +out");
        $readmemh(fa, a_mem); $readmemh(fb, b_mem); $readmemh(fc, c_mem);
        for (i = 0; i < N2; i = i + 1) begin
            a_flat[i*DATA_WIDTH +: DATA_WIDTH] = a_mem[CASE*N2 + i];
            b_flat[i*DATA_WIDTH +: DATA_WIDTH] = b_mem[CASE*N2 + i];
        end
        fd = $fopen(fo, "w");
        #22 rst_n = 1;
        @(negedge clk); start = 1; @(negedge clk); start = 0;
        cyc = 0;
        while (!done && cyc < 20 * ARRAY_SIZE) begin
            $fwrite(fd, "%0d %0d %h %h %h", cyc, state, a_v, b_v, fire);
            for (i = 0; i < N2; i = i + 1)
                $fwrite(fd, " %0d", $signed(psum_flat[i*ACC_WIDTH +: ACC_WIDTH]));
            $fwrite(fd, "\n");
            @(negedge clk); cyc = cyc + 1;
        end
        $fclose(fd);
        if (!done) $fatal(1, "timeout");
        errors = 0;
        for (i = 0; i < N2; i = i + 1)
            if (c_flat[i*ACC_WIDTH +: ACC_WIDTH] !== c_mem[CASE*N2 + i]) errors = errors + 1;
        if (errors) $fatal(1, "trace run: %0d of %0d outputs differ", errors, N2);
        $display("[PASS] trace N=%0d case %0d: %0d cycles, C matches", ARRAY_SIZE, CASE, cyc);
        $finish;
    end
endmodule
