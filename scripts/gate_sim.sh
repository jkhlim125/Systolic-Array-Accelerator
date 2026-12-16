#!/usr/bin/env bash
# Re-simulate the post-synthesis netlist of synth/core_synth.v with the random
# regression (plan 7.2: "is the synthesized circuit the same circuit?").
# Usage: scripts/gate_sim.sh <ice40|ecp5> <N> <DW> <DSP 0|1> [COUNT]
# Needs oss-cad-suite on PATH (yosys and its cell simulation models).
set -euo pipefail
FAM=$1; N=$2; DW=$3; DSP=$4; COUNT=${5:-100}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
ACC=$(python3 -c "print(2*$DW + (784-1).bit_length())")
OUT=$ROOT/build/gate_${FAM}_n${N}_dw${DW}_dsp${DSP}
mkdir -p "$OUT"
case $FAM in
  ice40) OPT=$([ "$DSP" = 1 ] && echo -dsp || true) ;;
  ecp5)  OPT=$([ "$DSP" = 1 ] || echo -nodsp) ;;
esac
yosys -q -l "$OUT/yosys.log" -p "read_verilog -sv $ROOT/rtl/*.v $ROOT/synth/core_synth.v; \
  chparam -set ARRAY_SIZE $N -set DATA_WIDTH $DW -set ACC_WIDTH $ACC core_synth; \
  synth_$FAM -top core_synth -nobram $OPT; write_verilog -noattr $OUT/netlist.v"
python3 "$ROOT/ref/gen_vectors.py" --n "$N" --dw "$DW" --acc "$ACC" --count "$COUNT" --seed 11 --out "$OUT/vec" >/dev/null
SHARE=$(yosys-config --datdir)
iverilog -g2012 -DGATE -I "$SHARE/$FAM" -o "$OUT/sim.vvp" \
  -P top_random_tb.ARRAY_SIZE="$N" -P top_random_tb.DATA_WIDTH="$DW" \
  -P top_random_tb.ACC_WIDTH="$ACC" -P top_random_tb.NUM_CASES=$((COUNT + 7)) \
  "$ROOT/tb/top_random_tb.v" "$OUT/netlist.v" "$SHARE/$FAM/cells_sim.v"
vvp -n "$OUT/sim.vvp" +a="$OUT/vec/a.hex" +b="$OUT/vec/b.hex" +c="$OUT/vec/c.hex" | tail -n 2
