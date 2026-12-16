`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Minimal SoC: PicoRV32 (RV32IM, fast multiplier, cycle counter) + on-chip RAM
// + systolic-array accelerator + a simulation I/O port.
//   0x0000_0000  RAM (RAM_WORDS 32-bit words, initialised from +mem=<hex>)
//   0x1000_0000  accelerator registers (soc/accel_mmio.v); its DMA reads RAM
//                through a second read port (true dual-port block RAM on FPGA)
//   0x2000_0000  I/O: +0 putchar, +4 exit (value = code), +8 cycle count read
//
// soc = soc_core (CPU, accelerator, bus) + soc_ram. The split lets the
// synthesized core be simulated with the behavioural RAM (S5 netlist check).
// -----------------------------------------------------------------------------
module soc #(
    parameter RAM_WORDS  = 131072,   // 512 KB
    parameter ARRAY_SIZE = 4,
    parameter DATA_WIDTH = 8,
    parameter ACC_WIDTH  = 32
) (
    input             clk,
    input             rst_n,
    output            io_valid,      // one-cycle strobe for an I/O write
    output     [3:0]  io_addr,
    output     [31:0] io_wdata,
    input      [31:0] io_rdata,
    output            trap
);
    localparam AW = $clog2(RAM_WORDS);
    wire          ram_en, dma_req;
    wire [3:0]    ram_wstrb;
    wire [AW-1:0] ram_word, dma_word;
    wire [31:0]   ram_wdata, ram_rdata, dma_rdata;

`ifdef GATE_CORE
    soc_core core (   // synthesized netlist: parameters are already fixed
`else
    soc_core #(.RAM_WORDS(RAM_WORDS), .ARRAY_SIZE(ARRAY_SIZE), .DATA_WIDTH(DATA_WIDTH),
               .ACC_WIDTH(ACC_WIDTH)) core (
`endif
        .clk(clk), .rst_n(rst_n), .io_valid(io_valid), .io_addr(io_addr), .io_wdata(io_wdata),
        .io_rdata(io_rdata), .trap(trap),
        .ram_en(ram_en), .ram_wstrb(ram_wstrb), .ram_word(ram_word), .ram_wdata(ram_wdata),
        .ram_rdata(ram_rdata), .dma_req(dma_req), .dma_word(dma_word), .dma_rdata(dma_rdata));

    soc_ram #(.RAM_WORDS(RAM_WORDS)) ram (
        .clk(clk), .en(ram_en), .wstrb(ram_wstrb), .word(ram_word), .wdata(ram_wdata),
        .rdata(ram_rdata), .dma_req(dma_req), .dma_word(dma_word), .dma_rdata(dma_rdata));
endmodule

// Dual-port RAM: port A read/write with byte enables (CPU), port B read (DMA).
// Both ports have one cycle of read latency.
module soc_ram #(
    parameter RAM_WORDS = 131072
) (
    input                          clk,
    input                          en,
    input      [3:0]               wstrb,
    input      [$clog2(RAM_WORDS)-1:0] word,
    input      [31:0]              wdata,
    output reg [31:0]              rdata,
    input                          dma_req,
    input      [$clog2(RAM_WORDS)-1:0] dma_word,
    output reg [31:0]              dma_rdata
);
    reg [31:0] mem [0:RAM_WORDS-1];
    always @(posedge clk) begin
        if (en) begin
            rdata <= mem[word];
            if (wstrb[0]) mem[word][ 7: 0] <= wdata[ 7: 0];
            if (wstrb[1]) mem[word][15: 8] <= wdata[15: 8];
            if (wstrb[2]) mem[word][23:16] <= wdata[23:16];
            if (wstrb[3]) mem[word][31:24] <= wdata[31:24];
        end
    end
    always @(posedge clk)
        if (dma_req) dma_rdata <= mem[dma_word];
`ifndef SYNTHESIS
    initial begin : load
        reg [8*512-1:0] f;
        if ($value$plusargs("mem=%s", f)) $readmemh(f, mem);
    end
`endif
endmodule

`ifndef GATE_CORE   // gate-level runs supply soc_core from a synthesized netlist
module soc_core #(
    parameter RAM_WORDS  = 131072,
    parameter ARRAY_SIZE = 4,
    parameter DATA_WIDTH = 8,
    parameter ACC_WIDTH  = 32
) (
    input             clk,
    input             rst_n,
    output            io_valid,
    output     [3:0]  io_addr,
    output     [31:0] io_wdata,
    input      [31:0] io_rdata,
    output            trap,
    // RAM ports (see soc_ram)
    output                         ram_en,
    output     [3:0]               ram_wstrb,
    output     [$clog2(RAM_WORDS)-1:0] ram_word,
    output     [31:0]              ram_wdata,
    input      [31:0]              ram_rdata,
    output                         dma_req,
    output     [$clog2(RAM_WORDS)-1:0] dma_word,
    input      [31:0]              dma_rdata
);
    wire        mem_valid, mem_instr, mem_ready;
    wire [31:0] mem_addr, mem_wdata, mem_rdata;
    wire [3:0]  mem_wstrb;

    picorv32 #(
        .ENABLE_COUNTERS(1), .ENABLE_COUNTERS64(1), .ENABLE_FAST_MUL(1), .ENABLE_DIV(0),
        .BARREL_SHIFTER(1), .COMPRESSED_ISA(0), .ENABLE_IRQ(0),
        .PROGADDR_RESET(32'h0000_0000), .STACKADDR(RAM_WORDS * 4)
    ) cpu (
        .clk(clk), .resetn(rst_n), .trap(trap),
        .mem_valid(mem_valid), .mem_instr(mem_instr), .mem_ready(mem_ready),
        .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb), .mem_rdata(mem_rdata),
        .mem_la_read(), .mem_la_write(), .mem_la_addr(), .mem_la_wdata(), .mem_la_wstrb(),
        .pcpi_valid(), .pcpi_insn(), .pcpi_rs1(), .pcpi_rs2(),
        .pcpi_wr(1'b0), .pcpi_rd(32'd0), .pcpi_wait(1'b0), .pcpi_ready(1'b0),
        .irq(32'd0), .eoi(), .trace_valid(), .trace_data()
    );

    wire sel_ram   = mem_addr[31:28] == 4'h0;
    wire sel_accel = mem_addr[31:28] == 4'h1;
    wire sel_io    = mem_addr[31:28] == 4'h2;
    // Accelerator and I/O answer in the same cycle (combinational read).
    wire mem_ready_now = mem_valid && (sel_accel || sel_io);

    // RAM: one wait state (ready the cycle after valid).
    reg ready_q;
    always @(posedge clk) ready_q <= mem_valid && sel_ram && !ready_q;
    assign ram_en    = mem_valid && sel_ram && !ready_q;
    assign ram_wstrb = mem_wstrb;
    assign ram_word  = mem_addr[$clog2(RAM_WORDS)+1:2];
    assign ram_wdata = mem_wdata;

    wire [31:0] accel_rdata;
    wire [31:0] dma_addr;
    assign dma_word = dma_addr[$clog2(RAM_WORDS)+1:2];

`ifdef NO_ACCEL
    // CPU-only SoC (S5 baseline clock): no accelerator, no DMA port.
    assign accel_rdata = 32'd0;
    assign dma_req     = 1'b0;
    assign dma_addr    = 32'd0;
`else
    accel_mmio #(.ARRAY_SIZE(ARRAY_SIZE), .DATA_WIDTH(DATA_WIDTH), .ACC_WIDTH(ACC_WIDTH)) accel (
        .clk(clk), .rst_n(rst_n), .sel(mem_valid && sel_accel), .we(|mem_wstrb),
        .addr(mem_addr[9:0]), .wdata(mem_wdata), .rdata(accel_rdata),
        .dma_req(dma_req), .dma_addr(dma_addr), .dma_rdata(dma_rdata)
    );
`endif

    assign io_valid = mem_valid && sel_io && |mem_wstrb;
    assign io_addr  = mem_addr[3:0];
    assign io_wdata = mem_wdata;

    assign mem_ready = mem_ready_now || ready_q;
    assign mem_rdata = sel_accel ? accel_rdata : sel_io ? io_rdata : ram_rdata;
endmodule
`endif
