"""Spot checks: catch a server that returns wrong answers.

Encryption keeps the server from reading anything, but not from answering
wrongly: it could run a cheaper model, skip work, or return noise. The client
has no weights, so it cannot recompute an answer itself.

Instead it mixes test queries with known correct answers (``model/spot_checks.npz``,
published with the client part) into its real queries, at random positions.
Encrypted, a test query is indistinguishable from a real one, so the server
cannot answer the tests honestly and cheat on the rest. A server that cheats on
a fraction f of messages passes k spot checks with probability (1 - f)^k:
cheating on one message in four survives ten checks about 6% of the time, and
a server that always cheats is caught at the first check.

What it does not catch: a server that computes some *other* function which
happens to agree with the model on all published test inputs. A larger,
private set of spot checks (held by an auditor) closes that gap.
"""

from __future__ import annotations

import numpy as np

from .model import load_spot_checks

# Honest encrypted scores differ from the plaintext ones by about 3e-5.
TOLERANCE = 1e-3


class SpotChecks:
    def __init__(self, rate: float = 0.25, seed: int | None = None):
        self.rate = min(max(rate, 0.0), 1.0)
        self.ctx, self.expected = load_spot_checks() if self.rate > 0 else (None, None)
        self.rng = np.random.default_rng(seed)   # unseeded: OS entropy
        self.passed = 0
        self.failed = 0

    def due(self) -> bool:
        """Send a spot check before the next real query?"""
        return self.rate > 0 and self.rng.random() < self.rate

    def pick(self) -> tuple[int, np.ndarray]:
        i = int(self.rng.integers(len(self.ctx)))
        return i, self.ctx[i]

    def check(self, i: int, scores: np.ndarray) -> tuple[bool, float]:
        exp = self.expected[i]
        diff = float(np.max(np.abs(np.asarray(scores)[: len(exp)] - exp)))
        ok = diff <= TOLERANCE
        if ok:
            self.passed += 1
        else:
            self.failed += 1
        return ok, diff
