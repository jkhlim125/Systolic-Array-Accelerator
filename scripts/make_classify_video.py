#!/usr/bin/env python3
"""Classification video: the first 12 MNIST test images on the RTL SoC in three
modes, on one cycle axis. A batch's four predictions appear when the firmware
finishes that batch (B line: compute cycles of the batch, from rdcycle).
Predictions are the firmware's own output (I lines); every run was checked
against the integer model by scripts/run_classify_demo.sh.

Writes results/video/classify.{mp4,gif} and classify_poster.png.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ref"))
import mlp  # noqa: E402

N = 12
MODES = [(0, "CPU only (optimized C)"), (1, "CPU feeds the array"), (2, "DMA feeds the array")]
OK, BAD, BAR = "#007439", "#a83825", "#2b519c"


def load(mode):
    ends, preds, t = [], {}, 0
    for line in open(ROOT / f"build/classify/m{mode}/out.txt"):
        f = line.split()
        if f and f[0] == "B":
            t += int(f[3], 16)
            ends.append((int(f[1], 16), int(f[2], 16), t))
        elif f and f[0] == "I":
            preds[int(f[1], 16)] = int(f[2], 16)
    done = {}
    for i0, nb, t_end in ends:
        for i in range(i0, i0 + nb):
            done[i] = t_end
    assert len(preds) == N and len(done) == N
    return preds, done, t


_, _, xte, yte = mlp.load_mnist()
runs = {m: load(m) for m, _ in MODES}
T = max(r[2] for r in runs.values())
NF = 160
times = [T * k / (NF - 1) for k in range(NF)]

fig = plt.figure(figsize=(10, 5.6))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 100); ax.set_ylim(0, 56); ax.axis("off")
ax.text(3, 53, "First 12 MNIST test images on the RTL SoC, batches of 4", fontsize=12, weight="bold", va="top")
ax.text(3, 49.6, "Predictions printed by the firmware; green = correct, red = wrong. Same cycle axis for all three.",
        fontsize=9, color="#666666", va="top")
clock = ax.text(97, 53, "", fontsize=12, ha="right", va="top", family="monospace")
rows = []
for r, (mode, name) in enumerate(MODES):
    y = 36 - r * 15
    ax.text(3, y + 8.6, name, fontsize=10, weight="bold")
    cells = []
    for i in range(N):
        x = 3 + i * 6.2
        ax.imshow(xte[i].reshape(28, 28), cmap="gray", extent=(x, x + 5.6, y + 1, y + 6.6), zorder=1)
        box = ax.add_patch(Rectangle((x, y + 1), 5.6, 5.6, fill=False, lw=2.2, ec="none", zorder=2))
        lab = ax.text(x + 2.8, y + 0.2, "", ha="center", va="top", fontsize=11, weight="bold")
        cells.append((box, lab))
    ax.add_patch(Rectangle((79, y + 1.8), 18, 2.6, fc="#f3f3f3", ec="none"))
    bar = ax.add_patch(Rectangle((79, y + 1.8), 0, 2.6, fc=BAR, ec="none"))
    note = ax.text(79, y + 5.6, "", fontsize=9)
    rows.append((mode, cells, bar, note))
ax.set_xlim(0, 100); ax.set_ylim(0, 56)


def draw(k):
    t = times[k]
    clock.set_text(f"{t / 1e6:5.2f} M cycles")
    for mode, cells, bar, note in rows:
        preds, done, total = runs[mode]
        for i, (box, lab) in enumerate(cells):
            if done[i] <= t:
                good = preds[i] == yte[i]
                box.set_edgecolor(OK if good else BAD)
                lab.set_text(str(preds[i])); lab.set_color(OK if good else BAD)
            else:
                box.set_edgecolor("none"); lab.set_text("")
        bar.set_width(18 * min(t, total) / total)
        n = sum(done[i] <= t for i in range(N))
        note.set_text(f"{n}/12 done" + (f" at {total / 1e3:,.0f}k cycles" if t >= total else ""))
    return []


order = list(range(NF)) + [NF - 1] * 18
ani = animation.FuncAnimation(fig, lambda k: draw(order[k]), frames=len(order), interval=80)
out = ROOT / "results/video/classify"
ani.save(str(out) + ".mp4", writer=animation.FFMpegWriter(fps=12, bitrate=1500))
ani.save(str(out) + ".gif", writer=animation.PillowWriter(fps=12))
poster = next(k for k in range(NF) if times[k] >= runs[2][2])
draw(poster); fig.savefig(str(out) + "_poster.png", dpi=130)
wrong = [(i, runs[0][0][i], int(yte[i])) for i in range(N) if runs[0][0][i] != yte[i]]
print("totals", {m: r[2] for m, r in runs.items()}, "wrong (index, pred, label)", wrong,
      "same preds in all modes", all(runs[m][0] == runs[0][0] for m in runs))
