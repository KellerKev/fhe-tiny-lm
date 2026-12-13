"""The encrypted forward pass, written against the backend interface.

Slot layout
-----------
CKKS packs a vector of numbers into one ciphertext ("slots"). The client
puts the 24-value input in slots [0, N) and a second copy in [N, 2N)
(N = 64). The copy lets a left rotation by i read x[(j+i) mod N] in slot j,
which is what the diagonal method below needs.

Matrix times encrypted vector (Halevi-Shoup diagonal method)
------------------------------------------------------------
    W x  =  sum over i of  diag_i  *  rotate_left(x, i)
    diag_i[j] = W[j, (j+i) mod N]

That is N rotations and N plaintext multiplications per layer. The
multiplications all happen at the same depth, so a layer costs one level.

Depth budget (CKKS without bootstrapping): W1 -> square -> W2 = 3 levels.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class ServerModel:
    N: int
    d1: list[np.ndarray]   # diagonals of padded W1
    b1: np.ndarray         # padded to N
    d2: list[np.ndarray]   # diagonals of padded W2
    b2: np.ndarray         # padded to N


def diagonals(W: np.ndarray, N: int) -> list[np.ndarray]:
    Wp = np.zeros((N, N))
    Wp[: W.shape[0], : W.shape[1]] = W
    j = np.arange(N)
    return [Wp[j, (j + i) % N] for i in range(N)]


def prepare(W1, b1, W2, b2, N: int) -> ServerModel:
    def pad(v):
        out = np.zeros(N)
        out[: v.size] = v
        return out

    return ServerModel(N=N, d1=diagonals(W1, N), b1=pad(b1),
                       d2=diagonals(W2, N), b2=pad(b2))


def pack_input(x: np.ndarray, N: int) -> np.ndarray:
    """Client side: input in [0, N) and again in [N, 2N)."""
    v = np.zeros(2 * N)
    v[: x.size] = x
    v[N : N + x.size] = x
    return v


def matvec(be, ct, diags: list[np.ndarray]):
    acc = None
    for i, d in enumerate(diags):
        if not np.any(d):
            continue
        rotated = ct if i == 0 else be.rotate(ct, i)
        term = be.mul_plain(rotated, d)  # d is zero beyond N, so slots >= N stay 0
        acc = term if acc is None else be.add(acc, term)
    return acc


def forward(be, ct_x, m: ServerModel):
    """Encrypted input in, encrypted 27 scores (slots 0..26) out."""
    z = be.add_plain(matvec(be, ct_x, m.d1), m.b1)   # level 1
    h = be.square(z)                                  # level 2
    h_rep = be.add(h, be.rotate(h, -m.N))             # copy into [N, 2N)
    return be.add_plain(matvec(be, h_rep, m.d2), m.b2)  # level 3
