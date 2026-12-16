#!/usr/bin/env python3
"""Generate test vectors and expected results for the systolic array.

The reference is plain integer arithmetic: C = A x B with A, B signed
DATA_WIDTH-bit integers and C the exact integer product. The script also
checks that every expected value fits in ACC_WIDTH signed bits, so a
too-narrow accumulator is reported here instead of passing silently.

Output files (hex, one value per line, read by tb/top_random_tb.v):
  <out>/a.hex  A matrices, row-major, DATA_WIDTH bits each
  <out>/b.hex  B matrices, row-major, DATA_WIDTH bits each
  <out>/c.hex  expected C matrices, row-major, ACC_WIDTH bits each
  <out>/names.txt  one case name per test (for failure messages)
"""

import argparse
import random
from pathlib import Path


def to_hex(value, width):
    """Two's-complement hex string of `value` in `width` bits."""
    mask = (1 << width) - 1
    digits = (width + 3) // 4
    return format(value & mask, f"0{digits}x")


def matmul(a, b, n):
    return [[sum(a[i][k] * b[k][j] for k in range(n)) for j in range(n)] for i in range(n)]


def fixed_cases(n, lo, hi):
    """Hand-picked edge cases: extremes, zeros, identity, sign mixes."""
    full = lambda v: [[v] * n for _ in range(n)]
    ident = [[1 if i == j else 0 for j in range(n)] for i in range(n)]
    checker = [[lo if (i + j) % 2 == 0 else hi for j in range(n)] for i in range(n)]
    ramp = [[(i * n + j) % (hi + 1) - (hi + 1) // 2 for j in range(n)] for i in range(n)]
    return [
        ("all_min_x_all_min", full(lo), full(lo)),          # largest positive sum
        ("all_min_x_all_max", full(lo), full(hi)),          # largest negative sum
        ("all_max_x_all_max", full(hi), full(hi)),
        ("zeros_x_all_min", full(0), full(lo)),
        ("identity_x_ramp", ident, ramp),
        ("ramp_x_identity", ramp, ident),
        ("checker_x_checker", checker, checker),
    ]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, required=True, help="array size N")
    p.add_argument("--dw", type=int, default=8, help="data width (bits)")
    p.add_argument("--acc", type=int, default=24, help="accumulator width (bits)")
    p.add_argument("--count", type=int, default=500, help="number of random cases")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    n, dw, acc = args.n, args.dw, args.acc
    lo, hi = -(1 << (dw - 1)), (1 << (dw - 1)) - 1
    acc_lo, acc_hi = -(1 << (acc - 1)), (1 << (acc - 1)) - 1

    rng = random.Random(args.seed)
    cases = fixed_cases(n, lo, hi)
    for t in range(args.count):
        a = [[rng.randint(lo, hi) for _ in range(n)] for _ in range(n)]
        b = [[rng.randint(lo, hi) for _ in range(n)] for _ in range(n)]
        cases.append((f"random_{t}", a, b))

    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "a.hex", "w") as fa, open(args.out / "b.hex", "w") as fb, \
         open(args.out / "c.hex", "w") as fc, open(args.out / "names.txt", "w") as fn:
        for name, a, b in cases:
            c = matmul(a, b, n)
            for row in c:
                for v in row:
                    if not acc_lo <= v <= acc_hi:
                        raise SystemExit(
                            f"{name}: expected value {v} does not fit in {acc} signed bits")
            for i in range(n):
                for j in range(n):
                    fa.write(to_hex(a[i][j], dw) + "\n")
                    fb.write(to_hex(b[i][j], dw) + "\n")
                    fc.write(to_hex(c[i][j], acc) + "\n")
            fn.write(name + "\n")

    print(f"wrote {len(cases)} cases (N={n}, DW={dw}, ACC={acc}) to {args.out}")


if __name__ == "__main__":
    main()
