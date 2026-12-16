`timescale 1ns / 1ps
// Accumulate-in-place test: each test runs T K-tiles back to back, the first
// with keep_acc=0 and the rest with keep_acc=1, then compares C with the sum.
// Vectors from ref/gen_accum.py. Ends with $fatal on any mismatch.
module accum_tb;
    parameter ARRAY_SIZE = 4, DATA_WIDTH = 8, ACC_WIDTH = 32;
    parameter NUM_TESTS = 1, NUM_TILES = 1;
    localparam N2 = ARRAY_SIZE * ARRAY_SIZE;
    reg clk = 0, rst_n = 0, start = 0, keep_acc = 0;
    reg [N2*DATA_WIDTH-1:0] a_flat, b_flat;
    wire busy, done, c_valid;
    wire [N2*ACC_WIDTH-1:0] c_flat;
    reg [DATA_WIDTH-1:0] a_mem [0:NUM_TILES*N2-1];
    reg [DATA_WIDTH-1:0] b_mem [0:NUM_TILES*N2-1];
    reg [ACC_WIDTH-1:0]  c_mem [0:NUM_TESTS*N2-1];
    reg [15:0]           t_mem [0:NUM_TESTS-1];
    reg [8*512-1:0] dir;
    integer t, k, e, tile, errors = 0;

    top #(.ARRAY_SIZE(ARRAY_SIZE), .DATA_WIDTH(DATA_WIDTH), .ACC_WIDTH(ACC_WIDTH)) dut (
        .clk(clk), .rst_n(rst_n), .start(start), .keep_acc(keep_acc),
        .a_matrix_flat(a_flat), .b_matrix_flat(b_flat),
        .busy(busy), .done(done), .c_valid(c_valid), .c_matrix_flat(c_flat),
        .dbg_state(), .dbg_cycle(), .dbg_stream_cycle(), .dbg_a_row_data_flat(),
        .dbg_a_row_valid(), .dbg_b_col_data_flat(), .dbg_b_col_valid(),
        .dbg_pe_psum_flat(), .dbg_pe_mac_fire_flat(), .dbg_c_valid());

    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("dir=%s", dir)) $fatal(1, "missing +dir=");
        $readmemh({dir, "/a.hex"}, a_mem); $readmemh({dir, "/b.hex"}, b_mem);
        $readmemh({dir, "/c.hex"}, c_mem); $readmemh({dir, "/t.hex"}, t_mem);
        #22 rst_n = 1;
        tile = 0;
        for (t = 0; t < NUM_TESTS; t = t + 1) begin
            for (k = 0; k < t_mem[t]; k = k + 1) begin
                for (e = 0; e < N2; e = e + 1) begin
                    a_flat[e*DATA_WIDTH +: DATA_WIDTH] = a_mem[tile*N2 + e];
                    b_flat[e*DATA_WIDTH +: DATA_WIDTH] = b_mem[tile*N2 + e];
                end
                @(negedge clk); start = 1; keep_acc = (k != 0);
                @(negedge clk); start = 0; keep_acc = 0;
                while (done !== 1'b1) @(negedge clk);
                @(negedge clk);
                tile = tile + 1;
            end
            for (e = 0; e < N2; e = e + 1)
                if (c_flat[e*ACC_WIDTH +: ACC_WIDTH] !== c_mem[t*N2 + e]) begin
                    if (errors < 10) $display("[MISMATCH] test %0d (T=%0d) C[%0d]: expected %0d, got %0d",
                        t, t_mem[t], e, $signed(c_mem[t*N2 + e]), $signed(c_flat[e*ACC_WIDTH +: ACC_WIDTH]));
                    errors = errors + 1;
                end
        end
        $display("SUMMARY accum n=%0d acc=%0d tests=%0d tiles=%0d errors=%0d", ARRAY_SIZE, ACC_WIDTH, NUM_TESTS, tile, errors);
        if (errors != 0) $fatal(1, "[FAIL] accumulate test");
        $display("[PASS] accumulate test");
        $finish;
    end
endmodule
