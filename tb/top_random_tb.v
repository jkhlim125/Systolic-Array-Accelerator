`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Self-checking regression testbench for the top-level accelerator.
// - Reads A, B and expected C from hex files written by ref/gen_vectors.py.
// - Runs every case through start/done, compares all N*N outputs bit-exactly.
// - Varies the idle gap between runs (0-3 cycles) and resets once in the
//   middle of a run, then checks the next run is still correct.
// - Checks the run length against the closed form 3N+1 busy cycles.
// - Ends with $fatal (non-zero exit code) on any mismatch or timeout.
//
// Plusargs: +a=<a.hex> +b=<b.hex> +c=<c.hex>
// Parameters (set with iverilog -P): ARRAY_SIZE, DATA_WIDTH, ACC_WIDTH, NUM_CASES
// -----------------------------------------------------------------------------
module top_random_tb;

    parameter ARRAY_SIZE = 4;
    parameter DATA_WIDTH = 8;
    parameter ACC_WIDTH  = 24;
    parameter NUM_CASES  = 1;

    localparam N2 = ARRAY_SIZE * ARRAY_SIZE;
    localparam integer EXPECTED_BUSY = 3 * ARRAY_SIZE + 1;
    localparam integer TIMEOUT = 10 * ARRAY_SIZE + 20;

    reg clk;
    reg rst_n;
    reg start;
    reg [N2*DATA_WIDTH-1:0] a_matrix_flat;
    reg [N2*DATA_WIDTH-1:0] b_matrix_flat;

    wire busy;
    wire done;
    wire c_valid;
    wire [N2*ACC_WIDTH-1:0] c_matrix_flat;
    wire [15:0] dbg_cycle;

    reg [DATA_WIDTH-1:0] a_mem [0:NUM_CASES*N2-1];
    reg [DATA_WIDTH-1:0] b_mem [0:NUM_CASES*N2-1];
    reg [ACC_WIDTH-1:0]  c_mem [0:NUM_CASES*N2-1];

    reg [8*512-1:0] a_file;
    reg [8*512-1:0] b_file;
    reg [8*512-1:0] c_file;

    integer cycle_count;
    integer errors;
    integer bad_cases;
    integer runs;
    integer latency_errors;
    integer start_cycle;
    integer observed_start_to_done;
    integer first_start_to_done;
    integer case_idx;
    integer gap;
    integer k;

`ifdef GATE
    // Post-synthesis netlist of synth/core_synth.v (functional ports only).
    core_synth dut (
        .clk(clk),
        .rst_n(rst_n),
        .start(start),
        .a_matrix_flat(a_matrix_flat),
        .b_matrix_flat(b_matrix_flat),
        .busy(busy),
        .done(done),
        .c_valid(c_valid),
        .c_matrix_flat(c_matrix_flat)
    );
    // dbg_cycle is not visible in the netlist: count busy cycles here instead.
    reg [15:0] busy_count;
    always @(posedge clk) begin
        if (start) busy_count <= 16'd0;
        else if (busy) busy_count <= busy_count + 16'd1;
    end
    assign dbg_cycle = busy_count;
`else
    top #(
        .ARRAY_SIZE(ARRAY_SIZE),
        .DATA_WIDTH(DATA_WIDTH),
        .ACC_WIDTH(ACC_WIDTH)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .start(start),
        .keep_acc(1'b0),
        .a_matrix_flat(a_matrix_flat),
        .b_matrix_flat(b_matrix_flat),
        .busy(busy),
        .done(done),
        .c_valid(c_valid),
        .c_matrix_flat(c_matrix_flat),
        .dbg_state(),
        .dbg_cycle(dbg_cycle),
        .dbg_stream_cycle(),
        .dbg_a_row_data_flat(),
        .dbg_a_row_valid(),
        .dbg_b_col_data_flat(),
        .dbg_b_col_valid(),
        .dbg_pe_psum_flat(),
        .dbg_pe_mac_fire_flat(),
        .dbg_c_valid()
    );

`endif

    initial begin
        clk = 1'b0;
        forever #5 clk = ~clk;
    end

    always @(posedge clk) cycle_count <= cycle_count + 1;

    task load_case;
        input integer idx;
        integer e;
        begin
            for (e = 0; e < N2; e = e + 1) begin
                a_matrix_flat[e*DATA_WIDTH +: DATA_WIDTH] = a_mem[idx*N2 + e];
                b_matrix_flat[e*DATA_WIDTH +: DATA_WIDTH] = b_mem[idx*N2 + e];
            end
        end
    endtask

    // Wait until the controller is back in IDLE (not busy, not done).
    task wait_idle;
        integer w;
        begin
            w = 0;
            while ((busy !== 1'b0 || done !== 1'b0) && w < TIMEOUT) begin
                @(negedge clk);
                w = w + 1;
            end
            if (busy !== 1'b0 || done !== 1'b0) begin
                $fatal(1, "[FAIL] controller did not return to IDLE");
            end
        end
    endtask

    task pulse_start;
        begin
            @(negedge clk);
            start = 1'b1;
            start_cycle = cycle_count;
            @(negedge clk);
            start = 1'b0;
        end
    endtask

    task wait_done;
        integer w;
        begin
            w = 0;
            while (done !== 1'b1 && w < TIMEOUT) begin
                @(negedge clk);
                w = w + 1;
            end
            if (done !== 1'b1) begin
                $fatal(1, "[FAIL] timeout waiting for done (case %0d)", case_idx);
            end
        end
    endtask

    task check_case;
        input integer idx;
        integer e;
        integer case_errors;
        begin
            case_errors = 0;
            for (e = 0; e < N2; e = e + 1) begin
                if (c_matrix_flat[e*ACC_WIDTH +: ACC_WIDTH] !== c_mem[idx*N2 + e]) begin
                    if (errors < 10) begin
                        $display("[MISMATCH] case %0d C[%0d][%0d]: expected %0d, got %0d",
                                 idx, e / ARRAY_SIZE, e % ARRAY_SIZE,
                                 $signed(c_mem[idx*N2 + e]),
                                 $signed(c_matrix_flat[e*ACC_WIDTH +: ACC_WIDTH]));
                    end
                    errors = errors + 1;
                    case_errors = case_errors + 1;
                end
            end
            if (case_errors != 0) bad_cases = bad_cases + 1;
        end
    endtask

    task run_case;
        input integer idx;
        begin
            case_idx = idx;
            load_case(idx);
            pulse_start();
            wait_done();
            observed_start_to_done = cycle_count - start_cycle;
            if (runs == 0) first_start_to_done = observed_start_to_done;
            if (dbg_cycle != EXPECTED_BUSY ||
                observed_start_to_done != first_start_to_done) begin
                if (latency_errors < 5) begin
                    $display("[LATENCY] case %0d: busy=%0d (expected %0d), start_to_done=%0d (first run %0d)",
                             idx, dbg_cycle, EXPECTED_BUSY, observed_start_to_done, first_start_to_done);
                end
                latency_errors = latency_errors + 1;
            end
            check_case(idx);
            runs = runs + 1;
        end
    endtask

    initial begin
        if (!$value$plusargs("a=%s", a_file) ||
            !$value$plusargs("b=%s", b_file) ||
            !$value$plusargs("c=%s", c_file)) begin
            $fatal(1, "[FAIL] missing +a= +b= +c= plusargs");
        end
        $readmemh(a_file, a_mem);
        $readmemh(b_file, b_mem);
        $readmemh(c_file, c_mem);

        cycle_count = 0;
        errors = 0;
        bad_cases = 0;
        runs = 0;
        latency_errors = 0;
        first_start_to_done = 0;
        start = 1'b0;
        a_matrix_flat = 0;
        b_matrix_flat = 0;
        rst_n = 1'b0;
        #22;
        rst_n = 1'b1;

        for (k = 0; k < NUM_CASES; k = k + 1) begin
            wait_idle();
            gap = k % 4;                       // 0-3 idle cycles between runs
            repeat (gap) @(negedge clk);
            run_case(k);
        end

        // Reset in the middle of a run, then check the next run is clean.
        wait_idle();
        load_case(0);
        pulse_start();
        repeat (ARRAY_SIZE) @(negedge clk);    // inside STREAM/DRAIN
        rst_n = 1'b0;
        @(negedge clk);
        rst_n = 1'b1;
        wait_idle();
        run_case(NUM_CASES - 1);

        $display("SUMMARY n=%0d dw=%0d acc=%0d runs=%0d bad_cases=%0d element_errors=%0d latency_errors=%0d busy_cycles=%0d start_to_done=%0d",
                 ARRAY_SIZE, DATA_WIDTH, ACC_WIDTH, runs, bad_cases, errors, latency_errors,
                 EXPECTED_BUSY, first_start_to_done);

        if (errors != 0 || latency_errors != 0) begin
            $fatal(1, "[FAIL] %0d mismatching elements, %0d latency errors", errors, latency_errors);
        end
        $display("[PASS] all %0d runs match the reference", runs);
        $finish;
    end

endmodule
