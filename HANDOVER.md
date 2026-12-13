# Handover: fhe-tiny-lm

Status on 2026-12-13: **code written, never run.** It was prepared on a machine where it was not allowed to run. Only a Python syntax check passed. Expect a short round of fixes on the first run.

## What was checked, what was not

| Item | State |
|---|---|
| Python syntax of all modules | checked (`py_compile`) |
| Pyfhel 3.5.0 method names and signatures used in `backend.py` | checked against the 3.5.0 source archive |
| Pyfhel actually building on the target machine | **not checked** (no wheels for 3.5.0; it compiles SEAL) |
| Self-test, training, server, client | **not run** |
| Sizes and timings in the README | **placeholders**, replace with measured values |

## First session on the new server

1. `pixi install`
   - If the Pyfhel build fails, try the system compiler (`apt install build-essential cmake`) and remove `cxx-compiler` from `pixi.toml`, or pin `Pyfhel = "==3.4.3"`.
2. `pixi run selftest-plain`. This checks the circuit and protocol with plain numpy and must pass before anything else.
3. `pixi run selftest`. This checks every Pyfhel primitive separately. A failure points at one method in `backend.py` (`PyfhelBackend`).
4. `pixi run train`, then `pixi run server` and `pixi run client -- --verify`.
5. Measure: ciphertext sizes, seconds per letter, key sizes. Put the real numbers into the README.

## Pyfhel details that the code depends on

These were read from the 3.5.0 source and are the most likely places for surprises:

- **The level counter lives only in Python.** `multiply`, `multiply_plain` and `square` increment `ctxt.mod_level`. `rescale_to_next` does *not*. A ciphertext loaded from bytes starts at level 0. `backend.py` therefore stores the level as the first byte of every serialised ciphertext and restores it.
- **A context loaded from bytes has default scale 1.** The server side never relies on the default: every `encodeFrac` passes `scale=` explicitly.
- **Rotation keys** are generated for power-of-two steps (`rotateKeyGen()` with no list). Other steps are composed from them, which is slower. If rotations dominate the time, pass the exact steps (1…63 and −64) to `rotateKeyGen`.
- **Scales** are rounded back to exactly 2^40 after each rescale (`round_scale`). This adds a relative error of about 1e-6, which is fine here.

## Ideas for the real demo

- Side-by-side terminal: client output on the left, `pixi run seen` tailing on the right.
- Show the cost curve: time per letter at n = 8192 / 16384 / 32768.
- Optimisation to show off: baby-step giant-step rotations (√N instead of N rotations per layer).
- Stretch goal: a tiny single-head attention block with a polynomial softmax approximation. It needs more depth than SEAL allows without bootstrapping, so it would need OpenFHE instead of Pyfhel.

## Related

- Companion repo: `fhe-blind-agent` (an LLM agent that computes on encrypted data through tools).
- Background: the Snowflake + Pyfhel post on kevinkeller.org (13 November 2026).
