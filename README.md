# Systolic Array Accelerator

**Portfolio page:** https://jkhlim125.github.io/project-systolic.html

A parameterized systolic array for matrix multiplication in Verilog, costed on FPGAs and built into a small system: a PicoRV32 RISC-V CPU runs an 8-bit MNIST network (784–64–10 MLP) and hands both matrix products to a 4×4 array, either feeding it itself or through a DMA engine. Everything is checked bit for bit against a Python integer model, synthesized and placed with the open toolchain (Yosys, nextpnr) on three Lattice FPGAs, and measured in cycle-accurate simulation. Nothing ran on a board.

## Results

| Stage | What was done | Result |
|---|---|---|
| S0 Verification | Self-checking random and edge-case regression at N = 2, 4, 8; mutation check | 508 runs per size match the reference; all 5 mutants caught; one product takes 3N + 1 cycles |
| S1 FPGA cost | 48 configurations: N = 2–16, 8/4-bit, DSP on/off, ECP5-25F, ECP5-85F, iCE40 UP5K | Without DSP, 8-bit costs about 2.8× the logic cells of 4-bit; with DSP 1.3–1.4×. N = 16 fits only the ECP5-85F at 4-bit, DSP off |
| S2 Model | MLP trained in NumPy, quantization-aware tuning, bit-exact integer model | MNIST test accuracy 97.40% (8-bit) and 96.52% (4-bit); float 97.43% |
| S3–S4 SoC | PicoRV32 + RAM + array; CPU-fed and DMA modes, batches 1/4/16 | Batch 4: CPU-fed 1.99×, DMA 15.3× faster than optimized C on the CPU; every output matches the integer model |
| S5 Chip | Full SoC and CPU-only SoC through place-and-route, gate-level simulation | ECP5-85F: 6,334 logic cells, 59.4 MHz (CPU only: 2,734 cells, 71.6 MHz). Estimated 1.09 ms vs 13.8 ms per image at batch 4 |

### S1: cost of the array

Placed logic cells (nextpnr) on the ECP5-85F:

| N | 8-bit, DSP off | 4-bit, DSP off | 8-bit, DSP on | 4-bit, DSP on |
|---|---|---|---|---|
| 2 | 2,504 | 950 | 553 | 431 |
| 4 | 9,531 | 3,426 | 1,824 | 1,328 |
| 8 | 37,493 | 12,979 | 6,753 | 4,722 |
| 16 | does not fit | 42,841 | does not fit (256 DSP) | does not fit (256 DSP) |

For N = 16, 4-bit, DSP off, only placement seed 2 finished within the 60-minute limit (95.3 MHz). The array's ports outnumber the chip's pins, so cell counts come from the bare core and Fmax from a version with a serial input wrapper (`synth/pnr_wrapper.v`). All rows, including the other two devices, are in `results/synth/s1_results.csv`.

![Cost curves](results/synth/s1_curves.png)
![Placement on the ECP5-85F, N = 4 vs N = 16](results/synth/s1_placement.png)

### S2: integer model

`ref/mlp.py` trains the network and writes the integer model used everywhere else. Inputs are pixels shifted right by one; weights are symmetric signed; the hidden layer is requantized as `h = min((max(z, 0) · mult + 2^23) >> 24, 127)`; the class is the argmax with ties going to the lowest index. Accuracies and the accumulator width each model needs (20 bits for 8-bit, 12 for 4-bit) are in `model/accuracy.json`.

### S3–S4: where the cycles go

![SoC block diagram](results/soc/soc_diagram.png)

`results/video/classify.mp4`: the first 12 MNIST test images classified by the firmware in all three modes on one cycle axis (11 of 12 correct, same answers in every mode).

Cycles per image, RTL simulation (Verilator) of the whole SoC, 200 test images per setting, 0 mismatches:

| Mode | Batch 1 | Batch 4 | Batch 16 |
|---|---|---|---|
| CPU only (optimized C) | 1,282,979 | 989,666 | 989,510 |
| CPU feeds the array | 1,801,615 (0.71×) | 497,832 (1.99×) | 497,665 (1.99×) |
| DMA feeds the array | 108,407 (11.8×) | 64,812 (15.3×) | 64,641 (15.3×) |

The 4×4 array processes four images at once, one per row, so batch 1 uses a quarter of it. With the CPU feeding the array, 89% of the time is still layer 1. With DMA at batch 4, layer 1 drops to 28%; shifting the input pixels (48%) and requantizing (21%) on the CPU take most of the rest. The CPU-only baseline uses 2×4 register blocking and 32-bit weight loads; replacing a plain triple loop with it cut the DMA speed-up from 31× to 15×. The 4-bit model runs on the same SoC with the same cycle counts (`results/soc/s3_results_int4.jsonl`).

![Cycles per image by phase](results/soc/s3_bottleneck.png)

![600 cycles of bus and array signals, CPU-fed vs DMA](results/soc/bus_waveform.png)

In 600 cycles from the first layer-1 start, the CPU-fed array starts twice; with DMA it starts 35 times while the CPU only polls the status register.

`results/video/tiles_cpufed_vs_dma.mp4` shows one batch in both modes on the same time axis; `results/video/wavefront_n8.mp4` shows one 8×8 product cycle by cycle.

### S5: on a chip

| ECP5-85F, 3 seeds | Full SoC | CPU-only SoC |
|---|---|---|
| Logic cells (placed) | 6,334 | 2,734 |
| Flip-flops | 3,240 | 753 |
| DSP | 20 | 4 |
| RAM blocks | 128 | 64 |
| Fmax, median (range) | 59.42 MHz (57.6–62.4) | 71.63 MHz (70.3–73.0) |

![Full SoC placed on the ECP5-85F](results/synth/s5_placement.png)

The synthesized SoCs have 128 KB of RAM (firmware, weights and one batch); the DMA's second read port doubles the block RAMs to 128. RTL simulations use 512 KB so that 200 images fit in one run. Neither SoC fits the ECP5-25F (too few RAM blocks) or the iCE40 UP5K. Dividing simulated cycles by each design's own Fmax gives, at batch 4, 13.8 ms per image on the CPU alone, 8.4 ms CPU-fed and 1.09 ms with DMA (12.7×; `results/soc/s5_inference_estimate.json`). These are estimates, not board measurements. Gate-level simulation of the synthesized netlists (ECP5 DSP off, iCE40 DSP on; 4 images, DMA mode) gave the same outputs and cycle counts as the RTL.

## Layout

```
rtl/        PE, array, controller, input loader, output collector, top (parameters N, DATA_WIDTH, ACC_WIDTH)
tb/         directed, random, accumulator and DMA testbenches; trace_tb.v for the wavefront video
ref/        gen_vectors.py, gen_accum.py (test vectors); mlp.py (training and the integer model)
model/      mlp_int8.npz, mlp_int4.npz, accuracy.json
synth/      run_one.py (S1, one configuration), run_soc.sh (S5), wrappers for synthesis and place-and-route
soc/        soc.v, accel_mmio.v (registers + DMA), soc_tb.v, make_mem.py, check_output.py, run_s3.sh
fw/         firmware: start.S, hw.c, mlp.c (CPU-only, CPU-fed and DMA paths)
scripts/    mutation check, gate-level runs, S5 estimate, plots, videos (run_classify_demo.sh, run_tile_trace.sh feed them), export for the portfolio page
third_party/picorv32/   PicoRV32, unmodified (ISC licence, see the file header and SOURCE.txt)
results/    CSV/JSON results, figures and videos used above
```

## Run

Tools: Icarus Verilog for S0; [oss-cad-suite](https://github.com/YosysHQ/oss-cad-suite-build) (Yosys, nextpnr, Verilator) and the xPack `riscv-none-elf-gcc` for S1–S5, both expected under `~/tools`; Python with NumPy and Matplotlib. MNIST goes in `data/mnist/` (the four `*-ubyte.gz` files).

```bash
make test        # S0: directed, random (N=2,4,8) and accumulator-width tests; also run in CI
make mutants     # S0: mutation check
python synth/run_one.py --n 4 --dw 8 --dsp 0 --device ecp5-85f --name n4_dw8_dsp0_85f   # S1, one configuration
python ref/mlp.py                # S2: train, quantize, write model/
soc/run_s3.sh                    # S3: CPU only and CPU-fed; MODES="2" for DMA, MODEL=model/mlp_int4.npz for 4-bit
synth/run_soc.sh                 # S5: synthesis and place-and-route of both SoCs
python scripts/estimate_s5.py    # S5: ms-per-image estimate
scripts/soc_gate_sim.sh          # gate-level simulation of a synthesized SoC
```

The S1 sweep was run as a queue of `run_one.py` calls, one configuration at a time.

## Limits

- Cycle counts come from RTL simulation and times are estimates from post-route Fmax; no board was used.
- The CPU-only baseline is one hand-optimized C routine. A better baseline would lower the speed-ups.
- SoC runs were checked on 200 test images per setting; model accuracy is from the Python integer model on all 10,000.
- Gate-level simulation covered four images in one mode on two netlists.
- The 4-bit model runs on the 8-bit array: it shows accuracy, not the smaller hardware of S1.
- Yosys 0.72 hits an internal assertion while extracting PicoRV32's state machine. `synth/run_soc.sh` splits synthesis and disables FSM extraction for that one register; PicoRV32 itself is unchanged.
