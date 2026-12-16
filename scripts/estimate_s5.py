#!/usr/bin/env python3
"""Inference-time estimate: simulated cycles per image / post-route Fmax.

CPU-only runs use the Fmax of the SoC built without the accelerator
(variant cpu_only); CPU-fed and DMA runs use the full SoC (variant full).
Both on ECP5-85F, median over the seeds that routed. This is an estimate,
not a measurement on a board.

Writes results/soc/s5_inference_estimate.json.
"""
import csv, json, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODE = {0: "cpu_only", 1: "cpu_fed", 2: "dma"}

fmax = {}
for v in ("full", "cpu_only"):
    vals = [float(r["fmax_mhz"]) for r in csv.DictReader(open(ROOT / "results/synth/s5_results.csv"))
            if r["variant"] == v and r["part"] == "85k" and r["status"] == "ok"]
    fmax[v] = (statistics.median(vals), min(vals), max(vals), len(vals))

out = []
for name in ("s3_results.jsonl", "s3_results_int4.jsonl"):
    for line in open(ROOT / "results/soc" / name):
        r = json.loads(line)
        v = "cpu_only" if r["mode"] == 0 else "full"
        med, lo, hi, n = fmax[v]
        c = r["check"]["cycles_per_image"]
        out.append(dict(model=Path(r["model"]).stem, mode=MODE[r["mode"]], batch=r["batch"],
                        cycles_per_image=c, soc_variant=v, fmax_mhz_median=round(med, 2),
                        fmax_mhz_range=[round(lo, 2), round(hi, 2)], seeds=n,
                        est_ms_per_image=round(c / med / 1e3, 3),
                        note="estimate: simulated cycles / post-route Fmax (ECP5-85F); not measured on a board"))
json.dump(out, open(ROOT / "results/soc/s5_inference_estimate.json", "w"), indent=1)
for o in out:
    print(o["model"], o["mode"], o["batch"], o["est_ms_per_image"], "ms", f"({o['soc_variant']} {o['fmax_mhz_median']} MHz)")
