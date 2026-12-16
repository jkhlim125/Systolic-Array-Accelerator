// MLP inference shared by the SoC firmware and the host check build.
#ifndef MLP_H
#define MLP_H
#include <stdint.h>

#define BLOB_MAGIC 0x31504C4Du  /* "MLP1" */
#define ARRAY_N 4               /* accelerator array size */
#define MAX_BATCH 16

// Data blob written by soc/make_mem.py (all fields little-endian).
typedef struct {
    uint32_t magic;
    uint32_t mode;        // 0: CPU only, 1: CPU feeds the accelerator, 2: accelerator DMA
    uint32_t batch;       // images per batch (1..MAX_BATCH)
    uint32_t n_images;
    uint32_t n_in, n_hidden, n_out, n_out_pad;   // 784, 64, 10, 12
    uint32_t mult, shift, in_shift, act_max;     // integer rules from ref/mlp.py
    uint32_t dump_first;  // print layer-by-layer values for the first images
    uint32_t off_b1, off_b2, off_w1, off_w2, off_img;  // byte offsets in the blob
} blob_t;

// Platform hooks (fw/hw.c on the SoC, fw/host.c on the Mac).
void plat_putc(char c);
uint32_t plat_cycles(void);      // CPU cycle counter (rdcycle)
uint32_t plat_tb_cycles(void);   // simulator's own cycle counter (0 on host)
void accel_write_a(int word, uint32_t v);
void accel_write_b(int word, uint32_t v);
void accel_start(int keep_acc);
void accel_wait(void);
int32_t accel_read_c(int e);
// DMA job: one N x N output tile over ktiles K-tiles (see soc/accel_mmio.v).
void accel_dma(const void *a, uint32_t a_stride, uint32_t a_rows,
               const void *b, uint32_t b_stride, uint32_t ktiles);
void accel_dma_wait(void);

int mlp_run(const blob_t *blob);
#endif
