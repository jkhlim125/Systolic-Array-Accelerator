#!/usr/bin/env bash
# Accumulate-in-place test (keep_acc): random K-tile counts and the K=784
# worst cases, 32-bit accumulator. Exits non-zero on any mismatch.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
OUT=build/accum
mkdir -p "$OUT"
python3 ref/gen_accum.py --out "$OUT"
tests=$(wc -l < "$OUT/t.hex" | tr -d ' ')
tiles=$(( $(wc -l < "$OUT/a.hex" | tr -d ' ') / 16 ))
iverilog -g2012 -P accum_tb.NUM_TESTS="$tests" -P accum_tb.NUM_TILES="$tiles" \
  -o "$OUT/sim.vvp" tb/accum_tb.v rtl/*.v
vvp -n "$OUT/sim.vvp" +dir="$OUT"
