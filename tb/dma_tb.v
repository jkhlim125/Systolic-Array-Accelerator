`timescale 1ns / 1ps
// DMA job test for soc/accel_mmio.v: random RAM contents, random word-aligned
// A/B addresses (regions may overlap), random strides (multiples of 4),
// A_ROWS 1..N and KTILES 1..KMAX. The expected tile is computed here from the
// same RAM bytes. Ends with $fatal on any mismatch.
module dma_tb;
    parameter JOBS = 300, KMAX = 60, RAM_WORDS = 65536, SEED = 5;
    localparam N = 4;
    reg clk = 0, rst_n = 0;
    reg sel = 0, we = 0;
    reg [9:0] addr = 0;
    reg [31:0] wdata = 0;
    wire [31:0] rdata;
    wire dma_req;
    wire [31:0] dma_addr;
    reg [31:0] dma_rdata;
    reg [31:0] ram [0:RAM_WORDS-1];
    integer seed = SEED, j, t, i, k, c, errors = 0, cycles_total = 0, t0;
    integer a_addr, a_stride, a_rows, b_addr, b_stride, kt;
    integer exp_c [0:N*N-1];

    accel_mmio #(.ARRAY_SIZE(N), .DATA_WIDTH(8), .ACC_WIDTH(32)) dut (
        .clk(clk), .rst_n(rst_n), .sel(sel), .we(we), .addr(addr), .wdata(wdata), .rdata(rdata),
        .dma_req(dma_req), .dma_addr(dma_addr), .dma_rdata(dma_rdata));

    always #5 clk = ~clk;
    always @(posedge clk) if (dma_req) dma_rdata <= ram[dma_addr[17:2]];
    always @(posedge clk) if (dma_req && dma_addr[1:0] != 0) $fatal(1, "unaligned DMA address");
    always @(posedge clk) if (dma_req && dma_addr >= 4*RAM_WORDS) $fatal(1, "DMA address out of test RAM");

    function integer sbyte(input integer byte_addr);
        reg [31:0] w;
        begin
            w = ram[byte_addr >> 2];
            sbyte = $signed(w[(byte_addr & 3)*8 +: 8]);
        end
    endfunction

    task wr(input [9:0] a, input [31:0] d);
        begin @(negedge clk); sel = 1; we = 1; addr = a; wdata = d; @(negedge clk); sel = 0; we = 0; end
    endtask

    initial begin
        for (i = 0; i < RAM_WORDS; i = i + 1) ram[i] = $random(seed);
        #22 rst_n = 1;
        for (j = 0; j < JOBS; j = j + 1) begin
            kt       = 1 + ({$random(seed)} % KMAX);
            a_rows   = 1 + ({$random(seed)} % N);
            a_stride = 4 * ({$random(seed)} % 256);                // 0 allowed: rows repeat
            b_stride = 4 * (1 + {$random(seed)} % 64);
            a_addr   = 4 * ({$random(seed)} % 4096);
            b_addr   = (j % 3 == 0) ? a_addr + 4 * ({$random(seed)} % 16)   // overlap with A
                                    : 4 * (4096 + {$random(seed)} % 4096);
            if (j == 0) begin kt = 196; a_rows = 4; a_stride = 784; b_stride = 64; end  // MNIST layer-1 shape
            for (c = 0; c < N*N; c = c + 1) begin
                exp_c[c] = 0;
                if (c / N < a_rows)
                    for (t = 0; t < kt; t = t + 1)
                        for (k = 0; k < N; k = k + 1)
                            exp_c[c] = exp_c[c] + sbyte(a_addr + (c / N) * a_stride + 4*t + k)
                                                  * sbyte(b_addr + (N*t + k) * b_stride + (c % N));
            end
            wr(10'h204, a_addr); wr(10'h208, a_stride); wr(10'h20c, a_rows);
            wr(10'h210, b_addr); wr(10'h214, b_stride); wr(10'h218, kt);
            wr(10'h21c, 1);
            t0 = $time;
            // Status must read busy on the first cycle after the write (no gap
            // a fast CPU could fall into).
            sel = 1; addr = 10'h200; #1;
            if (!rdata[2]) begin
                if (errors < 10) $display("[RACE] job %0d: dma_busy low right after the DMA start write", j);
                errors = errors + 1;
            end
            @(negedge clk); sel = 1; addr = 10'h200;
            while (rdata[2]) @(negedge clk);
            cycles_total = cycles_total + ($time - t0) / 10;
            for (c = 0; c < N*N; c = c + 1) begin
                addr = 10'h300 + 4*c; #1;
                if ($signed(rdata) !== exp_c[c]) begin
                    if (errors < 10) $display("[MISMATCH] job %0d (kt=%0d rows=%0d) C[%0d]: expected %0d, got %0d",
                                              j, kt, a_rows, c, exp_c[c], $signed(rdata));
                    errors = errors + 1;
                end
            end
            sel = 0;
            // CPU-fed start right after a finished run: done must clear at once.
            if (j % 10 == 0) begin
                wr(10'h200, 1);
                sel = 1; addr = 10'h200; #1;
                if (rdata[1] || !rdata[0]) begin
                    if (errors < 10) $display("[RACE] job %0d: status %b right after a start write (want busy, not done)", j, rdata[2:0]);
                    errors = errors + 1;
                end
                @(negedge clk);
                while (!rdata[1]) @(negedge clk);
                sel = 0;
            end
        end
        $display("SUMMARY dma jobs=%0d errors=%0d cycles=%0d", JOBS, errors, cycles_total);
        if (errors != 0) $fatal(1, "[FAIL] DMA test");
        $display("[PASS] DMA test");
        $finish;
    end
endmodule
