#!/usr/bin/env python3
"""Waveform figure: 600 cycles of the RTL SoC from the first array start of
layer 1, CPU-fed vs DMA, drawn from the per-cycle W lines that soc_tb.v prints
under TRACE_DMA (scripts/run_tile_trace.sh). Writes results/soc/bus_waveform.png.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
ROWS = [("CPU: instruction fetch", "#8c8c8c"), ("CPU: write to accelerator", "#0c0d12"),
        ("CPU: read accelerator", "#666666"), ("DMA: read RAM", "#a83825"),
        ("array: start", "#2b519c"), ("array: busy", "#2b519c")]


def load(mode):
    w = [l.split()[1:] for l in open(ROOT / f"build/tile_trace/m{mode}/out.txt") if l.startswith("W ")]
    t0 = int(w[0][0])
    sig = {k: [] for k, _ in ROWS}
    for f in w:
        valid, accel, write, instr, dreq = map(int, f[1:6])   # f[6] is the DMA address (hex)
        dstate, start, busy, done = map(int, f[7:11])
        sig["CPU: instruction fetch"].append(valid and instr)
        sig["CPU: write to accelerator"].append(valid and accel and write)
        sig["CPU: read accelerator"].append(valid and accel and not write)
        sig["DMA: read RAM"].append(dreq)
        sig["array: start"].append(start)
        sig["array: busy"].append(busy)
    return [int(f[0]) - t0 for f in w], sig


fig, axes = plt.subplots(2, 1, figsize=(11, 6.4), sharex=True)
for ax, (mode, name) in zip(axes, [(1, "CPU feeds the array"), (2, "DMA feeds the array")]):
    t, sig = load(mode)
    for r, (k, col) in enumerate(ROWS):
        y = (len(ROWS) - 1 - r) * 1.4
        v = [y + 0.9 * s for s in sig[k]]
        ax.step(t, v, where="post", color=col, lw=1.1)
        ax.fill_between(t, y, v, step="post", color=col, alpha=0.25, lw=0)
        ax.text(-8, y + 0.35, k, ha="right", va="center", fontsize=8.5)
    starts = sum(sig["array: start"])
    ax.set_title(f"{name}: {starts} array starts in 600 cycles", loc="left", fontsize=10, weight="bold")
    ax.set_yticks([]); ax.set_ylim(-0.3, len(ROWS) * 1.4)
    for s in ("left", "right", "top"):
        ax.spines[s].set_visible(False)
axes[1].set_xlabel("cycles from the first layer-1 array start (RTL simulation, batch of 4)")
axes[1].set_xlim(0, 600)
fig.subplots_adjust(left=0.2, right=0.98, top=0.93, bottom=0.1, hspace=0.35)
out = ROOT / "results/soc/bus_waveform.png"
fig.savefig(out, dpi=150)
print("wrote", out)
