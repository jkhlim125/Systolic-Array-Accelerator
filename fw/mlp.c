// Batched 784-64-10 MLP, integer rules of ref/mlp.py int_forward.
#include "mlp.h"

static int8_t  X[MAX_BATCH * 784];
static int32_t Y1[MAX_BATCH * 64];
static int8_t  H[MAX_BATCH * 64];
static int32_t Y2[MAX_BATCH * 12];

static void puts_(const char *s) { while (*s) plat_putc(*s++); }

static void puthex(uint32_t v) {
    static const char d[] = "0123456789abcdef";
    int started = 0;
    for (int i = 28; i >= 0; i -= 4) {
        int n = (v >> i) & 15;
        if (n || started || i == 0) { plat_putc(d[n]); started = 1; }
    }
}

// Y[rows x cols] = X[rows x K] * W[K x cols]; row strides K, cols, cols.
static void matmul_cpu(const int8_t *x, int rows, int K, const int8_t *w, int cols, int32_t *y) {
    for (int r = 0; r < rows; r++)
        for (int c = 0; c < cols; c++) {
            int32_t acc = 0;
            for (int k = 0; k < K; k++) acc += x[r * K + k] * w[k * cols + c];
            y[r * cols + c] = acc;
        }
}

// Same product on the accelerator, N x N output tile at a time, K split into
// N-wide tiles that accumulate in place (keep_acc). Needs K, cols % N == 0 and
// 4-byte aligned rows (N = 4, 8-bit data: one tile row = one 32-bit word).
static void matmul_accel(const int8_t *x, int rows, int K, const int8_t *w, int cols, int32_t *y) {
    for (int r0 = 0; r0 < rows; r0 += ARRAY_N)
        for (int c0 = 0; c0 < cols; c0 += ARRAY_N) {
            for (int k0 = 0; k0 < K; k0 += ARRAY_N) {
                for (int i = 0; i < ARRAY_N; i++) {
                    uint32_t a = (r0 + i < rows) ? *(const uint32_t *)&x[(r0 + i) * K + k0] : 0;
                    accel_write_a(i, a);
                    accel_write_b(i, *(const uint32_t *)&w[(k0 + i) * cols + c0]);
                }
                if (k0) accel_wait();          // previous K-tile must finish first
                accel_start(k0 != 0);
            }
            accel_wait();
            for (int i = 0; i < ARRAY_N && r0 + i < rows; i++)
                for (int j = 0; j < ARRAY_N; j++)
                    y[(r0 + i) * cols + c0 + j] = accel_read_c(i * ARRAY_N + j);
        }
}

// Same product with the DMA: the CPU only sets up each output tile.
static void matmul_dma(const int8_t *x, int rows, int K, const int8_t *w, int cols, int32_t *y) {
    for (int r0 = 0; r0 < rows; r0 += ARRAY_N)
        for (int c0 = 0; c0 < cols; c0 += ARRAY_N) {
            int nr = rows - r0 < ARRAY_N ? rows - r0 : ARRAY_N;
            accel_dma(&x[r0 * K], (uint32_t)K, (uint32_t)nr, &w[c0], (uint32_t)cols, (uint32_t)(K / ARRAY_N));
            accel_dma_wait();
            for (int i = 0; i < nr; i++)
                for (int j = 0; j < ARRAY_N; j++)
                    y[(r0 + i) * cols + c0 + j] = accel_read_c(i * ARRAY_N + j);
        }
}

int mlp_run(const blob_t *b) {
    if (b->magic != BLOB_MAGIC || b->batch < 1 || b->batch > MAX_BATCH) { puts_("BAD BLOB\n"); return 2; }
    const uint8_t *base = (const uint8_t *)b;
    const int32_t *b1 = (const int32_t *)(base + b->off_b1);
    const int32_t *b2 = (const int32_t *)(base + b->off_b2);
    const int8_t  *w1 = (const int8_t *)(base + b->off_w1);
    const int8_t  *w2 = (const int8_t *)(base + b->off_w2);
    const uint8_t *img = base + b->off_img;
    const int nin = b->n_in, nh = b->n_hidden, nout = b->n_out, nop = b->n_out_pad;
    void (*mm)(const int8_t *, int, int, const int8_t *, int, int32_t *) =
        b->mode == 2 ? matmul_dma : b->mode == 1 ? matmul_accel : matmul_cpu;
    uint32_t total = 0;

    for (uint32_t i0 = 0; i0 < b->n_images; i0 += b->batch) {
        int nb = (b->n_images - i0 < b->batch) ? (int)(b->n_images - i0) : (int)b->batch;
        uint32_t tb0 = plat_tb_cycles(), t0 = plat_cycles();

        for (int i = 0; i < nb * nin; i++) X[i] = (int8_t)(img[i0 * nin + i] >> b->in_shift);
        uint32_t tp = plat_cycles();
        mm(X, nb, nin, w1, nh, Y1);
        uint32_t tl1 = plat_cycles();
        for (int r = 0; r < nb; r++)
            for (int c = 0; c < nh; c++) {
                int i = r * nh + c;
                int64_t z = (int64_t)Y1[i] + b1[c];
                if (z < 0) z = 0;
                int64_t h = (z * (int64_t)b->mult + ((int64_t)1 << (b->shift - 1))) >> b->shift;
                H[i] = (int8_t)(h > (int64_t)b->act_max ? (int64_t)b->act_max : h);
            }
        uint32_t tq = plat_cycles();
        mm(H, nb, nh, w2, nop, Y2);

        uint32_t t1 = plat_cycles(), tb1 = plat_tb_cycles();
        total += t1 - t0;
        puts_("B "); puthex(i0); plat_putc(' '); puthex(nb); plat_putc(' ');
        puthex(t1 - t0); plat_putc(' '); puthex(tb1 - tb0); plat_putc('\n');
        // Phases: input shift, layer-1 matmul, bias/ReLU/requantize, layer-2 matmul.
        puts_("P "); puthex(tp - t0); plat_putc(' '); puthex(tl1 - tp); plat_putc(' ');
        puthex(tq - tl1); plat_putc(' '); puthex(t1 - tq); plat_putc('\n');

        for (int i = 0; i < nb; i++) {
            int best = 0;
            int32_t logit[16];
            for (int c = 0; c < nout; c++) {
                logit[c] = Y2[i * nop + c] + b2[c];
                if (logit[c] > logit[best]) best = c;   // ties -> lowest index
            }
            puts_("I "); puthex(i0 + i); plat_putc(' '); puthex(best);
            for (int c = 0; c < nout; c++) { plat_putc(' '); puthex((uint32_t)logit[c]); }
            plat_putc('\n');
            if (i0 + i < b->dump_first) {
                puts_("A "); puthex(i0 + i);
                for (int c = 0; c < nh; c++) { plat_putc(' '); puthex((uint32_t)Y1[i * nh + c]); }
                puts_("\nH "); puthex(i0 + i);
                for (int c = 0; c < nh; c++) { plat_putc(' '); puthex((uint8_t)H[i * nh + c]); }
                plat_putc('\n');
            }
        }
    }
    puts_("T "); puthex(total); plat_putc('\n');
    return 0;
}
