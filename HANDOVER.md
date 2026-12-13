# Handover: fhe-tiny-lm

Status on 2026-12-13: **runs end to end** on macOS (Apple M4, osx-arm64) with Pyfhel 3.5.0. No code changes were needed.

## What was checked

| Item | State |
|---|---|
| `pixi install` (Pyfhel 3.5.0 compiled from source with bundled SEAL) | works; on macOS needs `MACOSX_DEPLOYMENT_TARGET=13.0` (see below) |
| `selftest-plain` | all checks pass |
| `selftest` (real CKKS) | all checks pass; forward pass 0.81 s, ciphertext 0.86 MB |
| `train`, `server`, `client --verify`, `seen` | work; largest encrypted-vs-plain score difference 4.5e-4, top letter identical on every step |
| Pyfhel level/scale assumptions below | confirmed against the installed 3.5.0 |
| Sizes and timings in the README | measured on the M4 |
| Linux build | not tried yet |

## Install note (macOS)

Pyfhel compiles fine, but uv tags the wheel with the running macOS version (e.g. `macosx_27_0_arm64`) and pixi then rejects it as incompatible. Install with:

    MACOSX_DEPLOYMENT_TARGET=13.0 pixi install

On Linux the HANDOVER fallbacks still apply if the build fails: the system compiler (`apt install build-essential cmake`) without `cxx-compiler`, or `Pyfhel = "==3.4.3"`.

## Next steps

1. `pixi run fetch-names` and retrain: the 195 built-in names make the model repeat itself.
2. Pass the exact rotation steps to `rotateKeyGen` (1…63 and −64). Rotation keys are 117 MB of the session setup.
3. Optional: drop `round_scale` and encode plaintexts at the level's prime instead; it removes the ~1e-6 relative error per rescale.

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
