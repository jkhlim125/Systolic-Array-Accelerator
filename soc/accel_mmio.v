`timescale 1ns / 1ps

// -----------------------------------------------------------------------------
// Memory-mapped register block around the systolic array (CPU-fed mode).
//   0x000 + 4*w  A tile, word w (W_IN words; element e = bits [e*DW +: DW])
//   0x100 + 4*w  B tile, same packing
//   0x200        write: bit0 start, bit1 keep_acc
//                read: bit0 busy, bit1 done, bit2 dma_busy
//   0x204 A_ADDR, 0x208 A_STRIDE, 0x20c A_ROWS, 0x210 B_ADDR, 0x214 B_STRIDE,
//   0x218 KTILES, 0x21c write 1: start a DMA job (see below)
//   0x300 + 4*e  C element e (row-major), sign-extended to 32 bits
// done is sticky: set when a run finishes, cleared in the same cycle as the
// start write. busy and dma_busy read 1 from the first cycle after their
// start write, so status is never stale however soon the CPU polls.
// The array latches A and B one cycle after start, so the CPU may write the
// next tile while the current one runs.
//
// DMA job (S4): computes one N x N output tile over KTILES K-tiles without the
// CPU. For K-tile t it reads, through the RAM's second port,
//   A row i (i < A_ROWS): word at A_ADDR + i*A_STRIDE + 4*t   (rows >= A_ROWS: 0)
//   B row r:              word at B_ADDR + (N*t + r)*B_STRIDE
// then starts the array (keep_acc for t > 0). The next K-tile is fetched
// while the array runs. Addresses and strides must be multiples of 4; this
// layout assumes N = 4 and 8-bit data (one tile row = one word).
// -----------------------------------------------------------------------------
module accel_mmio #(
    parameter ARRAY_SIZE = 4,
    parameter DATA_WIDTH = 8,
    parameter ACC_WIDTH  = 32
) (
    input             clk,
    input             rst_n,
    input             sel,        // address is in this block
    input             we,
    input      [9:0]  addr,       // byte offset
    input      [31:0] wdata,
    output reg [31:0] rdata,
    // DMA read port: data arrives the cycle after dma_req.
    output reg        dma_req,
    output reg [31:0] dma_addr,
    input      [31:0] dma_rdata
);
    localparam N2   = ARRAY_SIZE * ARRAY_SIZE;
    localparam IN_W = N2 * DATA_WIDTH;
    localparam W_IN = (IN_W + 31) / 32;

    reg  [W_IN*32-1:0] a_regs, b_regs;
    reg                start, keep_acc, done_flag;
    reg [31:0]         a_addr, a_stride, a_rows, b_addr, b_stride, ktiles;
    reg                dma_go;
    wire               busy, done, c_valid;
    wire [N2*ACC_WIDTH-1:0] c_flat;

    localparam [2:0] D_IDLE = 3'd0, D_FETCH = 3'd1, D_WAIT = 3'd2, D_LAST = 3'd3, D_DRAIN = 3'd4;
    reg  [2:0]          dstate;
    reg  [31:0]         kt;          // K-tile being fetched
    reg  [4:0]          fidx;        // fetch index: 0..N-1 A rows, N..2N-1 B rows
    reg                 rvalid;      // dma_rdata holds data for fetch index ridx
    reg  [4:0]          ridx;
    reg  [W_IN*32-1:0]  a_stage, b_stage;
    reg                 dma_load, dma_keep, first_run;
    reg  [1:0]          settle;
    reg  [31:0]         a_base, b_base, cur;   // address pointers (adders only)
    wire                dma_busy = (dstate != D_IDLE) || dma_go;
    wire                fetch_done = (fidx == 2*ARRAY_SIZE) && !rvalid;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a_regs <= 0; b_regs <= 0; start <= 0; keep_acc <= 0; done_flag <= 0;
            a_addr <= 0; a_stride <= 0; a_rows <= 0; b_addr <= 0; b_stride <= 0; ktiles <= 0;
            dma_go <= 0;
        end else begin
            start  <= 1'b0;
            dma_go <= 1'b0;
            if (sel && we) begin
                case (addr[9:8])
                    2'd0: a_regs[addr[7:2]*32 +: 32] <= wdata;
                    2'd1: b_regs[addr[7:2]*32 +: 32] <= wdata;
                    2'd2: case (addr[7:2])
                        6'd0: begin start <= wdata[0]; keep_acc <= wdata[1]; end
                        6'd1: a_addr   <= wdata;
                        6'd2: a_stride <= wdata;
                        6'd3: a_rows   <= wdata;
                        6'd4: b_addr   <= wdata;
                        6'd5: b_stride <= wdata;
                        6'd6: ktiles   <= wdata;
                        6'd7: dma_go   <= wdata[0];
                        default: ;
                    endcase
                    default: ;
                endcase
            end
            if (dma_load) begin
                a_regs[W_IN*32-1:0] <= a_stage;
                b_regs[W_IN*32-1:0] <= b_stage;
                start    <= 1'b1;
                keep_acc <= dma_keep;
            end
            if (sel && we && addr[9:8] == 2'd2 && addr[7:2] == 6'd0 && wdata[0])
                done_flag <= 1'b0;                 // CPU start write
            else if (start) done_flag <= 1'b0;     // DMA start
            else if (done) done_flag <= 1'b1;
        end
    end

    always @(*) begin
        rdata = 32'd0;
        case (addr[9:8])
            2'd2: rdata = {29'd0, dma_busy, done_flag, busy | start};
            2'd3: rdata = {{(32-ACC_WIDTH){c_flat[addr[7:2]*ACC_WIDTH + ACC_WIDTH-1]}},
                           c_flat[addr[7:2]*ACC_WIDTH +: ACC_WIDTH]};
            default: rdata = 32'd0;
        endcase
    end

    // ---------------- DMA engine ----------------

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            dstate <= D_IDLE; kt <= 0; fidx <= 0; rvalid <= 0; ridx <= 0;
            a_stage <= 0; b_stage <= 0; dma_load <= 0; dma_keep <= 0; first_run <= 0;
            dma_req <= 0; dma_addr <= 0; settle <= 0; a_base <= 0; b_base <= 0; cur <= 0;
        end else begin
            dma_load <= 1'b0;
            dma_req  <= 1'b0;
            rvalid   <= dma_req;
            ridx     <= fidx - 5'd1;
            if (rvalid) begin
                if (ridx < ARRAY_SIZE)
                    a_stage[ridx*32 +: 32] <= (ridx < a_rows) ? dma_rdata : 32'd0;
                else
                    b_stage[(ridx-ARRAY_SIZE)*32 +: 32] <= dma_rdata;
            end
            case (dstate)
                D_IDLE: if (dma_go && ktiles != 0) begin
                    kt <= 0; fidx <= 0; first_run <= 1'b1; dstate <= D_FETCH;
                    a_base <= a_addr; b_base <= b_addr; cur <= a_addr;
                end
                D_FETCH: begin
                    // A rows: a_base + i*a_stride; B rows: b_base + r*b_stride.
                    // a_base advances by 4 and b_base by N*b_stride per K-tile.
                    if (fidx < 2*ARRAY_SIZE) begin
                        dma_req  <= 1'b1;
                        dma_addr <= cur;
                        if (fidx == ARRAY_SIZE - 1) cur <= b_base;
                        else if (fidx < ARRAY_SIZE - 1) cur <= cur + a_stride;
                        else cur <= cur + b_stride;
                        if (fidx == 2*ARRAY_SIZE - 1) begin
                            a_base <= a_base + 32'd4;
                            b_base <= cur + b_stride;   // row N of this K-tile = row 0 of the next
                        end
                        fidx <= fidx + 5'd1;
                    end else if (fetch_done && !dma_req) begin
                        dstate <= D_WAIT;
                    end
                end
                D_WAIT: begin
                    // Start when the array is free: first run, or the previous run is done.
                    if (settle == 0 && (first_run || done_flag)) begin
                        dma_load  <= 1'b1;
                        dma_keep  <= !first_run;
                        first_run <= 1'b0;
                        settle    <= 2'd3;     // let done_flag clear before looking again
                        kt        <= kt + 1;
                        fidx      <= 0;
                        cur       <= a_base;
                        dstate    <= (kt + 1 == ktiles) ? D_LAST : D_FETCH;
                    end
                end
                D_LAST: if (settle == 0) dstate <= D_DRAIN;
                D_DRAIN: if (done_flag) dstate <= D_IDLE;
                default: dstate <= D_IDLE;
            endcase
            if (settle != 0 && !dma_load) settle <= settle - 2'd1;
        end
    end

    top #(
        .ARRAY_SIZE(ARRAY_SIZE), .DATA_WIDTH(DATA_WIDTH), .ACC_WIDTH(ACC_WIDTH)
    ) u_top (
        .clk(clk), .rst_n(rst_n), .start(start), .keep_acc(keep_acc),
        .a_matrix_flat(a_regs[IN_W-1:0]), .b_matrix_flat(b_regs[IN_W-1:0]),
        .busy(busy), .done(done), .c_valid(c_valid), .c_matrix_flat(c_flat),
        .dbg_state(), .dbg_cycle(), .dbg_stream_cycle(), .dbg_a_row_data_flat(),
        .dbg_a_row_valid(), .dbg_b_col_data_flat(), .dbg_b_col_valid(),
        .dbg_pe_psum_flat(), .dbg_pe_mac_fire_flat(), .dbg_c_valid()
    );
endmodule
