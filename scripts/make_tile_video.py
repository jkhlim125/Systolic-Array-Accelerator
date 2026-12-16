#!/usr/bin/env python3
"""Tile video: one batch of 4 MNIST images on the SoC, CPU-fed vs DMA, on one
time axis. Input: build/tile_trace/m{1,2}/out.txt from scripts/run_tile_trace.sh
(X lines = array starts with keep_acc; P line = phase cycles of the batch).

Each panel shows the 16 output tiles of layer 1 (4 images x 64 hidden values,
4x4 per tile) and the 3 tiles of layer 2. A tile fills as its K-tiles are
accumulated (196 for layer 1, 16 for layer 2). The bar under it is the batch
timeline split into the firmware phases, with a cursor at the current cycle.

Writes results/video/tiles_cpufed_vs_dma.{mp4,gif} and _poster.png.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parent.parent
L1_TILES, L1_K, L2_TILES, L2_K = 16, 196, 3, 16
PHASES = [("input shift", "#9aa5b1"), ("layer 1", "#1f5fa8"), ("bias/ReLU/requant", "#e0a030"), ("layer 2", "#c4512b")]


def load(mode):
    starts, phases = [], None
    for line in open(ROOT / f"build/tile_trace/m{mode}/out.txt"):
        t = line.split()
        if t and t[0] == "X":
            starts.append((int(t[1]), int(t[2])))
        elif t and t[0] == "P":
            phases = [int(x, 16) for x in t[1:5]]
    assert len(starts) == L1_TILES * L1_K + L2_TILES * L2_K, len(starts)
    t0 = starts[0][0] - phases[0]               # batch start: first array start minus input phase
    tile, ev = -1, []
    for c, keep in starts:
        if not keep:
            tile += 1
        ev.append((c - t0, tile))
    return ev, phases


data = {m: load(m) for m in (1, 2)}
T = max(sum(p) for _, p in data.values())
NF = 150
times = [T * k / (NF - 1) for k in range(NF)]

fig, axes = plt.subplots(2, 1, figsize=(10, 5.6))
panels = []
for ax, (mode, name) in zip(axes, [(1, "CPU feeds the array"), (2, "DMA feeds the array")]):
    ev, ph = data[mode]
    ax.set_xlim(-0.5, 21.5); ax.set_ylim(-2.6, 1.6); ax.axis("off")
    fills = []
    for i in range(L1_TILES + L2_TILES):
        x = i if i < L1_TILES else i + 1.5
        ax.add_patch(Rectangle((x, 0), 0.9, 0.9, fc="#eef2f7", ec="#33475b", lw=0.8))
        fills.append(ax.add_patch(Rectangle((x, 0), 0.9, 0, fc="#1f5fa8" if i < L1_TILES else "#c4512b", ec="none")))
    ax.text(7.5, 1.15, "layer 1: 16 output tiles x 196 K-tiles", ha="center", fontsize=8)
    ax.text(18.5, 1.15, "layer 2: 3 x 16", ha="center", fontsize=8)
    ax.text(-0.5, 1.45, name, fontsize=10, weight="bold")
    x0 = 0
    for (pn, col), d in zip(PHASES, ph):
        w = 21 * d / T
        ax.add_patch(Rectangle((x0, -1.4), w, 0.5, fc=col, ec="none"))
        x0 += w
    ax.add_patch(Rectangle((0, -1.4), 21, 0.5, fc="none", ec="#999", lw=0.6))
    cur = ax.plot([0, 0], [-1.55, -0.75], color="black", lw=1.5)[0]
    lab = ax.text(21, -2.2, "", ha="right", fontsize=8)
    panels.append((ev, ph, fills, cur, lab))

for (pn, col) in PHASES:
    axes[1].plot([], [], color=col, lw=6, label=pn)
axes[1].legend(loc="lower left", bbox_to_anchor=(0, -0.08), ncol=4, fontsize=8, frameon=False)
title = fig.suptitle("", fontsize=10)


def draw(k):
    t = times[k]
    for ev, ph, fills, cur, lab in panels:
        cnt = [0] * (L1_TILES + L2_TILES)
        for c, tile in ev:
            if c > t:
                break
            cnt[tile] += 1
        for i, f in enumerate(fills):
            f.set_height(0.9 * cnt[i] / (L1_K if i < L1_TILES else L2_K))
        total = sum(ph)
        cur.set_xdata([21 * min(t, total) / T] * 2)
        lab.set_text(f"{min(t, total) / 1e3:,.0f}k cycles" + ("   done" if t >= total else ""))
    title.set_text("MNIST MLP, one batch of 4 images on the PicoRV32 SoC (RTL simulation, same time axis)\n"
                   f"t = {t / 1e3:,.0f}k cycles")
    return []


order = list(range(NF)) + [NF - 1] * 8
ani = animation.FuncAnimation(fig, lambda k: draw(order[k]), frames=len(order), interval=80)
out = ROOT / "results/video/tiles_cpufed_vs_dma"
ani.save(str(out) + ".mp4", writer=animation.FFMpegWriter(fps=12, bitrate=1200))
ani.save(str(out) + ".gif", writer=animation.PillowWriter(fps=12))
poster = next(k for k in range(NF) if times[k] >= sum(data[2][1]))   # first frame after DMA is done
draw(poster); fig.savefig(str(out) + "_poster.png", dpi=130)
print("wrote", out, "T", T, "poster frame", poster, {m: sum(p) for m, (_, p) in data.items()})
