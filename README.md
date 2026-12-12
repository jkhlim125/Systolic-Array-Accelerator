# Systolic Array Accelerator

**Portfolio page:** https://jkhlim125.github.io/project-systolic.html

A 4×4 systolic array for matrix multiplication, written in Verilog. Each testbench run writes a cycle-by-cycle trace file (`data/trace.csv`), and a Python script turns that trace into plots of what every processing element (PE) does in each cycle. The design is a cycle-accurate reference and has not been tuned for speed.

## Result

All four testbench cases pass in simulation with Icarus Verilog. The testbench compares the array output with reference products for identity, small-value, signed and zero matrices.

In the trace, the multiply-accumulate (MAC) activity moves across the array as a diagonal wavefront. The trace stores, for each cycle, a 16-bit mask with one bit per PE that performs a MAC. In the first cycles of a run the mask reads `0001 → 0013 → 0137 → 137f → 37fe → 7fec → fec8`, so the active PEs spread from one corner to the opposite one.

![MAC activity across the 16 PEs](results/heatmap.png)

The figure is built from `data/trace.csv`. The two figures below show the controller states and the partial sums of the PEs over time:

| Controller states | Partial sums |
|---|---|
| ![Controller FSM](results/controller.png) | ![Partial sums](results/psum.png) |

The controller moves through `IDLE → LOAD → STREAM → DRAIN → COLLECT → DONE`. A PE adds a product to its partial sum only when its enable signal and both operand-valid flags are high.

## Latency

The saved trace holds four runs. Each run takes 13 cycles from the controller's `busy` signal rising to `done` rising. The plotting script compares this with a baseline of 12 cycles, which it sets as a constant, 3N for N = 4. It labels the one-cycle difference "control overhead".

![Observed latency against the 12-cycle baseline](results/latency.png)

The 12 is not measured from another design. The 13 cycles also cover the whole controller transaction (load, stream, drain, collect), which is a different quantity from the time the array spends computing. Comparing this number with another design needs the start and end events to be aligned first.

## Architecture

Matrix A enters row by row and matrix B column by column. A loader delays the rows and columns so that matching operands meet in the right PE. Each PE forwards A to the right and B downward through registers, and keeps its own partial sum. After the last operands have passed through, the controller collects the 16 partial sums.

The default configuration uses signed 8-bit inputs and 24-bit accumulators. Array size and data widths are Verilog parameters.

```
rtl/
  pe.v                 MAC and operand forwarding, gated by enable and valid flags
  systolic_array.v     2D PE grid
  controller.v         FSM: IDLE, LOAD, STREAM, DRAIN, COLLECT, DONE
  input_loader.v       skews the input streams
  output_collector.v   collects the 16 partial sums
  top.v                top level
tb/
  pe_tb.v, systolic_array_tb.v, top_tb.v   write the VCD and trace.csv
python/
  plot_accelerator.py  reads trace.csv and draws the plots
data/
  trace.csv            cycle, state, per-PE MAC mask, partial sums (hex)
results/               figures used above
```

## Run

```bash
iverilog -g2005 -Wall -o sim tb/top_tb.v rtl/top.v rtl/controller.v \
  rtl/input_loader.v rtl/output_collector.v rtl/systolic_array.v rtl/pe.v
vvp sim                              # writes top_tb.vcd and trace.csv
python3 python/plot_accelerator.py   # writes plots/ (the PNGs under results/ are saved copies)
```

## Limits

- Results come from RTL simulation only. FPGA resources, clock frequency and board performance were not measured.
- The 13-versus-12 comparison depends on a baseline that the plotting script sets by hand; see Latency above.
- Four test matrices are covered, not a randomized or exhaustive set.
