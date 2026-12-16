#!/usr/bin/env bash
# S3: build firmware and the Verilator SoC, run 200 test images in each mode
# (0 = CPU only, 1 = CPU feeds the accelerator) and batch size, compare every
# run with the integer reference model, collect results/soc/s3_results.jsonl.
# Needs oss-cad-suite (verilator) and the xPack RISC-V GCC in ~/tools.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
source ~/tools/oss-cad-suite/environment
RV=${RV:-$HOME/tools/xpack-riscv-none-elf-gcc-15.2.0-1/bin}
PY=${PY:-$ROOT/.venv/bin/python}
MODEL=${MODEL:-model/mlp_int8.npz}
IMAGES=${IMAGES:-200}
B=build/soc; mkdir -p $B results/soc
# rv32i + multiply only: PicoRV32 is built without the divider.
$RV/riscv-none-elf-gcc -march=rv32i_zmmul_zicsr_zicntr -mabi=ilp32 -O2 -ffreestanding \
  -nostdlib -nostartfiles -Wall -Wl,--no-warn-rwx-segments -T fw/link.ld \
  -o $B/fw.elf fw/start.S fw/hw.c fw/mlp.c -lgcc
$RV/riscv-none-elf-objcopy -O binary $B/fw.elf $B/fw.bin
verilator --binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style --top-module soc_tb \
  -Mdir $B/obj soc/soc_tb.v soc/soc.v soc/accel_mmio.v rtl/controller.v rtl/input_loader.v \
  rtl/output_collector.v rtl/pe.v rtl/systolic_array.v rtl/top.v \
  third_party/picorv32/picorv32.v -j 4 > $B/verilator.log 2>&1
OUT=${OUT:-results/soc/s3_results.jsonl}; [ "${APPEND:-0}" = 1 ] || : > $OUT
for mode in ${MODES:-0 1}; do
  for batch in ${BATCHES:-1 4 16}; do
    D=$B/s3_m${mode}_b${batch}
    $PY soc/make_mem.py --model $MODEL --mode $mode --batch $batch --images $IMAGES \
      --fw $B/fw.bin --out $D 2>/dev/null
    t0=$(date +%s)
    $B/obj/Vsoc_tb +mem=$D/mem.hex > $D/out.txt 2>&1
    secs=$(( $(date +%s) - t0 ))
    sum=$($PY soc/check_output.py --model $MODEL --log $D/out.txt --expect $IMAGES) \
      || { echo "check failed: mode $mode batch $batch" >&2; exit 1; }
    sum=$(echo "$sum" | head -1)
    echo "{\"mode\": $mode, \"batch\": $batch, \"model\": \"$MODEL\", \"sim_seconds\": $secs, \"check\": $sum}" | tee -a $OUT
  done
done
