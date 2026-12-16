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
// CPU-only baseline, hand-optimized so the accelerator is not compared with a
// weak loop: 2 rows x 4 columns of outputs stay in registers, and the 4
// weights of one row are read with one 32-bit load. Columns left over when
// cols % 4 != 0 (layer 2: 10) use the plain loop. Needs w 4-byte aligned.
static inline int32_t sbyte(uint32_t v, int i) { return (int32_t)(v << (24 - 8 * i)) >> 24; }

static void matmul_cpu(const int8_t *x, int rows, int K, const int8_t *w, int cols, int32_t *y) {
    int c4 = (cols & 3) == 0 ? cols : 0;
    int ws = cols >> 2;                        // weight row stride in words
    for (int r = 0; r < rows; r += 2) {
        int two = r + 1 < rows;
        const int8_t *x0 = x + r * K, *x1 = two ? x0 + K : x0;
        if (!two) {                            // last (or only) row: 1 x 4 outputs
            for (int c = 0; c < c4; c += 4) {
                int32_t a0 = 0, a1 = 0, a2 = 0, a3 = 0;
                const uint32_t *wp = (const uint32_t *)(w + c);
                for (int k = 0; k < K; k++, wp += ws) {
                    uint32_t v = *wp;
                    int32_t p = x0[k];
                    a0 += p * sbyte(v, 0); a1 += p * sbyte(v, 1); a2 += p * sbyte(v, 2); a3 += p * sbyte(v, 3);
                }
                int32_t *y0 = y + r * cols + c;
                y0[0] = a0; y0[1] = a1; y0[2] = a2; y0[3] = a3;
            }
            for (int c = c4; c < cols; c++) {
                int32_t a = 0;
                for (int k = 0; k < K; k++) a += x0[k] * w[k * cols + c];
                y[r * cols + c] = a;
            }
            continue;
        }
        for (int c = 0; c < c4; c += 4) {
            int32_t a0 = 0, a1 = 0, a2 = 0, a3 = 0, b0 = 0, b1 = 0, b2 = 0, b3 = 0;
            const uint32_t *wp = (const uint32_t *)(w + c);
            for (int k = 0; k < K; k++, wp += ws) {
                uint32_t v = *wp;
                int32_t p = x0[k], q = x1[k];
                int32_t w0 = sbyte(v, 0), w1 = sbyte(v, 1), w2 = sbyte(v, 2), w3 = sbyte(v, 3);
                a0 += p * w0; a1 += p * w1; a2 += p * w2; a3 += p * w3;
                b0 += q * w0; b1 += q * w1; b2 += q * w2; b3 += q * w3;
            }
            int32_t *y0 = y + r * cols + c;
            y0[0] = a0; y0[1] = a1; y0[2] = a2; y0[3] = a3;
            if (two) { y0[cols] = b0; y0[cols + 1] = b1; y0[cols + 2] = b2; y0[cols + 3] = b3; }
        }
        for (int c = c4; c < cols; c++) {
            int32_t a = 0, b = 0;
            for (int k = 0; k < K; k++) { int32_t wv = w[k * cols + c]; a += x0[k] * wv; b += x1[k] * wv; }
            y[r * cols + c] = a;
            if (two) y[(r + 1) * cols + c] = b;
        }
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
