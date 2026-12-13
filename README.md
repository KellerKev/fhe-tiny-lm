# fhe-tiny-lm

**A language model that autocompletes names it never sees.**

You type the start of a name. A server runs a neural network on it and sends back the next letter's scores. The server never sees your letters or its own answers. It computes on encrypted numbers and returns encrypted numbers. Only your machine can read them.

This is the idea behind fully homomorphic encryption (FHE) for AI inference, shrunk until it runs on a laptop.

## Why it matters

Using a hosted model normally means trusting the host with your prompt. Contracts, regions and hardware enclaves reduce that trust. FHE removes it, because the host only ever handles ciphertext. The cost today is speed: every operation is thousands of times slower. This demo makes both sides tangible:

- **The promise:** the server's own log shows nothing readable.
- **The price:** each letter costs seconds and megabytes, not microseconds and bytes.

## How it works

```mermaid
sequenceDiagram
    participant C as Client (secret key)
    participant S as Server (model weights, public keys only)
    C->>S: public context, public key, relinearisation and rotation keys
    loop one round trip per letter
        C->>C: embed the last 3 letters, encrypt (CKKS)
        C->>S: ciphertext (~1 MB)
        S->>S: W1·x + b1 → x² → W2·h + b2, all on ciphertext
        S->>C: encrypted scores for 27 letters
        C->>C: decrypt, pick the next letter
    end
```

The model is deliberately small and FHE-friendly:

| Part | Choice | Why |
|---|---|---|
| Input | 3 letters × 8-value embedding | the client embeds locally, so the server gets numbers, not letters |
| Hidden layer | 64 units, **x²** activation | FHE computes polynomials; ReLU is a comparison |
| Depth | 2 layers + 1 square = 3 multiplications | Pyfhel/SEAL cannot "bootstrap" (refresh noise), so the circuit must fit the modulus chain |
| Matrix × vector | diagonal method: 64 rotations + 64 multiplications per layer | the standard way to multiply a plaintext matrix by a packed ciphertext |
| Next letter | chosen on the client | picking the highest score is a comparison, which CKKS handles badly |

The server's weights are plaintext. The server knows the model, just not your data.

## Quick start

Requires [pixi](https://pixi.sh). The first install compiles Pyfhel and Microsoft SEAL, which takes several minutes.

```bash
pixi install
pixi run selftest-plain   # logic check, no encryption involved
pixi run selftest         # every encrypted primitive against numpy
pixi run train            # ~1 minute, writes model/client_part.npz and model/server_part.npz

pixi run server           # terminal 1
pixi run client -- --prefix ka --count 3 --verify   # terminal 2
pixi run seen             # what the server observed
```

`--verify` is a development aid: it loads the server's weights on the client to show that the encrypted scores match the plaintext maths. Leave it out for the honest demo.

`pixi run fetch-names` swaps the built-in ~200 names for ~32,000, which gives better names without changing anything else.

## What the server sees

One line per letter, in `logs/server_view.jsonl` and at `GET /seen`:

```json
{"event": "step", "received": "1.05 MB", "received_sha256": "3f9a…", "computed_seconds": 2.4,
 "sent": "0.52 MB", "levels_used": 3, "can_decrypt": false}
```

Sizes and timings are illustrative until measured on the target machine.

## Limits

This is a teaching demo, not a security product.

- **Scale:** a 3-letter context and about 3,600 weights, not an 8-billion-parameter model. There is no attention layer.
- **Correctness:** a dishonest server can return a wrong ciphertext, and the client cannot tell.
- **Metadata:** the server sees request sizes, timing and how many letters you generate.
- **Precision:** CKKS is approximate. The scores differ from plaintext in the fourth to sixth decimal place.
- **No review:** the parameters (n = 16384, 3 × 40-bit levels, 128-bit security per SEAL's defaults) have not been reviewed by a cryptographer.

## Layout

```
fhe_lm/backend.py   Pyfhel CKKS backend + a plain numpy stand-in with the same interface
fhe_lm/circuit.py   the encrypted forward pass (diagonal method, x², slot layout)
fhe_lm/model.py     training in numpy; weights split into client and server parts
fhe_lm/server.py    FastAPI: /session, /step, /seen
fhe_lm/client.py    key generation, encryption, letter-by-letter generation
fhe_lm/selftest.py  primitive-by-primitive checks against numpy
```

## Contact

[kevinkeller.org/contact](https://kevinkeller.org/contact)
