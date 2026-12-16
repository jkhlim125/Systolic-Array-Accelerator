// Host build of the firmware: same mlp.c, accelerator replaced by a C model
// of one tile run (C = keep ? C + A*B : A*B). Checks the tiling and integer
// arithmetic of the firmware against ref/mlp.py without RTL.
// Usage: host_mlp <blob.bin>
#include <stdio.h>
#include <stdlib.h>
#include "mlp.h"

static int8_t A[ARRAY_N * ARRAY_N], B[ARRAY_N * ARRAY_N];
static int32_t C[ARRAY_N * ARRAY_N];

void plat_putc(char c) { putchar(c); }
uint32_t plat_cycles(void) { return 0; }
uint32_t plat_tb_cycles(void) { return 0; }
void accel_write_a(int w, uint32_t v) { for (int i = 0; i < 4; i++) A[w * 4 + i] = (int8_t)(v >> (8 * i)); }
void accel_write_b(int w, uint32_t v) { for (int i = 0; i < 4; i++) B[w * 4 + i] = (int8_t)(v >> (8 * i)); }
void accel_start(int keep) {
    for (int i = 0; i < ARRAY_N; i++)
        for (int j = 0; j < ARRAY_N; j++) {
            int32_t s = keep ? C[i * ARRAY_N + j] : 0;
            for (int k = 0; k < ARRAY_N; k++) s += A[i * ARRAY_N + k] * B[k * ARRAY_N + j];
            C[i * ARRAY_N + j] = s;
        }
}
void accel_wait(void) {}
int32_t accel_read_c(int e) { return C[e]; }
// DMA job model: same addressing as soc/accel_mmio.v.
void accel_dma(const void *a, uint32_t as, uint32_t ar, const void *bp, uint32_t bs, uint32_t kt) {
    const uint8_t *pa = a, *pb = bp;
    for (uint32_t t = 0; t < kt; t++) {
        for (int i = 0; i < ARRAY_N; i++) {
            uint32_t v = 0;
            if ((uint32_t)i < ar) for (int k = 0; k < 4; k++) v |= (uint32_t)pa[i * as + 4 * t + k] << (8 * k);
            accel_write_a(i, v);
            uint32_t u = 0;
            for (int k = 0; k < 4; k++) u |= (uint32_t)pb[(ARRAY_N * t + i) * bs + k] << (8 * k);
            accel_write_b(i, u);
        }
        accel_start(t != 0);
    }
}
void accel_dma_wait(void) {}

int main(int argc, char **argv) {
    if (argc < 2) return 1;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 1;
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    uint32_t *buf = malloc((size_t)n + 4);
    if (fread(buf, 1, (size_t)n, f) != (size_t)n) return 1;
    return mlp_run((const blob_t *)buf);
}
