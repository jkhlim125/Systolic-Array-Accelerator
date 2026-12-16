#!/usr/bin/env python3
"""Check that the random regression catches deliberately injected bugs.

Each mutant copies rtl/ into build/mutants/<name>/, replaces one exact line
fragment, and runs tb/top_random_tb.v at N=4. A mutant is "killed" when the
simulation exits non-zero. The unmodified RTL must pass; every mutant must be
killed. Exit code is non-zero otherwise.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "mutants"
N, DW, ACC, COUNT = 4, 8, 24, 100
NCASES = COUNT + 7  # gen_vectors.py adds 7 fixed cases

MUTANTS = [
    ("pe_zero_extend",
     "pe.v", "{{(ACC_WIDTH-(2*DATA_WIDTH)){mult_result[(2*DATA_WIDTH)-1]}}",
     "{{(ACC_WIDTH-(2*DATA_WIDTH)){1'b0}}",
     "product is zero-extended instead of sign-extended"),
    ("pe_ignore_clear",
     "pe.v", "if (clear_acc) begin", "if (1'b0) begin",
     "accumulator is never cleared between runs"),
    ("ctrl_short_drain",
     "controller.v", "DRAIN_CYCLES  = ARRAY_SIZE;", "DRAIN_CYCLES  = ARRAY_SIZE - 1;",
     "drain phase one cycle too short"),
    ("loader_a_transposed",
     "input_loader.v",
     "a_elem_idx = (row_idx * ARRAY_SIZE) + (stream_cycle_dbg - row_idx);",
     "a_elem_idx = ((stream_cycle_dbg - row_idx) * ARRAY_SIZE) + row_idx;",
     "A is read column-major instead of row-major"),
    ("loader_b_short_window",
     "input_loader.v",
     "((stream_cycle_dbg - col_idx) < ARRAY_SIZE)) begin\n                        b_elem_idx",
     "((stream_cycle_dbg - col_idx) < (ARRAY_SIZE - 1))) begin\n                        b_elem_idx",
     "last B element of each column is never injected"),
]


def run(rtl_dir, tag):
    out = BUILD / tag
    out.mkdir(parents=True, exist_ok=True)
    vec = BUILD / "vectors"
    if not (vec / "c.hex").exists():
        subprocess.run([sys.executable, str(ROOT / "ref" / "gen_vectors.py"), "--n", str(N),
                        "--dw", str(DW), "--acc", str(ACC), "--count", str(COUNT),
                        "--seed", "7", "--out", str(vec)], check=True, capture_output=True)
    vvp = out / "sim.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp),
                    "-P", f"top_random_tb.ARRAY_SIZE={N}", "-P", f"top_random_tb.DATA_WIDTH={DW}",
                    "-P", f"top_random_tb.ACC_WIDTH={ACC}", "-P", f"top_random_tb.NUM_CASES={NCASES}",
                    str(ROOT / "tb" / "top_random_tb.v"), *sorted(str(p) for p in rtl_dir.glob("*.v"))],
                   check=True, capture_output=True)
    r = subprocess.run(["vvp", "-n", str(vvp), f"+a={vec/'a.hex'}", f"+b={vec/'b.hex'}",
                        f"+c={vec/'c.hex'}"], capture_output=True, text=True, timeout=600)
    summary = next((l for l in r.stdout.splitlines() if l.startswith(("SUMMARY", "FATAL", "[FAIL]"))), "")
    return r.returncode, summary


def main():
    shutil.rmtree(BUILD, ignore_errors=True)
    code, summary = run(ROOT / "rtl", "original")
    print(f"original: exit={code} {summary}")
    ok = code == 0

    for name, fname, old, new, desc in MUTANTS:
        d = BUILD / name / "rtl"
        shutil.copytree(ROOT / "rtl", d)
        src = (d / fname).read_text()
        if src.count(old) != 1:
            print(f"{name}: pattern not found exactly once in {fname}")
            ok = False
            continue
        (d / fname).write_text(src.replace(old, new))
        code, summary = run(d, name)
        killed = code != 0
        ok &= killed
        print(f"{name}: {'KILLED' if killed else 'SURVIVED'} ({desc}) {summary}")

    print("all mutants killed" if ok else "MUTATION CHECK FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
