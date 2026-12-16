#!/usr/bin/env bash
# S5: synthesize and place-and-route the SoC; write results/synth/s5_results.csv.
#   synth/run_soc.sh            all devices, seeds 1-3, two variants:
#     full      CPU + accelerator + DMA (dual-port RAM)
#     cpu_only  same SoC built with -DNO_ACCEL (single-port RAM): the clock
#               used for the CPU-only inference estimate
# lut is the Yosys LUT4 cell count (ECP5: without CCU2C carry cells and
# muxes); pnr_lc is nextpnr's placed logic-cell count (TRELLIS_COMB /
# ICESTORM_LC), the figure to publish. Do not compare LUTs across families.
# Resource counts: Yosys stat of soc_synth (whole SoC) and of soc_core alone.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
source ~/tools/oss-cad-suite/environment
OUT=runs/s5; mkdir -p $OUT results/synth
CSV=results/synth/s5_results.csv
echo "variant,device,part,seed,lut,pnr_lc,ff,dsp,bram,core_lut,core_ff,core_dsp,fmax_mhz,status,yosys,nextpnr,commit,log" > $CSV
SRC="soc/soc.v soc/accel_mmio.v rtl/controller.v rtl/input_loader.v rtl/output_collector.v rtl/pe.v rtl/systolic_array.v rtl/top.v third_party/picorv32/picorv32.v synth/soc_synth.v"
COMMIT=$(git rev-parse --short HEAD)$( [ -n "$(git status --porcelain soc synth rtl)" ] && echo +dirty )
YV=$(yosys -V | cut -d' ' -f2); NV=$(nextpnr-ecp5 --version 2>&1 | sed 's/.*Version //; s/)//')
cell() { python3 -c "import json,sys; d=json.load(open('$1'))['design']['num_cells_by_type']; print(sum(v for k,v in d.items() if any(k.startswith(p) for p in sys.argv[1:])))" "${@:2}"; }

for variant in ${VARIANTS:-full cpu_only}; do
DEF=""; [ $variant = cpu_only ] && DEF="-DNO_ACCEL"
for fam in ecp5 ice40; do
  D=$OUT/$variant/$fam; mkdir -p $D
  opts=""; [ $fam = ice40 ] && opts="-dsp"
  # Yosys 0.72 asserts while extracting PicoRV32's cpu_state as an FSM, so
  # synthesis stops after flattening, marks that register "not an FSM", and
  # continues. PicoRV32 itself is unmodified.
  NOFSM='setattr -set fsm_encoding "none" w:*cpu_state*'
  yosys -q -l $D/yosys_soc.log -p "read_verilog -sv $DEF $SRC; synth_$fam -top soc_synth $opts -run begin:coarse; $NOFSM; synth_$fam -top soc_synth $opts -run coarse: -json $D/soc.json; tee -q -o $D/soc_stat.json stat -json" || { echo "yosys $fam failed"; continue; }
  yosys -q -l $D/yosys_core.log -p "read_verilog -sv $DEF $SRC; chparam -set RAM_WORDS 32768 soc_core; synth_$fam -top soc_core $opts -run begin:coarse; $NOFSM; synth_$fam -top soc_core $opts -run coarse:; tee -q -o $D/core_stat.json stat -json" || true
  if [ $fam = ecp5 ]; then
    L=$(cell $D/soc_stat.json LUT4); F=$(cell $D/soc_stat.json TRELLIS_FF); M=$(cell $D/soc_stat.json MULT18X18D); R=$(cell $D/soc_stat.json DP16KD)
    CL=$(cell $D/core_stat.json LUT4); CF=$(cell $D/core_stat.json TRELLIS_FF); CM=$(cell $D/core_stat.json MULT18X18D)
    parts="25k:CABGA256 85k:CABGA381"; tool=nextpnr-ecp5; uc=--lpf-allow-unconstrained; freq=150
  else
    L=$(cell $D/soc_stat.json SB_LUT4); F=$(cell $D/soc_stat.json SB_DFF); M=$(cell $D/soc_stat.json SB_MAC16); R=$(cell $D/soc_stat.json SB_RAM40_4K SB_SPRAM)
    CL=$(cell $D/core_stat.json SB_LUT4); CF=$(cell $D/core_stat.json SB_DFF); CM=$(cell $D/core_stat.json SB_MAC16)
    parts="up5k:sg48"; tool=nextpnr-ice40; uc=--pcf-allow-unconstrained; freq=60
  fi
  for pp in $parts; do
    part=${pp%%:*}; pkg=${pp##*:}
    for seed in ${SEEDS:-1 2 3}; do
      log=$D/pnr_${part}_s$seed.log
      perl -e 'alarm shift; exec @ARGV' 3600 $tool --$part --package $pkg $uc --json $D/soc.json --freq $freq --seed $seed \
        --timing-allow-fail --report $D/rpt_${part}_s$seed.json > $log 2>&1; rc=$?
      if [ $rc = 0 ]; then
        fm=$(python3 -c "import json; r=json.load(open('$D/rpt_${part}_s$seed.json')); print(round(min(v['achieved'] for v in r['fmax'].values()),2))"); st=ok
      elif [ $rc = 142 ]; then fm=; st=timeout
      elif grep -qiE "only [0-9]+ available|Unable to place|Failed to place" $log; then fm=; st=does_not_fit
      else fm=; st=pnr_error_rc$rc; fi
      lc=$(grep -E "TRELLIS_COMB:|ICESTORM_LC:" $log | head -1 | sed -E 's/.*: *([0-9]+)\/.*/\1/')
      echo "$variant,$fam,$part,$seed,$L,$lc,$F,$M,$R,$CL,$CF,$CM,$fm,$st,$YV,$NV,$COMMIT,$log" | tee -a $CSV
      [ $st = does_not_fit ] && break
    done
  done
done
done
