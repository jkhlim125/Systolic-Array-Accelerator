#!/usr/bin/env python3
"""Placement of the full SoC on the ECP5-85F, coloured by block.

Input: build/soc_place/routed.json, written by
  nextpnr-ecp5 --85k --package CABGA381 --lpf-allow-unconstrained \
    --json runs/s5/full/ecp5/soc.json --freq 150 --seed 3 --timing-allow-fail \
    --write build/soc_place/routed.json
(seed 3 is the median-Fmax seed of synth/run_soc.sh; the rerun gives the same
59.42 MHz). Blocks are assigned from the flattened cell name prefix, which
Yosys derives from the driving net, so the split is approximate at the edges.
Writes results/synth/s5_placement.png.
"""
import collections
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
BLOCKS = [("u_soc.core.cpu.", "PicoRV32 CPU", "#8c8c8c"), ("u_soc.core.accel.", "accelerator (array, registers, DMA)", "#2b519c"),
          ("u_soc.ram.", "RAM: block RAM and read muxes", "#a83825")]
KINDS = {"TRELLIS_COMB": ("o", 3), "TRELLIS_FF": ("o", 3), "TRELLIS_RAMW": ("o", 3),
         "DP16KD": ("s", 28), "MULT18X18D": ("D", 26)}

cells = list(json.load(open(ROOT / "build/soc_place/routed.json"))["modules"].values())[0]["cells"]
pts = collections.defaultdict(list)
count = collections.Counter()
for name, c in cells.items():
    if c["type"] not in KINDS:
        continue
    m = re.match(r"X(\d+)/Y(\d+)/", c.get("attributes", {}).get("NEXTPNR_BEL", ""))
    if not m:
        continue
    blk = next((b for p, b, _ in BLOCKS if name.startswith(p)), "bus, I/O and cells named after shared nets")
    jitter = {"A": 0.0, "B": 0.25, "C": 0.5, "D": 0.75}
    slot = re.search(r"SLICE([A-D])", c["attributes"]["NEXTPNR_BEL"])
    x = int(m.group(1)) + (jitter[slot.group(1)] if slot else 0.4)
    pts[(blk, c["type"])].append((x, int(m.group(2))))
    count[blk] += 1

fig, ax = plt.subplots(figsize=(9, 8))
colors = {b: col for _, b, col in BLOCKS} | {"bus, I/O and cells named after shared nets": "#cfcfcf"}
for (blk, typ), xy in sorted(pts.items(), key=lambda kv: kv[0][1] in ("DP16KD", "MULT18X18D")):
    mk, sz = KINDS[typ]
    xs, ys = zip(*xy)
    ax.scatter(xs, ys, s=sz, marker=mk, c=colors[blk], lw=0, alpha=0.9 if sz > 5 else 0.6)
for blk, col in colors.items():
    ax.scatter([], [], s=40, c=col, label=f"{blk}: {count[blk]:,} cells")
ax.scatter([], [], s=40, marker="s", c="#666666", label="squares: block RAM (128)")
ax.scatter([], [], s=40, marker="D", c="#666666", label="diamonds: DSP multipliers (20)")
ax.set_xlim(0, 127); ax.set_ylim(96, 0)
ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values():
    s.set_color("#dddddd")
ax.set_title("Full SoC placed on the ECP5-85F (nextpnr, seed 3, 59.4 MHz)", loc="left", fontsize=11, weight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=2, frameon=False, fontsize=8.5)
fig.tight_layout()
out = ROOT / "results/synth/s5_placement.png"
fig.savefig(out, dpi=150)
print("wrote", out, dict(count))
