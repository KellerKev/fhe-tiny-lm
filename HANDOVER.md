# Handover: fhe-tiny-lm

Status on 2026-12-14: **runs end to end** on macOS (Apple M4, osx-arm64) with Pyfhel 3.5.0. No code changes were needed.

## What was checked

| Item | State |
|---|---|
| `pixi install` (Pyfhel 3.5.0 compiled from source with bundled SEAL) | works; on macOS needs `MACOSX_DEPLOYMENT_TARGET=13.0` (see below) |
| `selftest-plain` | all checks pass |
| `selftest` (real CKKS) | all checks pass; forward pass 0.81 s, ciphertext 0.86 MB |
| Spot checks | `selftest` (plain and CKKS): honest answers pass at about 1e-5, wrong answers caught at about 7; CLI and browser runs against `server-cheating` stop at the first failed check |
| `train`, `server`, `client --verify`, `seen` | work; largest encrypted-vs-plain score difference 3.1e-5 (was 4.5e-4 with rounded scales), top letter identical on every step |
| Exact scale management (no `round_scale`) | done; per-multiplication error 1.2e-6 → 1.2e-8, forward pass 2.1e-5 → 1.4e-6; selftest tolerances tightened to 1e-5 / 1e-4 |
| Pyfhel level/scale assumptions below | confirmed against the installed 3.5.0 |
| Sizes and timings in the README | measured on the M4 |
| Browser demo (`pixi run ui`) | key and session (122 MB public material, server reports no secret key), names streamed letter by letter; every server log entry's sha256 matches the bytes the client sent. Light and dark mode and `?autoplay` checked with headless Chrome |
| Linux build | linux-aarch64 in Docker (`ghcr.io/prefix-dev/pixi`): `pixi install --locked`, `selftest-plain` and `selftest` pass. linux-64 is locked but not built here; the same Pyfhel build passes on linux-64 in fhe-blind-agent's Docker image |

## Install note (macOS)

Pyfhel compiles fine, but uv tags the wheel with the running macOS version (e.g. `macosx_27_0_arm64`) and pixi then rejects it as incompatible. Install with:

    MACOSX_DEPLOYMENT_TARGET=13.0 pixi install

On Linux, SEAL's build needs `git` (it clones its third-party libraries) and a plain `ar`. pixi.toml adds conda-forge `binutils` for the Linux targets. Without it, Pyfhel builds "successfully" but `libAfhel.so` is missing every SEAL symbol and the import fails.

## Next steps

1. `pixi run fetch-names` and retrain: the 195 built-in names make the model repeat itself.
2. Pass the exact rotation steps to `rotateKeyGen` (1…63 and −64). Rotation keys are 117 MB of the session setup.

## Pyfhel details that the code depends on

These were read from the 3.5.0 source and are the most likely places for surprises:

- **The level counter lives only in Python.** `multiply`, `multiply_plain` and `square` increment `ctxt.mod_level`. `rescale_to_next` does *not*. A ciphertext loaded from bytes starts at level 0. `backend.py` therefore stores the level as the first byte of every serialised ciphertext and restores it.
- **A context loaded from bytes has default scale 1.** The server side never relies on the default: every `encodeFrac` passes `scale=` explicitly.
- **Rotation keys** are generated for power-of-two steps (`rotateKeyGen()` with no list). Other steps are composed from them, which is slower. If rotations dominate the time, pass the exact steps (1…63 and −64) to `rotateKeyGen`.
- **Scales are exact, never rounded.** A rescale divides the scale by the dropped prime (close to, not equal to, 2^40). `mul_plain` encodes its plaintext at `prime × 2^40 / ct.scale`, so the result lands exactly on 2^40. The primes are in the public metadata because a context loaded from bytes does not expose `he.qi`. Ciphertext × ciphertext products keep an exactly tracked off-2^40 scale until the next `mul_plain`; `_align` brings a drifted scale back with one multiplication by ones if two such values must be added.

## Spot checks (integrity)

The client can't recompute the model, so `spotcheck.py` mixes test queries with known answers (`model/spot_checks.npz`: 64 real contexts from the training data and their plaintext scores, written by `train` or `model spotchecks`) into real ones: before each real query, with probability `--spot-checks` (default 0.25). Tolerance 1e-3 (honest error about 3e-5). A failed check stops the client; the browser demo marks every name from that run untrusted. `FHE_CHEAT=0.3` (`pixi run server-cheating`) adds N(0, 4) noise to 30% of answers with `add_plain`; `/demo/cheat?rate=` switches it at runtime only when the server runs with `FHE_DEMO=1`, which `ui` sets for the server it starts. Checked: honest runs pass every spot check (CLI and browser); a cheating server is caught at its first spot check (CLI, browser, selftest).

## Browser demo

`pixi run ui` (`fhe_lm/ui_server.py`) is the client with a page on top: it holds the key, encrypts, decrypts and picks letters exactly like `client.py`, and streams each step to the page as server-sent events. The model server stays a separate process; `ui` starts `uvicorn fhe_lm.server:app` on 127.0.0.1:8765 if nothing answers there and stops it on exit. The right-hand panel is the server's own log (`/seen?last=n`, matched by session), so the page shows what the server recorded rather than what the client assumes. One run at a time (409 otherwise). The first start trains the model if `model/` is empty.

## Ideas for the real demo

- Show the cost curve: time per letter at n = 8192 / 16384 / 32768.
- Optimisation to show off: baby-step giant-step rotations (√N instead of N rotations per layer).
- Stretch goal: a tiny single-head attention block with a polynomial softmax approximation. It needs more depth than SEAL allows without bootstrapping, so it would need OpenFHE instead of Pyfhel.

## Related

- Companion repo: `fhe-blind-agent` (an LLM agent that computes on encrypted data through tools).
- Background: the Snowflake + Pyfhel post on kevinkeller.org (13 November 2026).
