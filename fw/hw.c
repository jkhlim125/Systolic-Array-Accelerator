// SoC platform: memory-mapped accelerator and simulation I/O (see soc/soc.v).
#include "mlp.h"

#define ACCEL ((volatile uint32_t *)0x10000000)
#define IO    ((volatile uint32_t *)0x20000000)
#define BLOB_ADDR 0x00010000

void plat_putc(char c) { IO[0] = (uint32_t)c; }
uint32_t plat_cycles(void) { uint32_t c; __asm__ volatile ("rdcycle %0" : "=r"(c)); return c; }
uint32_t plat_tb_cycles(void) { return IO[2]; }
void accel_write_a(int w, uint32_t v) { ACCEL[w] = v; }
void accel_write_b(int w, uint32_t v) { ACCEL[64 + w] = v; }
void accel_start(int keep) { ACCEL[128] = 1u | ((uint32_t)keep << 1); }
void accel_wait(void) { while (!(ACCEL[128] & 2u)) { } }
int32_t accel_read_c(int e) { return (int32_t)ACCEL[192 + e]; }
void accel_dma(const void *a, uint32_t as, uint32_t ar, const void *bp, uint32_t bs, uint32_t kt) {
    ACCEL[129] = (uint32_t)a;  ACCEL[130] = as; ACCEL[131] = ar;
    ACCEL[132] = (uint32_t)bp; ACCEL[133] = bs; ACCEL[134] = kt;
    ACCEL[135] = 1;
}
void accel_dma_wait(void) { while (ACCEL[128] & 4u) { } }

int main(void) {
    int rc = mlp_run((const blob_t *)BLOB_ADDR);
    IO[1] = (uint32_t)rc;   // exit
    for (;;) { }
}
