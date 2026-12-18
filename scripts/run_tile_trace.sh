#!/usr/bin/env bash
# Array-start trace for the tile video: builds the Verilator SoC with
# -DTRACE_ACCEL -DTRACE_DMA and runs one batch of 4 images in CPU-fed (1) and DMA (2) mode.
# Output: build/tile_trace/m<mode>/out.txt (X lines = array starts), checked
# against the integer model like the S3 runs.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
source ~/tools/oss-cad-suite/environment
PY=$ROOT/.venv/bin/python; B=build/tile_trace; mkdir -p $B
[ -f build/soc/fw.bin ] || { echo "run soc/run_s3.sh first (builds the firmware)"; exit 1; }
verilator --binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style --top-module soc_tb -DTRACE_ACCEL -DTRACE_DMA \
  -Mdir $B/obj soc/soc_tb.v soc/soc.v soc/accel_mmio.v rtl/controller.v rtl/input_loader.v \
  rtl/output_collector.v rtl/pe.v rtl/systolic_array.v rtl/top.v \
  third_party/picorv32/picorv32.v -j 4 > $B/verilator.log 2>&1
for mode in 1 2; do
  D=$B/m$mode
  $PY soc/make_mem.py --model model/mlp_int8.npz --mode $mode --batch 4 --images 4 \
    --fw build/soc/fw.bin --out $D 2>/dev/null
  $B/obj/Vsoc_tb +mem=$D/mem.hex > $D/out.txt 2>&1
  $PY soc/check_output.py --model model/mlp_int8.npz --log $D/out.txt --expect 4 | cut -c1-80
  echo "mode $mode: $(grep -c '^X ' $D/out.txt) array starts"
done
