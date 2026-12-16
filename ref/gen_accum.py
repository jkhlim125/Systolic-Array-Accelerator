#!/usr/bin/env python3
"""Vectors for the accumulate-in-place test (tb/accum_tb.v).

Each test is a sequence of T K-tiles (A_t, B_t, each N x N). The first tile
runs with keep_acc=0, the rest with keep_acc=1, so the expected result is
sum_t A_t x B_t. Includes the worst cases for K = 784 (T = 784 / N):
all -128 x all -128 (largest positive) and all -128 x all 127.
Files: a.hex/b.hex (all tiles, row-major), c.hex (expected per test),
t.hex (tile count per test, 16-bit).
"""
import argparse, random
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--n", type=int, default=4); p.add_argument("--dw", type=int, default=8)
p.add_argument("--acc", type=int, default=32); p.add_argument("--count", type=int, default=50)
p.add_argument("--kmax", type=int, default=784); p.add_argument("--seed", type=int, default=3)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
n, dw, acc = a.n, a.dw, a.acc
lo, hi = -(1 << (dw - 1)), (1 << (dw - 1)) - 1
tmax = a.kmax // n
rng = random.Random(a.seed)
full = lambda v: [[v] * n for _ in range(n)]
tests = [[(full(lo), full(lo))] * tmax, [(full(lo), full(hi))] * tmax]
for _ in range(a.count):
    t = rng.choice([1, 2, tmax, rng.randint(1, tmax)])
    tests.append([([[rng.randint(lo, hi) for _ in range(n)] for _ in range(n)],
                   [[rng.randint(lo, hi) for _ in range(n)] for _ in range(n)]) for _ in range(t)])
h = lambda v, w: format(v & ((1 << w) - 1), f"0{(w + 3) // 4}x")
a.out.mkdir(parents=True, exist_ok=True)
with open(a.out / "a.hex", "w") as fa, open(a.out / "b.hex", "w") as fb, \
     open(a.out / "c.hex", "w") as fc, open(a.out / "t.hex", "w") as ft:
    total = 0
    for tiles in tests:
        c = [[0] * n for _ in range(n)]
        for A, B in tiles:
            for i in range(n):
                for j in range(n):
                    c[i][j] += sum(A[i][k] * B[k][j] for k in range(n))
                    fa.write(h(A[i][j], dw) + "\n"); fb.write(h(B[i][j], dw) + "\n")
        for row in c:
            for v in row:
                assert -(1 << (acc - 1)) <= v < (1 << (acc - 1)), v
                fc.write(h(v, acc) + "\n")
        ft.write(h(len(tiles), 16) + "\n"); total += len(tiles)
print(f"{len(tests)} tests, {total} tiles, worst |C| = {tmax * n * lo * lo}")
