#!/usr/bin/env bash
# Accumulate-in-place test (keep_acc): random K-tile counts and the K=784
# worst cases. DW and ACC (defaults 8 and 32) pick the data and accumulator
# widths, e.g. DW=8 ACC=26 or DW=4 ACC=18 for the S1 width rule. Exits
# non-zero on any mismatch.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
DW=${DW:-8}; ACC=${ACC:-32}
OUT=build/accum_${DW}_${ACC}
mkdir -p "$OUT"
python3 ref/gen_accum.py --dw "$DW" --acc "$ACC" --out "$OUT"
tests=$(wc -l < "$OUT/t.hex" | tr -d ' ')
tiles=$(( $(wc -l < "$OUT/a.hex" | tr -d ' ') / 16 ))
iverilog -g2012 -P accum_tb.NUM_TESTS="$tests" -P accum_tb.NUM_TILES="$tiles" \
  -P accum_tb.DATA_WIDTH="$DW" -P accum_tb.ACC_WIDTH="$ACC" \
  -o "$OUT/sim.vvp" tb/accum_tb.v rtl/*.v
vvp -n "$OUT/sim.vvp" +dir="$OUT"
