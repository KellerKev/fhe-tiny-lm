"""Check every encrypted primitive against numpy, then the whole circuit.

    FHE_BACKEND=plain  python -m fhe_lm.selftest   # logic only, no Pyfhel needed
    FHE_BACKEND=pyfhel python -m fhe_lm.selftest   # the real thing

Run this first on a new machine. If a Pyfhel call behaves differently from
what backend.py expects, this is where it shows, one primitive at a time.
"""

from __future__ import annotations

import sys
import time

import numpy as np

from . import backend as fhe
from .circuit import forward, pack_input, prepare
from .model import CTX, EMB, HIDDEN, N, VOCAB, plain_scores

TOL = 1e-5  # exact scale management; rounding scales would fail this
failures = 0


def check(label: str, got: np.ndarray, want: np.ndarray, tol: float = TOL) -> None:
    global failures
    err = float(np.max(np.abs(np.asarray(got) - np.asarray(want))))
    ok = err < tol
    failures += 0 if ok else 1
    print(f"  {'ok  ' if ok else 'FAIL'} {label:<38} max error {err:.2e}")


def main() -> None:
    rng = np.random.default_rng(1)
    t0 = time.perf_counter()
    owner = fhe.create_owner()
    print(f"backend {owner.name}: keys in {time.perf_counter()-t0:.1f}s, {owner.slots} slots")

    # The server only ever gets the public bundle.
    bundle = owner.export_public()
    server = fhe.from_public(bundle)
    print(f"server-side backend has secret key: {server.secret_key_present()}")
    if server.secret_key_present():
        print("  FAIL server must not hold a secret key")
        sys.exit(1)

    def roundtrip(ct):
        """Send to the server and back, as the real protocol does."""
        return server.ct_from_bytes(owner.ct_to_bytes(ct))

    def back(ct):
        return owner.decrypt(owner.ct_from_bytes(server.ct_to_bytes(ct)))

    a = rng.uniform(-1, 1, 128)
    b = rng.uniform(-1, 1, 128)
    w = rng.uniform(-1, 1, 128)
    ca, cb = roundtrip(owner.encrypt(a)), roundtrip(owner.encrypt(b))

    print("primitives")
    check("encrypt / decrypt", back(ca)[:128], a)
    check("add", back(server.add(ca, cb))[:128], a + b)
    check("sub", back(server.sub(ca, cb))[:128], a - b)
    check("add_plain", back(server.add_plain(ca, w))[:128], a + w)
    check("mul_plain", back(server.mul_plain(ca, w))[:128], a * w)
    check("mul (ciphertext x ciphertext)", back(server.mul(ca, cb))[:128], a * b)
    check("square", back(server.square(ca))[:128], a * a)
    check("rotate left 5", back(server.rotate(ca, 5))[:123], a[5:])
    check("rotate right 64", back(server.rotate(ca, -64))[64:128], a[:64])
    check("add across levels (lvl1 + lvl0)",
          back(server.add(server.mul_plain(ca, w), cb))[:128], a * w + b)
    c3 = server.mul_plain(server.square(server.mul_plain(ca, w)), w)
    check("three levels deep", back(c3)[:128], (a * w) ** 2 * w)
    try:
        server.square(c3)
        print("  FAIL fourth multiplication should raise DepthExceeded")
        failures_inc()
    except fhe.DepthExceeded:
        print("  ok   fourth multiplication refused (depth budget)")

    print("full circuit (random weights, same shapes as the trained model)")
    V = len(VOCAB)
    W1 = rng.normal(0, 0.3, (HIDDEN, CTX * EMB))
    b1 = rng.normal(0, 0.1, HIDDEN)
    W2 = rng.normal(0, 0.3, (V, HIDDEN))
    b2 = rng.normal(0, 0.1, V)
    m = prepare(W1, b1, W2, b2, N)
    x = rng.normal(0, 0.5, CTX * EMB)
    t1 = time.perf_counter()
    out = forward(server, roundtrip(owner.encrypt(pack_input(x, N))), m)
    dt = time.perf_counter() - t1
    got = back(out)[:V]
    want = plain_scores(x, W1, b1, W2, b2)
    check("forward pass vs plaintext", got, want, tol=1e-4)
    print(f"  one encrypted forward pass: {dt:.2f}s, levels used {server.level(out)}")
    print(f"  ciphertext size: {len(owner.ct_to_bytes(owner.encrypt(x)))/1e6:.2f} MB")

    print("spot checks (trained model): honest answers pass, wrong ones are caught")
    try:
        from .model import embed, load_client_part, load_server_part
        from .spotcheck import SpotChecks
        spot = SpotChecks(1.0, seed=3)
        C, _, _ = load_client_part()
        tm = prepare(*load_server_part())
    except FileNotFoundError as e:
        print(f"  skipped: {e}")
    else:
        for _ in range(2):
            i, ctx = spot.pick()
            out = forward(server, roundtrip(owner.encrypt(pack_input(embed(C, ctx), N))), tm)
            for label, scores, want_ok in (
                    ("honest answer passes", back(out), True),
                    ("wrong answer caught", back(server.add_plain(out, rng.normal(0, 4, 32))), False)):
                ok, diff = spot.check(i, scores)
                good = ok == want_ok
                if not good:
                    failures_inc()
                print(f"  {'ok  ' if good else 'FAIL'} {label:<38} off by {diff:.2e}")

    print("\nALL OK" if failures == 0 else f"\n{failures} CHECK(S) FAILED")
    sys.exit(1 if failures else 0)


def failures_inc() -> None:
    global failures
    failures += 1


if __name__ == "__main__":
    main()
