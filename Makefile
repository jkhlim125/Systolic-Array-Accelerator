# Regression for the systolic array accelerator (Icarus Verilog + Python 3).
#
#   make test      directed testbenches, random regression at N=2,4,8,
#                  accumulate-in-place test (scripts/run_accum.sh), DMA job test
#   make random    random regression only
#   make mutants   check that the random regression catches injected bugs
#   make clean
#
# Every target exits non-zero on failure.

IVERILOG ?= iverilog
VVP      ?= vvp
PYTHON   ?= python3

RTL   := $(wildcard rtl/*.v)
BUILD := build
SIZES ?= 2 4 8
COUNT ?= 500
SEED  ?= 1
DW    ?= 8
ACC   ?= 24
# gen_vectors.py adds 7 fixed edge cases to COUNT random ones.
NCASES = $(shell expr $(COUNT) + 7)

.PHONY: test random directed mutants accum dma clean

test: directed random accum dma

directed:
	@mkdir -p $(BUILD)
	$(IVERILOG) -g2012 -o $(BUILD)/pe_tb.vvp tb/pe_tb.v rtl/pe.v
	cd $(BUILD) && $(VVP) -n pe_tb.vvp
	$(IVERILOG) -g2012 -o $(BUILD)/systolic_array_tb.vvp tb/systolic_array_tb.v rtl/pe.v rtl/systolic_array.v
	cd $(BUILD) && $(VVP) -n systolic_array_tb.vvp
	$(IVERILOG) -g2012 -o $(BUILD)/top_tb.vvp tb/top_tb.v $(RTL)
	cd $(BUILD) && $(VVP) -n top_tb.vvp

random:
	@for n in $(SIZES); do \
	  $(MAKE) --no-print-directory random_one N=$$n || exit 1; \
	done

random_one:
	@mkdir -p $(BUILD)/vec_n$(N)
	$(PYTHON) ref/gen_vectors.py --n $(N) --dw $(DW) --acc $(ACC) --count $(COUNT) --seed $(SEED) --out $(BUILD)/vec_n$(N)
	$(IVERILOG) -g2012 -o $(BUILD)/top_random_n$(N).vvp \
	  -P top_random_tb.ARRAY_SIZE=$(N) -P top_random_tb.DATA_WIDTH=$(DW) \
	  -P top_random_tb.ACC_WIDTH=$(ACC) -P top_random_tb.NUM_CASES=$(NCASES) \
	  tb/top_random_tb.v $(RTL)
	$(VVP) -n $(BUILD)/top_random_n$(N).vvp \
	  +a=$(BUILD)/vec_n$(N)/a.hex +b=$(BUILD)/vec_n$(N)/b.hex +c=$(BUILD)/vec_n$(N)/c.hex

accum:
	bash scripts/run_accum.sh
	DW=8 ACC=26 bash scripts/run_accum.sh
	DW=4 ACC=18 bash scripts/run_accum.sh

dma:
	@mkdir -p $(BUILD)/dma
	$(IVERILOG) -g2012 -o $(BUILD)/dma/sim.vvp tb/dma_tb.v soc/accel_mmio.v $(RTL)
	$(VVP) -n $(BUILD)/dma/sim.vvp

mutants:
	$(PYTHON) scripts/run_mutants.py

clean:
	rm -rf $(BUILD)
