"""The client: holds the secret key, never sends a readable letter.

    python -m fhe_lm.client --prefix ke --count 3
    python -m fhe_lm.client --verify      # dev only: compare with plaintext maths

Per generated letter:
  1. embed the last 3 letters locally (the client has the embedding table)
  2. encrypt, send to the server
  3. decrypt the 27 scores that come back, pick a letter
  4. repeat: one round trip per letter

Step 3 happens here because choosing the highest score is a comparison,
and comparisons are what CKKS is worst at.
"""

from __future__ import annotations

import argparse
import time

import httpx
import numpy as np

from . import backend as fhe
from .circuit import pack_input
from .model import embed, load_client_part, plain_scores


def softmax(s: np.ndarray, temperature: float) -> np.ndarray:
    s = s / max(temperature, 1e-6)
    s = s - s.max()
    p = np.exp(s)
    return p / p.sum()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--prefix", default="", help="start of a name, e.g. 'ke'")
    ap.add_argument("--count", type=int, default=3, help="names to generate")
    ap.add_argument("--max-len", type=int, default=12)
    ap.add_argument("--temperature", type=float, default=0.8, help="0 = always the top letter")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--verify", action="store_true",
                    help="dev only: load the server's weights and compare with plaintext maths")
    args = ap.parse_args()

    C, vocab, ctx_len = load_client_part()
    N = 64
    stoi = {c: i for i, c in enumerate(vocab)}
    rng = np.random.default_rng(args.seed)

    print("generating keys ...")
    t0 = time.perf_counter()
    be = fhe.create_owner()
    bundle = be.export_public()
    print(f"  backend: {be.name}   keys in {time.perf_counter()-t0:.1f}s")
    print("  sending to server (public material only):")
    for k, v in bundle.items():
        print(f"    {k:<11} {len(v)/1e6:8.2f} MB")

    verify = None
    if args.verify:
        from .model import load_server_part
        W1, b1, W2, b2, _ = load_server_part()
        verify = (W1, b1, W2, b2)

    with httpx.Client(base_url=args.server, timeout=600) as http:
        r = http.post("/session", json=fhe.bundle_to_json(bundle))
        r.raise_for_status()
        info = r.json()
        sid = info["session"]
        print(f"  session {sid}; server reports secret key present: {info['secret_key_present']}\n")

        worst = 0.0
        for n in range(args.count):
            name = args.prefix.lower()
            ctx = ([0] * ctx_len + [stoi[c] for c in name])[-ctx_len:]
            print(f"name {n+1}: '{name}'", flush=True)
            while len(name) < args.max_len:
                x = embed(C, ctx)
                ct = be.encrypt(pack_input(x, N))
                payload = be.ct_to_bytes(ct)
                t1 = time.perf_counter()
                r = http.post("/step", content=payload, headers={"x-session": sid,
                              "content-type": "application/octet-stream"})
                r.raise_for_status()
                rtt = time.perf_counter() - t1
                scores = be.decrypt(be.ct_from_bytes(r.content))[: len(vocab)]

                if args.temperature <= 0:
                    ix = int(np.argmax(scores))
                else:
                    ix = int(rng.choice(len(vocab), p=softmax(scores, args.temperature)))
                top = np.argsort(scores)[::-1][:3]
                line = (f"  + '{vocab[ix]}'   top3 {' '.join(vocab[t] for t in top)}"
                        f"   sent {len(payload)/1e6:.2f} MB  got {len(r.content)/1e6:.2f} MB"
                        f"  {rtt:.1f}s")
                if verify is not None:
                    ref = plain_scores(x, *verify)
                    diff = float(np.max(np.abs(ref - scores)))
                    worst = max(worst, diff)
                    same = "same top letter" if int(np.argmax(ref)) == int(np.argmax(scores)) else "TOP LETTER DIFFERS"
                    line += f"   |encrypted - plain| = {diff:.1e} ({same})"
                print(line, flush=True)
                if ix == 0:
                    break
                name += vocab[ix]
                ctx = ctx[1:] + [ix]
            print(f"  => {name}\n")

        if verify is not None:
            print(f"largest difference between encrypted and plaintext scores: {worst:.1e}")


if __name__ == "__main__":
    main()
