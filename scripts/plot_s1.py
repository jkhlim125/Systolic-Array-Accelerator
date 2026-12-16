#!/usr/bin/env python3
"""Plot S1 cost curves from results/synth/s1_results.csv.

One panel per FPGA family (LUT counts are not comparable across families:
ECP5 counts LUT4 slices that Yosys combines into wider LUTs). Lines are
8-bit / 4-bit x DSP on / off. Hollow markers: the configuration does not fit
the smallest device that was tried. The device capacity is drawn as a dashed
line. A second row shows the median Fmax over seeds with a min-max bar.
"""

import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "results" / "synth" / "s1_results.csv"
OUT = ROOT / "results" / "synth" / "s1_curves.png"

CAP = {"up5k": 5280, "ecp5-25f": 24288, "ecp5-85f": 83640}  # LUT4 per device
PANELS = [("iCE40 UP5K", ["up5k"]), ("ECP5 (25F / 85F)", ["ecp5-25f", "ecp5-85f"])]
STYLE = {(8, 1): ("#1f5fa8", "-"), (8, 0): ("#1f5fa8", "--"),
         (4, 1): ("#c4512b", "-"), (4, 0): ("#c4512b", "--")}

rows = list(csv.DictReader(open(CSV)))
by = defaultdict(list)
for r in rows:
    by[(r["device"], int(r["dw"]), int(r["dsp"]), int(r["n"]))].append(r)

fig, axes = plt.subplots(2, 2, figsize=(10, 7), sharex=True)
for col, (title, devs) in enumerate(PANELS):
    ax, axf = axes[0, col], axes[1, col]
    for (dw, dsp), (color, ls) in STYLE.items():
        ns, luts, fit = [], [], []
        fx, fy, flo, fhi = [], [], [], []
        for n in (2, 4, 8, 16):
            g = [r for d in devs for r in by.get((d, dw, dsp, n), [])]
            if not g:
                continue
            ns.append(n)
            luts.append(int(g[0]["lut"]))
            fit.append(any(r["status"] == "ok" for r in g))
            # Fmax: smallest device where it fits.
            for d in devs:
                fm = [float(r["fmax_mhz"]) for r in by.get((d, dw, dsp, n), [])
                      if r["status"] == "ok" and r["fmax_mhz"]]
                if fm:
                    fx.append(n); fy.append(statistics.median(fm))
                    flo.append(min(fm)); fhi.append(max(fm))
                    break
        label = f"{dw}-bit, DSP {'on' if dsp else 'off'}"
        ax.plot(ns, luts, ls, color=color, label=label)
        for n, l, ok in zip(ns, luts, fit):
            ax.plot(n, l, "o", color=color, mfc=color if ok else "white")
        if fx:
            axf.errorbar(fx, fy, yerr=[[y - lo for y, lo in zip(fy, flo)],
                                       [hi - y for y, hi in zip(fy, fhi)]],
                         fmt="o" + ls, color=color, capsize=3, label=label)
    for d in devs:
        ax.axhline(CAP[d], color="grey", ls=":", lw=1)
        ax.text(2, CAP[d] * 1.08, f"{d} LUTs", color="grey", fontsize=8)
    ax.set_yscale("log")
    ax.set_title(title)
    ax.set_ylabel("LUT4 (core, Yosys)")
    axf.set_ylabel("Fmax MHz (nextpnr, median of 3 seeds)")
    axf.set_xlabel("array size N (N x N PEs)")
    axf.set_xscale("log", base=2)
    axf.set_xticks([2, 4, 8, 16]); axf.set_xticklabels(["2", "4", "8", "16"])
    ax.grid(alpha=0.3); axf.grid(alpha=0.3)
axes[0, 0].legend(fontsize=8)
fig.suptitle("Systolic array cost vs size (hollow marker: does not fit)", fontsize=11)
fig.tight_layout()
fig.savefig(OUT, dpi=130)
print("wrote", OUT)
