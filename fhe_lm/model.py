"""A tiny next-letter model, trained with numpy, shaped for CKKS.

Architecture (one step = predict the next letter of a name):

    3 previous letters -> embedding (8 each, 24 values)
                       -> W1 (64 x 24) + b1
                       -> square  (x^2: a polynomial, so CKKS can compute it)
                       -> W2 (27 x 64) + b2
                       -> 27 scores, one per letter ('.' ends a name)

Two layers and one square = three multiplications deep, which fits the
CKKS chain without bootstrapping (Pyfhel/SEAL cannot bootstrap).

The trained weights are split on purpose:
  model/client_part.npz  vocabulary + embedding table (the client embeds locally)
  model/server_part.npz  W1, b1, W2, b2               (the server computes on ciphertexts)
  model/spot_checks.npz  test inputs with their correct scores, published with
                         the client part so clients can catch a server that cheats

Usage:  python -m fhe_lm.model train [--steps 4000]
        python -m fhe_lm.model spotchecks   # (re)write only the spot checks
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "names.txt"
MODEL_DIR = ROOT / "model"

VOCAB = "." + "abcdefghijklmnopqrstuvwxyz"
CTX = 3      # letters of context
EMB = 8      # embedding size per letter
HIDDEN = 64  # hidden units
N = 64       # matrix size used by the encrypted circuit (>= 24, 64, 27)

STOI = {c: i for i, c in enumerate(VOCAB)}


def load_names() -> list[str]:
    names = []
    for line in DATA.read_text().splitlines():
        w = line.strip().lower()
        if w and all(c in STOI for c in w) and "." not in w:
            names.append(w)
    return names


def build_dataset(names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for w in names:
        ctx = [0] * CTX
        for ch in w + ".":
            ix = STOI[ch]
            xs.append(list(ctx))
            ys.append(ix)
            ctx = ctx[1:] + [ix]
    return np.array(xs), np.array(ys)


@dataclass
class Weights:
    C: np.ndarray   # (V, EMB)
    W1: np.ndarray  # (HIDDEN, CTX*EMB)
    b1: np.ndarray  # (HIDDEN,)
    W2: np.ndarray  # (V, HIDDEN)
    b2: np.ndarray  # (V,)


def init_weights(rng: np.random.Generator) -> Weights:
    V = len(VOCAB)
    return Weights(
        C=rng.normal(0, 0.5, (V, EMB)),
        W1=rng.normal(0, 0.3 / np.sqrt(CTX * EMB), (HIDDEN, CTX * EMB)),
        b1=np.zeros(HIDDEN),
        W2=rng.normal(0, 0.3 / np.sqrt(HIDDEN), (V, HIDDEN)),
        b2=np.zeros(V),
    )


def embed(C: np.ndarray, ctx_ids) -> np.ndarray:
    """Client side: look up and concatenate the context embeddings."""
    return C[np.asarray(ctx_ids)].reshape(-1)


def plain_scores(x: np.ndarray, W1, b1, W2, b2) -> np.ndarray:
    """The exact maths the encrypted circuit performs, in plain numpy."""
    z = W1 @ x + b1
    h = z * z
    return W2 @ h + b2


def train(steps: int, seed: int = 42) -> None:
    rng = np.random.default_rng(seed)
    names = load_names()
    X, Y = build_dataset(names)
    w = init_weights(rng)
    params = ["C", "W1", "b1", "W2", "b2"]
    m = {p: np.zeros_like(getattr(w, p)) for p in params}
    v = {p: np.zeros_like(getattr(w, p)) for p in params}
    b1_, b2_, eps = 0.9, 0.999, 1e-8
    batch = 256
    print(f"{len(names)} names, {len(X)} training examples")

    for step in range(1, steps + 1):
        idx = rng.integers(0, len(X), batch)
        xb, yb = X[idx], Y[idx]
        emb = w.C[xb].reshape(batch, -1)            # (B, 24)
        z = emb @ w.W1.T + w.b1                      # (B, 64)
        h = z * z
        logits = h @ w.W2.T + w.b2                   # (B, 27)
        logits_s = logits - logits.max(1, keepdims=True)
        p = np.exp(logits_s)
        p /= p.sum(1, keepdims=True)
        loss = -np.log(p[np.arange(batch), yb] + 1e-12).mean()

        d = p.copy()
        d[np.arange(batch), yb] -= 1
        d /= batch
        g = {}
        g["W2"] = d.T @ h
        g["b2"] = d.sum(0)
        dh = d @ w.W2
        dz = dh * 2 * z
        g["W1"] = dz.T @ emb
        g["b1"] = dz.sum(0)
        demb = (dz @ w.W1).reshape(batch, CTX, EMB)
        g["C"] = np.zeros_like(w.C)
        np.add.at(g["C"], xb, demb)

        # Clip the global gradient norm: x^2 activations can spike.
        total = np.sqrt(sum((gg**2).sum() for gg in g.values()))
        if total > 5.0:
            for k in g:
                g[k] *= 5.0 / total

        lr = 0.01 if step < steps * 0.7 else 0.002
        for k in params:
            m[k] = b1_ * m[k] + (1 - b1_) * g[k]
            v[k] = b2_ * v[k] + (1 - b2_) * g[k] ** 2
            mh = m[k] / (1 - b1_**step)
            vh = v[k] / (1 - b2_**step)
            setattr(w, k, getattr(w, k) - lr * (mh / (np.sqrt(vh) + eps) + 1e-4 * getattr(w, k)))

        if step % 500 == 0 or step == 1:
            print(f"step {step:5d}  loss {loss:.3f}")

    MODEL_DIR.mkdir(exist_ok=True)
    np.savez(MODEL_DIR / "client_part.npz", C=w.C, vocab=np.array(VOCAB), ctx=CTX)
    np.savez(MODEL_DIR / "server_part.npz", W1=w.W1, b1=w.b1, W2=w.W2, b2=w.b2, N=N)
    print(f"saved {MODEL_DIR/'client_part.npz'} and {MODEL_DIR/'server_part.npz'}")
    write_spot_checks()


SPOT_CHECKS = 64


def write_spot_checks(seed: int = 1) -> None:
    """What the model's publisher ships next to the client part: real contexts and
    the scores the model must give for them. The server sees these only as
    ciphertexts, indistinguishable from real queries."""
    C, _, _ = load_client_part()
    W1, b1, W2, b2, _ = load_server_part()
    X = np.unique(build_dataset(load_names())[0], axis=0)   # contexts real queries contain
    rng = np.random.default_rng(seed)
    ctx = X[rng.choice(len(X), size=min(SPOT_CHECKS, len(X)), replace=False)]
    scores = np.stack([plain_scores(embed(C, c), W1, b1, W2, b2) for c in ctx])
    np.savez(MODEL_DIR / "spot_checks.npz", ctx=ctx, scores=scores)
    print(f"saved {MODEL_DIR/'spot_checks.npz'} ({len(ctx)} spot checks)")


def load_spot_checks() -> tuple[np.ndarray, np.ndarray]:
    p = MODEL_DIR / "spot_checks.npz"
    if not p.exists():
        raise FileNotFoundError(f"{p} missing: run `pixi run train` (or `python -m fhe_lm.model spotchecks`)")
    d = np.load(p)
    return d["ctx"], d["scores"]


def load_client_part():
    d = np.load(MODEL_DIR / "client_part.npz")
    return d["C"], str(d["vocab"]), int(d["ctx"])


def load_server_part():
    d = np.load(MODEL_DIR / "server_part.npz")
    return d["W1"], d["b1"], d["W2"], d["b2"], int(d["N"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["train", "spotchecks"])
    ap.add_argument("--steps", type=int, default=4000)
    args = ap.parse_args()
    if args.cmd == "train":
        train(args.steps)
    else:
        write_spot_checks()


if __name__ == "__main__":
    main()
