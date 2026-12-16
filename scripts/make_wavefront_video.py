#!/usr/bin/env python3
"""Wavefront video from a per-cycle trace of tb/trace_tb.v.

Each frame is one clock cycle of one N x N run. A cell's shade is how many
multiply-accumulates that PE has done so far (0..N); a cell with a red
outline fires in this cycle. The bars on the left and top show which A rows
and B columns carry valid data into the array this cycle.

Usage: scripts/make_wavefront_video.py <trace.txt> <N> <out_prefix>
Writes <out_prefix>.mp4, <out_prefix>.gif and <out_prefix>_poster.png.
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation
from matplotlib.patches import Rectangle

trace, N, prefix = sys.argv[1], int(sys.argv[2]), sys.argv[3]
STATE = ["IDLE", "LOAD", "STREAM", "DRAIN", "COLLECT", "DONE"]
rows = []
for line in open(trace):
    t = line.split()
    rows.append(dict(cyc=int(t[0]), state=int(t[1]), av=int(t[2], 16), bv=int(t[3], 16), fire=int(t[4], 16)))

done = [0] * (N * N)
frames = []
for r in rows:
    for i in range(N * N):
        if r["fire"] >> i & 1:
            done[i] += 1
    frames.append((r, list(done)))

cmap = plt.get_cmap("Blues")
fig, ax = plt.subplots(figsize=(6.4, 6.8))
ax.set_xlim(-1.6, N + 0.2); ax.set_ylim(N + 0.2, -1.9); ax.set_aspect("equal"); ax.axis("off")
cells, outs, avb, bvb = [], [], [], []
for i in range(N):
    for j in range(N):
        cells.append(ax.add_patch(Rectangle((j, i), 0.92, 0.92, fc=cmap(0.05), ec="none")))
        outs.append(ax.add_patch(Rectangle((j - 0.03, i - 0.03), 0.98, 0.98, fc="none", ec="none", lw=2.2)))
for i in range(N):
    avb.append(ax.add_patch(Rectangle((-1.3, i + 0.15), 0.9, 0.62, fc="#eee", ec="none")))
    bvb.append(ax.add_patch(Rectangle((i + 0.15, -1.3), 0.62, 0.9, fc="#eee", ec="none")))
ax.text(-0.85, -0.6, "A\nrows", ha="center", va="center", fontsize=8)
ax.text(N / 2, -1.75, "B columns", ha="center", va="center", fontsize=8)
title = ax.text(N / 2, N + 0.05, "", ha="center", va="top", fontsize=10)
ax.set_title(f"{N}x{N} systolic array, one run (RTL simulation trace)\n"
             f"shade = MACs done by the PE so far (0..{N})\nred outline = MAC this cycle, red bar = valid input", fontsize=9)


def draw(k):
    r, d = frames[k]
    for i in range(N * N):
        cells[i].set_facecolor(cmap(0.08 + 0.85 * d[i] / N))
        outs[i].set_edgecolor("#c4512b" if r["fire"] >> i & 1 else "none")
    for i in range(N):
        avb[i].set_facecolor("#c4512b" if r["av"] >> i & 1 else "#eee")
        bvb[i].set_facecolor("#c4512b" if r["bv"] >> i & 1 else "#eee")
    title.set_text(f"cycle {r['cyc']:2d}   {STATE[r['state']]}   "
                   f"PEs firing: {bin(r['fire']).count('1')}")
    return cells + outs + avb + bvb + [title]


# hold the last frame a little longer
order = list(range(len(frames))) + [len(frames) - 1] * 4
ani = animation.FuncAnimation(fig, lambda k: draw(order[k]), frames=len(order), interval=450, blit=False)
ani.save(prefix + ".mp4", writer=animation.FFMpegWriter(fps=2.2, bitrate=900))
ani.save(prefix + ".gif", writer=animation.PillowWriter(fps=2.2))
peak = max(range(len(frames)), key=lambda k: bin(frames[k][0]["fire"]).count("1"))
draw(peak); fig.savefig(prefix + "_poster.png", dpi=130)
print("wrote", prefix + ".mp4", prefix + ".gif", prefix + "_poster.png", "frames", len(frames), "peak cycle", peak)
