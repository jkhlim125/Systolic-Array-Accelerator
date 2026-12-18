`timescale 1ns / 1ps
// SoC testbench: clock, reset, I/O port. Characters go to stdout; the exit
// write ends the simulation with that code (non-zero -> $fatal). Reading
// io +8 returns the testbench's own cycle count, for checking rdcycle.
module soc_tb;
    parameter RAM_WORDS = 131072;
    parameter MAX_CYCLES = 64'd2000000000;
    reg clk = 0, rst_n = 0;
    reg [63:0] cycles = 0;
`ifdef TRACE_DMA
    reg trace_on = 0; reg [63:0] trace_t0 = 0;
`endif
    wire io_valid, trap;
    wire [3:0] io_addr;
    wire [31:0] io_wdata;

    soc #(.RAM_WORDS(RAM_WORDS)) dut (
        .clk(clk), .rst_n(rst_n), .io_valid(io_valid), .io_addr(io_addr),
        .io_wdata(io_wdata), .io_rdata(cycles[31:0]), .trap(trap));

    always #5 clk = ~clk;
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (io_valid && io_addr == 4'd0) $write("%c", io_wdata[7:0]);
        if (io_valid && io_addr == 4'd4) begin
            $display("EXIT code=%0d cycles=%0d", io_wdata, cycles);
            if (io_wdata != 0) $fatal(1, "firmware exit code %0d", io_wdata);
            $finish;
        end
`ifdef GATE_CORE
        if (trap) $fatal(1, "CPU trap at cycle %0d", cycles);
`else
        if (trap) $fatal(1, "CPU trap at cycle %0d, pc %08x, last mem addr %08x", cycles, dut.core.cpu.reg_pc, dut.core.mem_addr);
`endif
        if (cycles >= MAX_CYCLES) $fatal(1, "cycle limit");
`ifdef TRACE_DMA
        // Per-cycle bus and accelerator signals for 600 cycles from the first
        // array start or DMA go: W <cycle> <cpu_valid> <cpu_accel> <cpu_write>
        // <cpu_instr> <dma_req> <dma_addr> <dstate> <start> <busy> <done>
        if (!trace_on && (dut.core.accel.start || dut.core.accel.dma_go)) begin trace_on <= 1; trace_t0 <= cycles; end
        if ((trace_on || dut.core.accel.start || dut.core.accel.dma_go) && (!trace_on || cycles - trace_t0 < 600))
            $display("W %0d %0d %0d %0d %0d %0d %0h %0d %0d %0d %0d", cycles, dut.core.mem_valid,
                     dut.core.mem_addr[31:28] == 4'h1, dut.core.mem_wstrb != 0, dut.core.mem_instr,
                     dut.core.accel.dma_req, dut.core.accel.dma_addr, dut.core.accel.dstate,
                     dut.core.accel.start, dut.core.accel.busy, dut.core.accel.done);
`endif
`ifdef TRACE_ACCEL
        // One line per array start, for the tile video: X <cycle> <keep_acc>
        if (dut.core.accel.start) $display("X %0d %0d", cycles, dut.core.accel.keep_acc);
`endif
    end
    initial begin
        repeat (10) @(posedge clk);
        rst_n = 1;
    end
endmodule
