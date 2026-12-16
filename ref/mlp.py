#!/usr/bin/env python3
"""S2: train a 784-64-10 MLP on MNIST and quantize it for the accelerator.

The accelerator multiplies signed DATA_WIDTH-bit integers, so everything that
enters it must fit that range:
  - input pixels 0..255 are shifted right so they fit 0..(2^(b-1)-1)
  - weights are symmetric signed integers in -(2^(b-1)-1)..(2^(b-1)-1)
  - hidden activations after ReLU are requantized to 0..(2^(b-1)-1) by the CPU
    with an integer multiply and right shift (no floating point on the SoC)
Biases are 32-bit integers added by the CPU after the accelerator.

`int_forward` is the integer reference model: the SoC must match it bit for
bit. It uses only integer operations that the C firmware will repeat.

Usage: python ref/mlp.py --out model   (trains, quantizes, evaluates)
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MNIST = ROOT / "data" / "mnist"
HIDDEN = 64
REQ_SHIFT = 24  # requantization: h_q = (acc * mult + 2^23) >> REQ_SHIFT (64-bit product in C)


def load_mnist():
    def images(name):
        with gzip.open(MNIST / f"{name}-images-idx3-ubyte.gz") as f:
            return np.frombuffer(f.read(), np.uint8, offset=16).reshape(-1, 784)

    def labels(name):
        with gzip.open(MNIST / f"{name}-labels-idx1-ubyte.gz") as f:
            return np.frombuffer(f.read(), np.uint8, offset=8)

    return images("train"), labels("train"), images("t10k"), labels("t10k")


# ----------------------------------------------------------------------------
# Float training (numpy, Adam). Fake quantization of weights and activations
# (straight-through estimator) is switched on for quantization-aware tuning.
# ----------------------------------------------------------------------------

def fake_q_sym(w, bits):
    qmax = 2 ** (bits - 1) - 1
    s = np.abs(w).max() / qmax
    return np.round(w / s).clip(-qmax, qmax) * s


def round_half_up(x):
    """Same rounding as the integer model: (v + half) >> shift."""
    return np.floor(x + 0.5)


def fake_q_act(h, qmax, s):
    return np.minimum(round_half_up(np.maximum(h, 0) / s), qmax) * s


def fake_q_bias(b, step):
    return np.round(b / step) * step


def scales(w1, w2, bits, amax):
    """All scale factors, shared by the float (QAT) and integer models.

    sa: value of one layer-1 accumulator unit (inputs are pixel_int / qmax).
    mult: integer requantization multiplier, h_q = (z * mult + half) >> REQ_SHIFT.
    sh: value of one hidden step *as implied by mult*, so the float model
        rounds at exactly the same points as the integer model.
    """
    qmax = 2 ** (bits - 1) - 1
    s1 = np.abs(w1).max() / qmax
    s2 = np.abs(w2).max() / qmax
    sa = s1 / qmax
    mult = int(round(sa / (amax / qmax) * (1 << REQ_SHIFT)))
    sh = sa * (1 << REQ_SHIFT) / mult
    return dict(qmax=qmax, s1=s1, s2=s2, sa=sa, mult=mult, sh=sh)


def input_scale(bits):
    """Pixels are shifted right by this many bits to fit the signed range."""
    return 8 - (bits - 1)


def prep_input(x_u8, bits):
    """Float view of the integer input the hardware sees: (pixel >> shift) / qmax,
    so training sees inputs in 0..1 whatever the bit width."""
    qmax = 2 ** (bits - 1) - 1
    return (x_u8.astype(np.int64) >> input_scale(bits)).astype(np.float32) / qmax


def forward(params, x, bits=None, amax=None):
    w1, b1, w2, b2 = params
    if bits:
        # Mirror the integer model: quantized weights and biases, same rounding.
        sc = scales(w1, w2, bits, amax)
        w1, w2 = fake_q_sym(w1, bits), fake_q_sym(w2, bits)
        b1 = fake_q_bias(b1, sc["sa"])
        b2 = fake_q_bias(b2, sc["sh"] * sc["s2"])
    z1 = x @ w1 + b1
    h = np.maximum(z1, 0)
    if bits:
        h = fake_q_act(h, sc["qmax"], sc["sh"])
    return z1, h, h @ w2 + b2


def train(xtr, ytr, xval, yval, epochs, lr, seed, bits=None, init=None, amax=None):
    rng = np.random.default_rng(seed)
    if init is None:
        params = [rng.normal(0, np.sqrt(2 / 784), (784, HIDDEN)).astype(np.float32),
                  np.zeros(HIDDEN, np.float32),
                  rng.normal(0, np.sqrt(2 / HIDDEN), (HIDDEN, 10)).astype(np.float32),
                  np.zeros(10, np.float32)]
    else:
        params = [p.copy() for p in init]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    t = 0
    onehot = np.eye(10, dtype=np.float32)
    for ep in range(epochs):
        idx = rng.permutation(len(xtr))
        for i in range(0, len(idx), 128):
            b = idx[i:i + 128]
            x, y = xtr[b], onehot[ytr[b]]
            z1, h, out = forward(params, x, bits, amax)
            p = np.exp(out - out.max(1, keepdims=True))
            p /= p.sum(1, keepdims=True)
            g_out = (p - y) / len(b)
            g_w2 = h.T @ g_out
            g_b2 = g_out.sum(0)
            g_h = g_out @ (fake_q_sym(params[2], bits) if bits else params[2]).T
            g_z1 = g_h * (z1 > 0)
            if bits:
                g_z1 = g_z1 * (z1 < amax)  # clipped activations pass no gradient (approx.)
            g_w1 = x.T @ g_z1
            g_b1 = g_z1.sum(0)
            t += 1
            for k, g in enumerate((g_w1, g_b1, g_w2, g_b2)):
                m[k] = 0.9 * m[k] + 0.1 * g
                v[k] = 0.999 * v[k] + 0.001 * g * g
                mh = m[k] / (1 - 0.9 ** t)
                vh = v[k] / (1 - 0.999 ** t)
                params[k] -= lr * mh / (np.sqrt(vh) + 1e-8)
        acc = (forward(params, xval, bits, amax)[2].argmax(1) == yval).mean()
        print(f"  epoch {ep + 1}: val acc {acc:.4f}" + (f" (QAT {bits}-bit)" if bits else ""))
    return params


# ----------------------------------------------------------------------------
# Integer model: what the SoC computes.
# ----------------------------------------------------------------------------

def quantize(params, bits, amax):
    """Float params -> integer weights, biases and requantization multiplier."""
    w1, b1, w2, b2 = params
    sc = scales(w1, w2, bits, amax)
    qmax = sc["qmax"]
    w1q = np.round(w1 / sc["s1"]).clip(-qmax, qmax).astype(np.int64)
    w2q = np.round(w2 / sc["s2"]).clip(-qmax, qmax).astype(np.int64)
    b1q = np.round(b1 / sc["sa"]).astype(np.int64)
    b2q = np.round(b2 / (sc["sh"] * sc["s2"])).astype(np.int64)
    return dict(bits=bits, w1=w1q, b1=b1q, w2=w2q, b2=b2q, mult=sc["mult"], shift=REQ_SHIFT,
                in_shift=input_scale(bits), act_max=qmax)


def int_forward(q, x_u8, return_hidden=False):
    """Bit-exact integer reference. x_u8: (B, 784) uint8 pixels."""
    x = x_u8.astype(np.int64) >> q["in_shift"]
    acc1 = x @ q["w1"]                      # accelerator, layer 1
    z1 = acc1 + q["b1"]                     # CPU: bias
    h = np.maximum(z1, 0)                   # CPU: ReLU
    h = (h * q["mult"] + (1 << (q["shift"] - 1))) >> q["shift"]  # CPU: requantize, round half up
    h = np.minimum(h, q["act_max"])
    acc2 = h @ q["w2"]                      # accelerator, layer 2
    logits = acc2 + q["b2"]                 # CPU: bias
    # Class = argmax with ties broken towards the lowest index (np.argmax and
    # the firmware's strict '>' comparison both do this).
    return (logits, acc1, h, acc2) if return_hidden else logits


def acc_bits_needed(q, x_u8):
    """Largest |accumulator| seen on these inputs, in signed bits."""
    _, acc1, _, acc2 = int_forward(q, x_u8, return_hidden=True)
    m = max(np.abs(acc1).max(), np.abs(acc2).max(), 1)
    return int(m).bit_length() + 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=ROOT / "model")
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--qat-epochs", type=int, default=3)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    xtr8, ytr, xte8, yte = load_mnist()
    xval8, yval = xtr8[-5000:], ytr[-5000:]
    xtr8, ytr = xtr8[:-5000], ytr[:-5000]

    results = []
    for bits in (8, 4):
        print(f"== {bits}-bit inputs (pixel >> {input_scale(bits)})")
        xtr, xval, xte = (prep_input(v, bits) for v in (xtr8, xval8, xte8))
        params = train(xtr, ytr, xval, yval, a.epochs, 1e-3, a.seed)
        float_acc = (forward(params, xte)[2].argmax(1) == yte).mean()
        # Activation clip: 99.9th percentile of hidden activations on training data.
        amax = float(np.percentile(np.maximum(xtr[:10000] @ params[0] + params[1], 0), 99.9))
        ptq = quantize(params, bits, amax)
        ptq_acc = (int_forward(ptq, xte8).argmax(1) == yte).mean()
        qparams = train(xtr, ytr, xval, yval, a.qat_epochs, 2e-4, a.seed + 1,
                        bits=bits, init=params, amax=amax)
        q = quantize(qparams, bits, amax)
        int_acc = (int_forward(q, xte8).argmax(1) == yte).mean()
        need = acc_bits_needed(q, xte8)
        # Compare with the fake-quantized float model that was trained (QAT).
        # Logits are compared in units of one integer logit step. Classes are
        # compared only where the integer top logit is unique: on a tie the
        # integer model (and the firmware) picks the lowest class index, while
        # the float model is decided by rounding noise.
        # float64: float32 sums land up to ~0.03 steps off and flip roundings.
        fq_logits = forward([w.astype(np.float64) for w in qparams], xte.astype(np.float64), bits, amax)[2]
        int_logits = int_forward(q, xte8)
        sc = scales(qparams[0], qparams[2], bits, amax)
        step = sc["sh"] * sc["s2"]
        logit_err = float(np.abs(fq_logits / step - int_logits).max())
        ties = (int_logits == int_logits.max(1, keepdims=True)).sum(1) > 1
        fq_pred, int_pred = fq_logits.argmax(1), int_logits.argmax(1)
        differ = (fq_pred != int_pred) & ~ties
        agree = float(1 - differ.mean())
        print(f"  fake-quant float vs integer model: max logit difference {logit_err:.4f} steps; "
              f"{int(ties.sum())} top-logit ties; classes differ on {int(differ.sum())} non-tied images")
        print(f"  float {float_acc:.4f}  PTQ int {ptq_acc:.4f}  QAT int {int_acc:.4f}  "
              f"accumulator needs {need} signed bits")
        np.savez(a.out / f"mlp_int{bits}.npz", **{k: v for k, v in q.items()})
        results.append(dict(bits=bits, float_acc=round(float(float_acc), 4),
                            ptq_int_acc=round(float(ptq_acc), 4),
                            qat_int_acc=round(float(int_acc), 4),
                            act_clip=round(amax, 4), requant_mult=q["mult"],
                            acc_bits_needed_test=need, fq_int_max_logit_diff_steps=round(logit_err, 4),
                            int_top_logit_ties=int(ties.sum()),
                            fq_int_class_differ_untied=int(differ.sum()), seed=a.seed,
                            epochs=a.epochs, qat_epochs=a.qat_epochs))
    json.dump(results, open(a.out / "accuracy.json", "w"), indent=1)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
