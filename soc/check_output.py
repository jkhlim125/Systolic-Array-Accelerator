#!/usr/bin/env python3
"""Compare SoC (or host build) output with the integer reference model.

  python soc/check_output.py --model model/mlp_int8.npz --log out.txt [--start 0]

Checks every image's class and all 10 logits; for dumped images also the
layer-1 accumulators (A lines) and hidden values (H lines). Prints a summary
including cycles per batch and the rdcycle vs simulator cycle difference.
Exits non-zero on any mismatch.
"""
import argparse, json, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ref"))
import mlp

p = argparse.ArgumentParser()
p.add_argument("--model", type=Path, required=True)
p.add_argument("--log", type=Path, required=True)
p.add_argument("--start", type=int, default=0)
p.add_argument("--json", type=Path)
p.add_argument("--expect", type=int, help="number of images the run must report")
a = p.parse_args()

q = {k: (int(v) if v.ndim == 0 else v) for k, v in dict(np.load(a.model)).items()}
_, _, xte, yte = mlp.load_mnist()

def s32(h):
    v = int(h, 16)
    return v - (1 << 32) if v >= 1 << 31 else v

img, batches, acc1, hid, phases = {}, [], {}, {}, []
total = None
for line in a.log.read_text().splitlines():
    t = line.split()
    if not t:
        continue
    if t[0] == "I":
        img[int(t[1], 16)] = (int(t[2], 16), [s32(x) for x in t[3:]])
    elif t[0] == "B":
        batches.append([int(x, 16) for x in t[1:5]])
    elif t[0] == "P":
        phases.append([int(x, 16) for x in t[1:5]])
    elif t[0] == "A":
        acc1[int(t[1], 16)] = [s32(x) for x in t[2:]]
    elif t[0] == "H":
        hid[int(t[1], 16)] = [int(x, 16) for x in t[2:]]
    elif t[0] == "T":
        total = int(t[1], 16)

n = len(img)
if a.expect is not None and n != a.expect:
    print(f"expected {a.expect} images, the log has {n}", file=sys.stderr)
    sys.exit(1)
idx = np.arange(a.start, a.start + n)
logits, A1, H, _ = mlp.int_forward(q, xte[idx], return_hidden=True)
errors = []
for i in range(n):
    cls, lg = img.get(i, (None, None))
    if cls is None:
        errors.append(f"image {i}: missing"); continue
    if lg != logits[i].tolist():
        errors.append(f"image {i}: logits differ {lg} vs {logits[i].tolist()}")
    if cls != int(logits[i].argmax()):
        errors.append(f"image {i}: class {cls} vs {int(logits[i].argmax())}")
for i, v in acc1.items():
    if v != A1[i].tolist(): errors.append(f"image {i}: layer-1 accumulators differ")
for i, v in hid.items():
    if v != H[i].tolist(): errors.append(f"image {i}: hidden values differ")

pred = np.array([img[i][0] for i in range(n) if i in img])
acc = float((pred == yte[idx[:len(pred)]]).mean()) if len(pred) else 0.0
cyc = [b[2] for b in batches]
tb_diff = [b[3] - b[2] for b in batches]
summary = dict(images=n, mismatches=len(errors), dumped=len(acc1), accuracy=round(acc, 4),
               batches=len(batches), cycles_total=total,
               cycles_per_image=round(total / n, 1) if total and n else None,
               rdcycle_minus_sim_cycles=[min(tb_diff), max(tb_diff)] if tb_diff else None,
               phase_cycles_per_image=dict(zip(["input", "layer1", "requant", "layer2"],
                   [round(sum(p[k] for p in phases) / n, 1) for k in range(4)])) if phases and n else None)
print(json.dumps(summary))
for e in errors[:10]:
    print(e)
if a.json:
    a.json.write_text(json.dumps(summary, indent=1))
sys.exit(1 if errors or n == 0 else 0)
