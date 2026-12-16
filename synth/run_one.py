#!/usr/bin/env python3
"""Synthesize and place-and-route one S1 configuration.

1. Yosys on synth/core_synth.v -> LUT/FF/DSP/BRAM counts (no pin wrapper).
2. Yosys on synth/pnr_wrapper.v -> netlist for nextpnr.
3. nextpnr per seed -> achieved Fmax, timing met or not, placed-cell counts.
4. Appends one row per seed to results/synth/s1_results.csv and writes
   <run dir>/result.json (experiment-kit convention).

Yosys output depends only on the FPGA family, so it is cached per family in
<cache>/ and shared by ECP5-25F and ECP5-85F.
"""

import argparse
import csv
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "synth" / "s1_results.csv"
TIMEOUT = 3600  # seconds per tool call

DEVICES = {
    "up5k": ("ice40", ["nextpnr-ice40", "--up5k", "--package", "sg48", "--pcf-allow-unconstrained"], 120),
    "ecp5-25f": ("ecp5", ["nextpnr-ecp5", "--25k", "--package", "CABGA256", "--lpf-allow-unconstrained"], 250),
    "ecp5-85f": ("ecp5", ["nextpnr-ecp5", "--85k", "--package", "CABGA381", "--lpf-allow-unconstrained"], 250),
}

COLUMNS = ["project", "stage", "design", "n", "dw", "acc", "dsp", "device", "seed",
           "lut", "ff", "dsp_used", "bram", "carry", "check",
           "pnr_lut", "pnr_ff", "pnr_dsp", "fmax_mhz", "target_mhz", "timing_met", "status",
           "yosys", "nextpnr", "commit", "date", "log"]


def acc_width(dw, k_max=784):
    """Accumulator rule from the plan: 2*DW + ceil(log2(K_max))."""
    return 2 * dw + (k_max - 1).bit_length()


def sh(cmd, log, timeout=TIMEOUT):
    with open(log, "w") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
    return r.returncode


def tool_version(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True).stdout
        return out.strip().splitlines()[0][:60]
    except Exception:
        return "?"


def yosys(fam, top, n, dw, acc, dsp, out_dir, json_out=None):
    rtl = " ".join(str(p) for p in sorted((ROOT / "rtl").glob("*.v")))
    extra = " ".join(str(ROOT / "synth" / f) for f in ("core_synth.v", "pnr_wrapper.v"))
    opts = {"ice40": "-dsp" if dsp else "", "ecp5": "" if dsp else "-nodsp"}[fam]
    script = (f"read_verilog -sv {rtl} {extra}; "
              f"chparam -set ARRAY_SIZE {n} -set DATA_WIDTH {dw} -set ACC_WIDTH {acc} {top}; "
              f"synth_{fam} -top {top} -nobram {opts}"
              + (f" -json {json_out}" if json_out else "")
              + f"; tee -q -o {out_dir}/{top}_stat.json stat -json")
    rc = sh(["yosys", "-q", "-l", str(out_dir / f"{top}_yosys.log"), "-p", script],
            out_dir / f"{top}_yosys.out")
    if rc != 0:
        raise RuntimeError(f"yosys {top} failed rc={rc}")
    cells = json.load(open(out_dir / f"{top}_stat.json"))["design"]["num_cells_by_type"]
    if fam == "ice40":
        lut = cells.get("SB_LUT4", 0)
        ff = sum(v for k, v in cells.items() if k.startswith("SB_DFF"))
        dspn = cells.get("SB_MAC16", 0)
        bram = cells.get("SB_RAM40_4K", 0) + cells.get("SB_SPRAM256KA", 0)
        carry = cells.get("SB_CARRY", 0)
    else:
        lut = cells.get("LUT4", 0)
        ff = cells.get("TRELLIS_FF", 0)
        dspn = cells.get("MULT18X18D", 0) + cells.get("ALU54B", 0)
        bram = cells.get("DP16KD", 0) + cells.get("TRELLIS_DPR16X4", 0)
        carry = cells.get("CCU2C", 0)
    return dict(lut=lut, ff=ff, dsp_used=dspn, bram=bram, carry=carry)


def check(core, n, acc, dsp):
    """Sanity checks that synthesis kept the whole array (plan 7.2)."""
    notes = []
    # Each PE accumulator plus the output collector register: 2 * N^2 * ACC FFs at least.
    if core["ff"] < 2 * n * n * acc:
        notes.append(f"ff<{2*n*n*acc}")
    if dsp and core["dsp_used"] not in (0, n * n):
        notes.append(f"dsp={core['dsp_used']}!=N^2")
    if core["bram"] != 0:
        notes.append("bram!=0")
    return "ok" if not notes else ";".join(notes)


def parse_report(path):
    r = json.load(open(path))
    fmax, target = None, None
    for clk, v in r.get("fmax", {}).items():
        fmax, target = v.get("achieved"), v.get("constraint")
    util = r.get("utilization", {})
    used = lambda *names: sum(util.get(x, {}).get("used", 0) for x in names)
    return dict(fmax_mhz=round(fmax, 2) if fmax else "", target_mhz=target,
                pnr_lut=used("ICESTORM_LC", "TRELLIS_COMB"),
                pnr_ff=used("TRELLIS_FF"),
                pnr_dsp=used("ICESTORM_DSP", "MULT18X18D"))


def append_rows(rows):
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS, "a+", newline="") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        new = f.read() == ""
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--dw", type=int, required=True)
    p.add_argument("--dsp", type=int, choices=[0, 1], required=True)
    p.add_argument("--device", choices=DEVICES, required=True)
    p.add_argument("--seeds", default="1,2,3")
    p.add_argument("--name", required=True, help="experiment-kit run name")
    p.add_argument("--runroot", type=Path, default=ROOT / "runs" / "s1")
    p.add_argument("--svg", action="store_true", help="also write placed-svg for seed 1")
    a = p.parse_args()

    fam, pnr_cmd, target = DEVICES[a.device]
    acc = acc_width(a.dw)
    out = a.runroot / "results" / a.name
    out.mkdir(parents=True, exist_ok=True)
    cache = a.runroot / "cache" / f"{fam}_n{a.n}_dw{a.dw}_dsp{a.dsp}"
    cache.mkdir(parents=True, exist_ok=True)

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "rtl", "synth"],
                           capture_output=True, text=True).stdout.strip()
    base = dict(project="systolic", stage="S1", design="core", n=a.n, dw=a.dw, acc=acc,
                dsp=a.dsp, device=a.device,
                yosys=tool_version(["yosys", "-V"]).split(" (")[0],
                nextpnr=re.sub(r".*Version ", "", tool_version([pnr_cmd[0], "--version"])).rstrip(")"),
                commit=commit + ("+dirty" if dirty else ""),
                date=datetime.date.today().isoformat())

    core_file = cache / "core.json"
    if core_file.exists():
        core = json.load(open(core_file))
    else:
        core = yosys(fam, "core_synth", a.n, a.dw, acc, a.dsp, cache)
        json.dump(core, open(core_file, "w"))
    netlist = cache / "wrapper.json"
    if not netlist.exists():
        yosys(fam, "pnr_wrapper", a.n, a.dw, acc, a.dsp, cache, json_out=netlist)
    chk = check(core, a.n, acc, a.dsp)

    rows = []
    for seed in [int(s) for s in a.seeds.split(",")]:
        rpt = out / f"report_seed{seed}.json"
        log = out / f"nextpnr_seed{seed}.log"
        cmd = pnr_cmd + ["--json", str(netlist), "--freq", str(target), "--seed", str(seed),
                         "--timing-allow-fail", "--report", str(rpt)]
        if a.svg and seed == 1:
            cmd += ["--placed-svg", str(out / "placed.svg")]
        row = dict(base, seed=seed, check=chk, log=os.path.relpath(log, ROOT), **core)
        try:
            rc = sh(cmd, log)
        except subprocess.TimeoutExpired:
            row.update(status="timeout")
            rows.append(row)
            continue
        text = log.read_text(errors="ignore")
        if rc != 0 or not rpt.exists():
            fit = re.search(r"(Unable to place|not enough|exceeds|too many|Failed to place|"
                            r"utilisation|is full|no free)", text, re.I)
            row.update(status="does_not_fit" if fit else f"pnr_error_rc{rc}")
        else:
            row.update(parse_report(rpt))
            row["timing_met"] = int(row["fmax_mhz"] != "" and row["fmax_mhz"] >= target)
            row["status"] = "ok"
        rows.append(row)
        if row["status"] == "does_not_fit":
            break  # other seeds cannot fit either

    append_rows(rows)
    tmp = out / "result.json.tmp"
    json.dump(dict(config=vars(a) | {"runroot": str(a.runroot)}, core=core, rows=rows),
              open(tmp, "w"), default=str, indent=1)
    os.replace(tmp, out / "result.json")
    print(json.dumps([{k: r.get(k) for k in ("seed", "lut", "ff", "dsp_used", "fmax_mhz", "status")}
                      for r in rows]))


if __name__ == "__main__":
    sys.exit(main())
