#!/usr/bin/env python3
"""Summarize results/synth/s1_results.csv: one line per configuration.

Resource counts come from the core synthesis (same for every seed). Fmax is
the median over seeds that placed and routed, with min-max range.
"""

import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else
            Path(__file__).resolve().parent.parent / "results" / "synth" / "s1_results.csv")
rows = list(csv.DictReader(open(path)))
groups = defaultdict(list)
for r in rows:
    groups[(r["device"], int(r["dw"]), int(r["dsp"]), int(r["n"]))].append(r)

status_count = defaultdict(int)
print(f"{'device':9} {'dw':>2} {'dsp':>3} {'N':>3} {'LUT':>6} {'FF':>6} {'DSP':>4} {'BRAM':>4} "
      f"{'check':6} {'Fmax med':>8} {'range':>13} {'met':>3} status")
for key in sorted(groups):
    g = groups[key]
    r0 = g[0]
    fm = [float(r["fmax_mhz"]) for r in g if r["status"] == "ok" and r["fmax_mhz"]]
    st = ",".join(sorted({r["status"] for r in g}))
    for r in g:
        status_count[r["status"]] += 1
    med = f"{statistics.median(fm):.1f}" if fm else "-"
    rng = f"{min(fm):.1f}-{max(fm):.1f}" if fm else "-"
    met = sum(int(r["timing_met"] or 0) for r in g)
    print(f"{key[0]:9} {key[1]:>2} {key[2]:>3} {key[3]:>3} {r0['lut']:>6} {r0['ff']:>6} "
          f"{r0['dsp_used']:>4} {r0['bram']:>4} {r0['check']:6} {med:>8} {rng:>13} {met:>3} {st}")
print("configs:", len(groups), "rows:", len(rows), "status:", dict(status_count))
