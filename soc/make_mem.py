#!/usr/bin/env python3
"""Build the data blob (fw/mlp.h blob_t) and the SoC memory image.

  python soc/make_mem.py --model model/mlp_int8.npz --mode 1 --batch 4 \
      --images 200 --out build/soc/run [--fw build/soc/fw.bin]

Writes <out>/blob.bin (also used by the host build) and, with --fw,
<out>/mem.hex: 32-bit words, firmware at 0x0, blob at 0x10000.
Test images are the first --images of the MNIST test set.
"""
import argparse, gzip, struct, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BLOB_ADDR = 0x10000
N = 4

p = argparse.ArgumentParser()
p.add_argument("--model", type=Path, required=True)
p.add_argument("--mode", type=int, choices=[0, 1, 2], required=True)
p.add_argument("--batch", type=int, required=True)
p.add_argument("--images", type=int, default=200)
p.add_argument("--start", type=int, default=0, help="first test image index")
p.add_argument("--dump", type=int, default=10)
p.add_argument("--fw", type=Path)
p.add_argument("--ram-words", type=int, default=131072)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()

q = dict(np.load(a.model))
w1 = q["w1"].astype(np.int8)                        # 784 x 64
w2 = q["w2"].astype(np.int8)                        # 64 x 10
nin, nh = w1.shape
nout = w2.shape[1]
nop = (nout + N - 1) // N * N
w2p = np.zeros((nh, nop), np.int8); w2p[:, :nout] = w2
b1 = q["b1"].astype(np.int32)
b2 = np.zeros(nop, np.int32); b2[:nout] = q["b2"]
assert np.all(q["b1"] == b1) and np.all(q["b2"] == b2[:nout]), "bias does not fit int32"

with gzip.open(ROOT / "data/mnist/t10k-images-idx3-ubyte.gz") as f:
    imgs = np.frombuffer(f.read(), np.uint8, offset=16).reshape(-1, 784)[a.start:a.start + a.images]

hdr_fields = 18
off = hdr_fields * 4
parts, offs = [], {}
for name, arr in (("b1", b1), ("b2", b2), ("w1", w1), ("w2", w2p), ("img", imgs)):
    off = (off + 3) & ~3
    offs[name] = off
    parts.append((off, arr.tobytes()))
    off += arr.nbytes
hdr = struct.pack("<18I", 0x31504C4D, a.mode, a.batch, len(imgs), nin, nh, nout, nop,
                  int(q["mult"]), int(q["shift"]), int(q["in_shift"]), int(q["act_max"]), a.dump,
                  offs["b1"], offs["b2"], offs["w1"], offs["w2"], offs["img"])
blob = bytearray(off)
blob[:len(hdr)] = hdr
for o, data in parts:
    blob[o:o + len(data)] = data
a.out.mkdir(parents=True, exist_ok=True)
(a.out / "blob.bin").write_bytes(bytes(blob))

if a.fw:
    fw = a.fw.read_bytes()
    assert len(fw) <= BLOB_ADDR, f"firmware {len(fw)} bytes overlaps the blob"
    mem = bytearray(BLOB_ADDR + len(blob))
    mem[:len(fw)] = fw
    mem[BLOB_ADDR:] = blob
    mem += b"\0" * (-len(mem) % 4)
    assert len(mem) // 4 <= a.ram_words - 4096, "image does not fit RAM (leave 16 KB stack)"
    words = struct.unpack(f"<{len(mem) // 4}I", mem)
    (a.out / "mem.hex").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
print(f"blob {len(blob)} bytes, mode {a.mode}, batch {a.batch}, images {len(imgs)}", file=sys.stderr)
