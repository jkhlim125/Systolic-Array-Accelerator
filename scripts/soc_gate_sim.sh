#!/usr/bin/env bash
# S5 check: synthesize soc_core (CPU + accelerator, no RAM), then run the SoC
# testbench with that netlist and the behavioural RAM on a few images, and
# compare with the integer reference model.
# Usage: scripts/soc_gate_sim.sh <ice40|ecp5> [images] [mode] [batch]
#   ice40 uses its DSP cells (SB_MAC16 has a simulation model);
#   ecp5 is synthesized without DSP (MULT18X18D has no simulation model).
set -euo pipefail
FAM=$1; IMAGES=${2:-4}; MODE=${3:-2}; BATCH=${4:-4}
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
source ~/tools/oss-cad-suite/environment
OUT=build/soc_gate_$FAM; mkdir -p $OUT
RTL="soc/accel_mmio.v rtl/controller.v rtl/input_loader.v rtl/output_collector.v rtl/pe.v rtl/systolic_array.v rtl/top.v third_party/picorv32/picorv32.v"
OPT=$([ $FAM = ice40 ] && echo -dsp || echo -nodsp)
# Two-stage synthesis with cpu_state marked "not an FSM" (see synth/run_soc.sh).
yosys -q -l $OUT/yosys.log -p "read_verilog -sv soc/soc.v $RTL; chparam -set RAM_WORDS 131072 soc_core; \
  synth_$FAM -top soc_core $OPT -run begin:coarse; setattr -set fsm_encoding \"none\" w:*cpu_state*; \
  synth_$FAM -top soc_core $OPT -run coarse:; write_verilog -noattr $OUT/core_netlist.v"
.venv/bin/python soc/make_mem.py --model model/mlp_int8.npz --mode $MODE --batch $BATCH \
  --images $IMAGES --dump 2 --fw build/soc/fw.bin --out $OUT 2>/dev/null
SHARE=$(yosys-config --datdir)
iverilog -g2012 -DGATE_CORE -I $SHARE/$FAM -o $OUT/sim.vvp soc/soc_tb.v soc/soc.v \
  $OUT/core_netlist.v $SHARE/$FAM/cells_sim.v
t0=$(date +%s)
vvp -n $OUT/sim.vvp +mem=$OUT/mem.hex > $OUT/out.txt 2>&1 || true
echo "gate sim $FAM: $(( $(date +%s) - t0 )) s"
grep -aE "EXIT|Fatal|FATAL" $OUT/out.txt | head -3
.venv/bin/python soc/check_output.py --model model/mlp_int8.npz --log $OUT/out.txt --expect $IMAGES
