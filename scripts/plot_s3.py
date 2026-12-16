#!/usr/bin/env python3
"""Bottleneck bars from results/soc/s3_results.jsonl.

One bar per (mode, batch): cycles per image split into the firmware phases
(input shift, layer-1 matmul, bias/ReLU/requantize, layer-2 matmul), linear
scale, with the speed-up over CPU-only written above each bar.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
rows = [json.loads(l) for l in open(ROOT / "results" / "soc" / "s3_results.jsonl")]
MODE = {0: "CPU only\n(optimized C)", 1: "CPU feeds array", 2: "DMA feeds array"}
PH = [("input", "input shift", "#9aa5b1"), ("layer1", "layer 1 (784x64)", "#1f5fa8"),
      ("requant", "bias/ReLU/requant", "#e0a030"), ("layer2", "layer 2 (64x12)", "#c4512b")]

rows.sort(key=lambda r: (r["mode"], r["batch"]))
base = {r["batch"]: r["check"]["cycles_per_image"] for r in rows if r["mode"] == 0}
fig, ax = plt.subplots(figsize=(10, 4.8))
labels = []
for x, r in enumerate(rows):
    ph = r["check"]["phase_cycles_per_image"]
    bottom = 0
    for key, name, color in PH:
        ax.bar(x, ph[key], bottom=bottom, color=color, label=name if x == 0 else None, width=0.7)
        bottom += ph[key]
    sp = base[r["batch"]] / r["check"]["cycles_per_image"]
    ax.text(x, bottom * 1.02, f"{r['check']['cycles_per_image'] / 1e3:.0f}k\n{sp:.1f}x",
            ha="center", va="bottom", fontsize=8)
    labels.append(f"{MODE[r['mode']]}\nbatch {r['batch']}")
ax.set_xticks(range(len(rows)))
ax.set_xticklabels(labels, fontsize=8)
ax.set_ylabel("cycles per image (PicoRV32 SoC, N=4)")
ax.set_ylim(0, max(r["check"]["cycles_per_image"] for r in rows) * 1.18)
ax.legend(fontsize=8, loc="upper right")
ax.set_title("MNIST MLP 784-64-10 (8-bit) on the SoC: where the cycles go; "
             "labels: cycles/image and speed-up vs optimized CPU-only C", fontsize=10)
ax.grid(axis="y", alpha=0.3)
fig.tight_layout()
out = ROOT / "results" / "soc" / "s3_bottleneck.png"
fig.savefig(out, dpi=130)
print("wrote", out)
