#!/usr/bin/env python3
"""Placement on the chip, N = 4 next to N = 16 (ECP5-85F, 4-bit, DSP off).

Reads nextpnr's --placed-svg output from the S1 runs (runs/ is not
committed; rerun synth/run_one.py for those two configurations to
regenerate it). In that SVG, filled red rectangles are placed cells and grey
outlines are free sites. Writes results/synth/s1_placement.png.
"""
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
RUNS = [("N = 4", "s1_ecp5-85f_n4_dw4_dsp0"), ("N = 16", "s1_ecp5-85f_n16_dw4_dsp0")]
RECT = re.compile(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" stroke="([^"]+)" fill="([^"]+)"')


def load(path):
    free_x, free_y, used_x, used_y = [], [], [], []
    for m in RECT.finditer(path.read_text()):
        x, y, w, h = (float(v) for v in m.group(1, 2, 3, 4))
        cx, cy = x + w / 2, y + h / 2
        if m.group(6) == "none" and m.group(5) == "#808080":
            free_x.append(cx); free_y.append(cy)
        elif m.group(6) != "none" and m.group(6) != "#fff":
            used_x.append(cx); used_y.append(cy)
    return free_x, free_y, used_x, used_y


fig, axes = plt.subplots(1, 2, figsize=(12, 4.9))
for ax, (title, run) in zip(axes, RUNS):
    fx, fy, ux, uy = load(ROOT / "runs/s1/results" / run / "placed.svg")
    ax.scatter(fx, fy, s=0.25, c="#dfe4ea", marker="s", linewidths=0, rasterized=True)
    ax.scatter(ux, uy, s=0.6, c="#c4512b", marker="s", linewidths=0, rasterized=True)
    ax.set_title(f"{title}: {len(ux):,} sites used (LUT and FF)", fontsize=10)
    ax.invert_yaxis(); ax.set_aspect("equal"); ax.axis("off")
fig.suptitle("Placement on ECP5-85F (4-bit, DSP off, nextpnr): red = used site, grey = free site", fontsize=11)
fig.tight_layout()
out = ROOT / "results" / "synth" / "s1_placement.png"
fig.savefig(out, dpi=150)
print("wrote", out)
