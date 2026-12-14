# fhe-tiny-lm

![License: MIT](https://img.shields.io/badge/license-MIT-blue) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue) ![Encryption: CKKS](https://img.shields.io/badge/encryption-CKKS-2ea44f) ![Runs on a laptop](https://img.shields.io/badge/runs%20on-a%20laptop-8250df)

**A language model that autocompletes names it never sees.**

You type the start of a name. A server runs a neural network on it and sends back scores for the next letter. The server never sees your letters, and it never sees its own answers either. It computes on encrypted numbers and returns encrypted numbers. Only your machine holds the key to read them.

This is fully homomorphic encryption (FHE) applied to AI inference, shrunk until it runs on a laptop in under a second per letter.

![Left: the client generates names. Right: everything the server ever sees.](docs/demo.gif)

```text
name 1: 'ke'
  + 'v'   top3 v d b   sent 0.86 MB  got 0.26 MB  0.8s
  + 'i'   top3 i . c   sent 0.86 MB  got 0.26 MB  0.8s
  + 'n'   top3 n c a   sent 0.86 MB  got 0.26 MB  0.8s
  ...
  => kevincentin
```

And at the same moment, the server's own log (`pixi run seen`; the terminal shows a one-line summary of each entry):

```json
{"event": "step", "received": "0.86 MB", "received_sha256": "64778660c78a9f15",
 "computed_seconds": 0.79, "sent": "0.26 MB", "levels_used": 3, "can_decrypt": false}
```

## Why it matters

Using a hosted model normally means trusting the host with your prompt. Contracts, data regions and hardware enclaves reduce that trust. FHE removes it, because the host only ever handles ciphertext. The price today is cost: every operation is many thousands of times more expensive than in plaintext. This demo makes both sides tangible:

- **The promise:** the server's own log shows nothing readable, only sizes, hashes and timings.
- **The price:** each letter costs about a megabyte and most of a second. In plaintext it would be a few hundred bytes and microseconds.

## Where this leads

The model here is tiny on purpose, but the pattern is the one private AI inference needs:

| Today | With FHE inference |
|---|---|
| A hosted model sees every prompt; you trust contracts, regions and enclaves | the host computes on ciphertext and cannot read the prompt or the answer |
| Sensitive text (medical notes, legal drafts, HR cases) stays away from hosted models | small, specialised models (scoring, classification, autocomplete) can run on data the host never sees |
| "Trust us, we don't log" | the server's log is the proof: sizes, hashes, timings, `can decrypt: false` |

What it costs today: about a megabyte and most of a second per letter for a model with a few thousand parameters. Large language models under FHE are still far away. Small models on sensitive data, like this one, already work.

For computing on encrypted *tables* with an AI agent planning the work, see [fhe-blind-agent](https://github.com/KellerKev/fhe-blind-agent).

## How it works

```mermaid
sequenceDiagram
    participant C as Client (secret key)
    participant S as Server (model weights, public keys only)
    C->>S: public context, public key, relinearisation and rotation keys
    loop one round trip per letter
        C->>C: embed the last 3 letters, encrypt (CKKS)
        C->>S: ciphertext (0.86 MB)
        S->>S: W1·x + b1 → x² → W2·h + b2, all on ciphertext
        S->>C: encrypted scores for 27 letters (0.26 MB)
        C->>C: decrypt, pick the next letter
    end
```

The model is deliberately small and FHE-friendly:

| Part | Choice | Why |
|---|---|---|
| Input | 3 letters × 8-value embedding | the client embeds locally, so the server gets numbers, not letters |
| Hidden layer | 64 units, **x²** activation | FHE computes polynomials; ReLU would need a comparison |
| Depth | 2 layers + 1 square = 3 multiplications | Pyfhel/SEAL cannot bootstrap (refresh the noise budget), so the whole circuit must fit the modulus chain |
| Matrix × vector | diagonal method: up to 64 rotations and 64 plaintext multiplications per layer | the standard way to multiply a plaintext matrix by a packed ciphertext |
| Next letter | chosen on the client | picking the highest score is a comparison, which CKKS handles badly |
| Scales | tracked exactly, never rounded | each plaintext is encoded at the scale that makes the rescaled result land exactly on 2^40; rounding instead would add about 10⁻⁶ relative error per layer |

The server's weights are plaintext. The server knows the model, just not your data.

## Quick start

Requires [pixi](https://pixi.sh). The first install compiles Pyfhel 3.5.0 together with Microsoft SEAL, which takes a few minutes.

```bash
pixi install              # on macOS: MACOSX_DEPLOYMENT_TARGET=13.0 pixi install (see below)
pixi run selftest-plain   # logic check, no encryption involved
pixi run selftest         # every encrypted primitive against numpy
pixi run train            # a few seconds; writes model/client_part.npz and model/server_part.npz

pixi run server                                      # terminal 1
pixi run client -- --prefix ka --count 3 --verify    # terminal 2
pixi run seen                                        # what the server observed
```

`--verify` is a development aid. It loads the server's weights on the client to show that the encrypted scores match the plaintext maths. Leave it out for the honest demo.

`pixi run fetch-names` replaces the built-in 195 names with about 32,000. The model gets noticeably better and nothing else changes.

**macOS:** Pyfhel has no prebuilt wheels, so it is compiled locally. On recent macOS versions the compiled wheel is tagged with the running OS version, which pixi then refuses to install. Setting `MACOSX_DEPLOYMENT_TARGET=13.0` for the install fixes this. On Linux, the build only needs `git` on the path, because SEAL fetches its third-party libraries while building.

## Measured

Apple M4, macOS, CKKS with n = 16384 (8192 slots), scale 2^40, three 40-bit levels:

| | |
|---|---|
| Key generation (client) | 0.2–0.7 s |
| One encrypted forward pass (server) | 0.8 s |
| Ciphertext sent per letter | 0.86 MB |
| Encrypted scores returned per letter | 0.26 MB |
| Public key | 1.1 MB |
| Relinearisation key | 4.5 MB |
| Rotation keys (sent once per session) | 117 MB |
| Largest difference, encrypted vs plaintext scores | 3 × 10⁻⁵ (top letter identical on every step) |

Most of the session setup is rotation keys: they are generated for every power-of-two step, and the server composes the other steps from them. Generating keys only for the steps the circuit uses would shrink the setup considerably.

## Limits

This is a teaching demo, not a security product.

- **Scale:** a 3-letter context and about 3,600 weights, not a model with billions of parameters. There is no attention layer.
- **Correctness:** a dishonest server can return a wrong ciphertext, and the client cannot tell.
- **Metadata:** the server sees request sizes, timing and how many letters you generate.
- **Precision:** CKKS is approximate by design. With exact scale management the scores differ from the plaintext computation by about 10⁻⁵, far below the gaps between letters. For results that must be exact, such as money, use BFV (see fhe-blind-agent).
- **No review:** the parameters (n = 16384, 3 × 40-bit levels, SEAL's 128-bit security defaults) have not been reviewed by a cryptographer.

## Layout

```
fhe_lm/backend.py   Pyfhel CKKS backend + a plain numpy stand-in with the same interface
fhe_lm/circuit.py   the encrypted forward pass (diagonal method, x², slot layout)
fhe_lm/model.py     training in numpy; weights split into a client part and a server part
fhe_lm/server.py    FastAPI: /session, /step, /seen
fhe_lm/client.py    key generation, encryption, letter-by-letter generation
fhe_lm/selftest.py  primitive-by-primitive checks against numpy
docs/demo.tape      the README animation (vhs docs/demo.tape, with docs/demo-panes.sh)
```

## Related

[fhe-blind-agent](https://github.com/KellerKev/fhe-blind-agent): an AI agent prepares an EU pay-transparency report on encrypted payroll data, with exact results and protection against singling people out.

## License

[MIT](LICENSE)

## Contact

[kevinkeller.org/contact](https://kevinkeller.org/contact)
