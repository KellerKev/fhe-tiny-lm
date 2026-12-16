<p align="center"><img src="docs/logo.svg" alt="fhe-tiny-lm: a language model that autocompletes names it never sees" width="100%"></p>

<p align="center">
<img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue"> <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-blue"> <img alt="Encryption: CKKS" src="https://img.shields.io/badge/encryption-CKKS-2ea44f"> <img alt="Runs on a laptop" src="https://img.shields.io/badge/runs%20on-a%20laptop-8250df">
</p>

## In plain words

Think of a glovebox in a lab: a sealed box with gloves built into the side. You can work on what's inside without ever touching or seeing it directly.

- 🔒 **You put your text in a locked box** on your own device. Only you have the key.
- 🧤 **The AI server works through the gloves.** It runs its model on the contents of the box without being able to open it.
- 📦 **It hands back another locked box** holding the answer, which it can't read either.
- 🔑 **You unlock the answer** on your device.

The locked box is real: *homomorphic encryption* lets a computer calculate with data it cannot read. This project shows it with a tiny AI that suggests how a name continues, one letter at a time.

## The problem

Every time you use an online AI, the provider receives what you type. Contracts, data-protection rules and "we don't store your data" promises reduce the risk, but in the end you have to trust them. For medical notes, legal drafts or HR cases, that's often a reason not to use AI at all.

```mermaid
flowchart LR
    Y["🧑 You type<br/>sensitive text"] --> S["☁️ AI server"]
    S --> A["💬 Answer"]
    S -.-> E["👀 The provider<br/>can read your text"]
    classDef bad fill:#fee2e2,stroke:#dc2626,color:#111
    class E bad
```

## The solution

The text is locked before it leaves your device, and it stays locked the whole time it's on the server.

```mermaid
flowchart LR
    Y["🧑 You type 'ka'"] --> L["🔒 Locked<br/>on your device"]
    L --> S["☁️ AI server runs<br/>its model on the<br/>locked letters"]
    S --> LA["📦 Locked<br/>suggestion"]
    LA --> U["🔑 Unlocked on<br/>your device:<br/>'karina'"]
    S -.-> LOG["📓 Server's log:<br/>only sizes and timings"]
    classDef lock fill:#dcfce7,stroke:#16a34a,color:#111
    classDef mine fill:#dbeafe,stroke:#2563eb,color:#111
    class L,S,LA lock
    class Y,U mine
```

| | Sees your text? | Sees the answer? | Holds the key? |
|---|---|---|---|
| 🧑 You | yes | yes | yes |
| ☁️ The AI server | no | no | no |

The server can't read anything. Could it simply give wrong answers? It could try, but hidden spot checks catch it, and even then it learns nothing.

## What happens in the demo

1. 🔑 **Your computer makes a key pair.** It sends the server only the "public" part, which can lock but never unlock.
2. ⌨️ **You start a name**, for example "ka".
3. 🔒 **Your computer locks the last few letters** and sends them to the server (about one megabyte).
4. 🧤 **The server runs its small neural network on the locked data** and sends back locked scores for every possible next letter.
5. 🔑 **Your computer unlocks the scores**, picks a letter and repeats until the name is complete: karlos, kathana, karina.
6. 📓 **Meanwhile, the server writes down everything it saw:** message sizes, fingerprints, timings, and `can decrypt: false`. Not a single letter.
7. 🔎 **Your computer also checks the server's work.** At random, it slips in test questions whose correct answers it knows. Locked, they look exactly like real ones, so a server that answers wrongly gets caught. See [Can the server cheat?](#can-the-server-cheat)

**The catch:** it's slow and heavy. Each letter costs about a megabyte of traffic and most of a second, for a model with a few thousand parameters. A chatbot like ChatGPT this way is still far off. Small, specialised models on sensitive data already work.

## Where this leads

The model here is tiny on purpose, but the pattern is the one private AI inference needs:

| Today | With FHE inference |
|---|---|
| A hosted model sees every prompt; you trust contracts, regions and enclaves | the host computes on ciphertext and cannot read the prompt or the answer |
| Sensitive text (medical notes, legal drafts, HR cases) stays away from hosted models | small, specialised models (scoring, classification, autocomplete) can run on data the host never sees |
| "Trust us, we don't log" | the server's log is the proof: sizes, hashes, timings, `can decrypt: false` |

For computing on encrypted *tables* with an AI agent planning the work, see [fhe-blind-agent](https://github.com/KellerKev/fhe-blind-agent).

## Try it in your browser

```bash
pixi run ui                # then open http://127.0.0.1:8000
```

Type the start of a name and watch both sides at once: on the left, what your computer sees (the name growing letter by letter, and the model's top guesses); on the right, what the server sees, taken from the server's own log. Each entry there is one locked message: its size, a few of its bytes, how long the server worked on it, and `can read it: no`.

![The browser demo: names on the left, the server's view on the right](docs/ui.png)

- **▶ Play the demo** runs everything on its own. Opening `http://127.0.0.1:8000/?autoplay` starts it straight away.
- **Show technical details** adds the fingerprint of every message, checked against what your computer sent, and the key sizes. It also marks which messages were spot checks, which the server itself can't tell.
- **😈 Make the server cheat** has the server answer about 30% of messages wrongly. The next spot check catches it, and your computer stops trusting it.
- `pixi run ui` is the client: it holds the key, and it starts the model server as a separate program if none is running. The first start trains the model (a few seconds). `--server http://other-host:8765` uses a model server elsewhere.

---

## See it run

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

In technical terms: this is fully homomorphic encryption (FHE, the CKKS scheme) applied to neural-network inference. The server holds the model weights in plaintext and public keys only; the client holds the secret key.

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
    Note over C,S: at random, also a spot check with a known answer, indistinguishable from a real query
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

### Can the server cheat?

Encryption stops the server from *reading* your text. It doesn't stop the server from *answering wrongly*. A server could skip work, run a cheaper model or return noise, all on ciphertexts it can't read. Your computer has no model weights, so it can't simply recompute the answer. That is the usual weak spot of computing on encrypted data. Here it is covered by **hidden spot checks**:

- The model's publisher ships a set of test inputs with their correct scores next to the client's part of the model (`model/spot_checks.npz`, 64 of them, written by `pixi run train`).
- Before each real query, the client sends one of them with a 25% chance (`--spot-checks`, adjustable). Encrypted, a test is indistinguishable from a real query: same size, fresh randomness, no marker.
- The answer must match the known scores to within 0.001, while an honest answer is off by about 0.00003. If it doesn't match, the client stops and treats everything this server said as untrusted.

The server can't answer the tests honestly and cheat on the rest, because it can't tell them apart. A server that answers a fraction *f* of messages wrongly survives *k* spot checks with probability (1 − *f*)^*k*. One wrong answer in four survives ten checks about 6% of the time; a server that always cheats is caught at the first check. In every case cheating breaks the answers, not the lock. The server still learns nothing about your text.

![Caught: the server answered a spot check wrongly, and every name from that run is marked untrusted](docs/cheat.png)

Try it: `pixi run server-cheating` (30% wrong answers) and `pixi run client`, or tick **😈 make the server cheat** in the browser demo. `pixi run selftest` checks that honest answers pass and wrong ones are caught.

What spot checks don't cover: a server built to agree with the model on exactly the published test inputs and differ elsewhere. A second, private set of tests held by an auditor closes that gap. Proofs that an encrypted computation was done correctly (verifiable FHE) would close it for good, but they are still a research topic and far too slow today.

## Quick start

Requires [pixi](https://pixi.sh). The first install compiles Pyfhel 3.5.0 together with Microsoft SEAL, which takes a few minutes.

```bash
pixi install              # on macOS: MACOSX_DEPLOYMENT_TARGET=13.0 pixi install (see below)
pixi run selftest-plain   # logic check, no encryption involved
pixi run selftest         # every encrypted primitive against numpy
pixi run train            # a few seconds; writes the client part, the server part and the spot checks

pixi run server                                      # terminal 1
pixi run client -- --prefix ka --count 3 --verify    # terminal 2
pixi run seen                                        # what the server observed
pixi run server-cheating                             # instead of `server`: 30% wrong answers, caught by spot checks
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
- **Correctness:** checked by hidden spot checks, so a server that cheats is caught with high probability, though not with certainty. See [Can the server cheat?](#can-the-server-cheat)
- **Metadata:** the server sees request sizes, timing and how many letters you generate.
- **Precision:** CKKS is approximate by design. With exact scale management the scores differ from the plaintext computation by about 10⁻⁵, far below the gaps between letters. For results that must be exact, such as money, use BFV (see fhe-blind-agent).
- **No review:** the parameters (n = 16384, 3 × 40-bit levels, SEAL's 128-bit security defaults) have not been reviewed by a cryptographer.

## Layout

```
fhe_lm/backend.py   Pyfhel CKKS backend + a plain numpy stand-in with the same interface
fhe_lm/circuit.py   the encrypted forward pass (diagonal method, x², slot layout)
fhe_lm/model.py     training in numpy; weights split into a client part and a server part
fhe_lm/server.py    FastAPI: /session, /step, /seen (FHE_CHEAT=0.3 for a dishonest server)
fhe_lm/client.py    key generation, encryption, letter-by-letter generation
fhe_lm/spotcheck.py hidden test queries that catch a server answering wrongly
fhe_lm/ui_server.py the browser demo: the client with a web page, streaming each step
fhe_lm/ui/          the page itself: plain HTML, CSS and JavaScript, no external scripts
fhe_lm/selftest.py  primitive-by-primitive checks against numpy
docs/demo.tape      the README animation (vhs docs/demo.tape, with docs/demo-panes.sh)
```

## Related

[fhe-blind-agent](https://github.com/KellerKev/fhe-blind-agent): an AI agent prepares an EU pay-transparency report on encrypted payroll data, with exact results and protection against singling people out.

## License

[MIT](LICENSE)

## Contact

[kevinkeller.org/contact](https://kevinkeller.org/contact)
