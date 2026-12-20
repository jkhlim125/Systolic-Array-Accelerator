#!/usr/bin/env python3
"""SoC block diagram: CPU, RAM (two ports), accelerator (registers, DMA, 4x4
array), and the data path of one DMA job. Writes results/soc/soc_diagram.png.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

ROOT = Path(__file__).resolve().parent.parent
fig, ax = plt.subplots(figsize=(10, 5.2))
ax.set_xlim(0, 100); ax.set_ylim(0, 54); ax.axis("off")


def box(x, y, w, h, title, sub="", fc="#eef2f7", ec="#33475b"):
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=1.4))
    ax.text(x + w / 2, y + h - 2.2, title, ha="center", va="top", fontsize=10, weight="bold")
    if sub:
        ax.text(x + w / 2, y + h - 6, sub, ha="center", va="top", fontsize=7.5, color="#33475b")


def arrow(x0, y0, x1, y1, text="", color="#33475b", dx=0, dy=1.2, both=False):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="<|-|>" if both else "-|>",
                                 mutation_scale=12, color=color, lw=1.6))
    if text:
        ax.text((x0 + x1) / 2 + dx, (y0 + y1) / 2 + dy, text, ha="center", fontsize=7.5, color=color)


box(3, 30, 22, 18, "PicoRV32", "RV32IM, fast multiplier,\nno divider\nfirmware in C")
box(3, 4, 22, 18, "RAM", "port A: CPU read/write\nport B: DMA read\nweights, images, buffers")
box(38, 4, 59, 44, "Accelerator", "", fc="#f7f9fb")
box(41, 30, 17, 14, "Registers", "A, B tiles\nCTRL/STATUS\nC results")
box(41, 8, 17, 16, "DMA", "per K-tile: read 4 A rows\n+ 4 B rows, start array,\nprefetch next tile")
box(66, 12, 28, 32, "4x4 systolic array", "8-bit x 8-bit, 32-bit acc\nkeep_acc: accumulate\nacross K-tiles", fc="#e3edf9")
for i in range(4):
    for j in range(4):
        ax.add_patch(Rectangle((70 + j * 5.2, 14 + i * 4.6), 4, 3.6, fc="#1f5fa8", ec="white", alpha=0.85))

arrow(14, 30, 14, 22, "bus", dx=-4, dy=0, both=True)
arrow(25, 40, 41, 40, "", both=True)
ax.text(31.5, 41.5, "CPU-fed:\nwrite A/B,\nstart, read C", ha="center", va="bottom", fontsize=7.5, color="#33475b")
arrow(25, 34, 41, 20, "", color="#c4512b")
ax.text(26, 17.5, "DMA job:\naddresses, strides,\n196 K-tiles", fontsize=7.5, color="#c4512b")
arrow(25, 12, 41, 12, "port B: tile rows", color="#c4512b", dy=1.2)
arrow(58, 37, 66, 37, "", both=True)
arrow(58, 16, 66, 16, "", color="#c4512b")
ax.text(50, 51.5, "PicoRV32 SoC with the systolic-array accelerator (N = 4)", ha="center", fontsize=11, weight="bold")
ax.text(50, 0.8, "Dark: CPU-fed path.  Red: DMA path.  Input shift, bias/ReLU/requantize "
        "and argmax stay on the CPU in every mode.", ha="center", fontsize=7.5, color="#555")
fig.tight_layout()
out = ROOT / "results" / "soc" / "soc_diagram.png"
fig.savefig(out, dpi=150)
print("wrote", out)
