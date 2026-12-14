"""The server: holds the model weights, never holds a secret key.

    uvicorn fhe_lm.server:app --port 8765

Endpoints
  POST /session   public context + public/relinearisation/rotation keys (JSON, base64)
  POST /step      one encrypted input (application/octet-stream) -> encrypted scores
  GET  /seen      everything this server has observed, as it observed it (?last=n)

The server logs only what it really receives: sizes, hashes, timings. That
log is the point of the demo: put it next to the client's output.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request, Response

from . import backend as fhe
from .circuit import forward, prepare
from .model import load_server_part

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "server_view.jsonl"

app = FastAPI(title="fhe-tiny-lm server")
_sessions: dict[str, object] = {}
_model = None


def _get_model():
    global _model
    if _model is None:
        _model = prepare(*load_server_part())
    return _model


def _seen(event: dict) -> None:
    event = {"t": time.strftime("%H:%M:%S"), **event}
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(event) + "\n")
    print(_console_line(event), flush=True)


def _console_line(e: dict) -> str:
    """One readable line per event for the terminal; the JSONL log keeps every field."""
    if e["event"] == "session":
        total = sum(e["received_bytes"].values()) / 1e6
        return (f"[server sees] {e['t']} new session, {total:.1f} MB of public keys, "
                f"secret key: {str(e['secret_key_present']).lower()}")
    if e["event"] == "step":
        return (f"[server sees] {e['t']} in {e['received']} (sha256 {e['received_sha256'][:8]}…) "
                f"{e['computed_seconds']:.2f}s, out {e['sent']}, can decrypt: "
                f"{str(e['can_decrypt']).lower()}")
    return f"[server sees] {json.dumps(e)}"


@app.get("/")
def health():
    return {"ok": True, "sessions": len(_sessions)}


@app.post("/session")
async def new_session(request: Request):
    data = await request.json()
    bundle = fhe.bundle_from_json(data)
    be = fhe.from_public(bundle)
    sid = uuid.uuid4().hex[:12]
    _sessions[sid] = be
    _seen({
        "event": "session",
        "session": sid,
        "backend": be.name,
        "received_bytes": {k: len(v) for k, v in bundle.items()},
        "secret_key_present": be.secret_key_present(),
    })
    return {"session": sid, "backend": be.name,
            "secret_key_present": be.secret_key_present()}


@app.post("/step")
async def step(request: Request, x_session: str = Header(...)):
    be = _sessions.get(x_session)
    if be is None:
        raise HTTPException(404, "unknown session")
    body = await request.body()
    t0 = time.perf_counter()
    ct = be.ct_from_bytes(body)
    out = forward(be, ct, _get_model())
    out_bytes = be.ct_to_bytes(out)
    dt = time.perf_counter() - t0
    _seen({
        "event": "step",
        "session": x_session,
        "received": f"{len(body)/1e6:.2f} MB",
        "received_sha256": hashlib.sha256(body).hexdigest()[:16],
        "computed_seconds": round(dt, 2),
        "sent": f"{len(out_bytes)/1e6:.2f} MB",
        "levels_used": be.level(out),
        "can_decrypt": False,
    })
    return Response(out_bytes, media_type="application/octet-stream")


@app.get("/seen")
def seen(last: int = 0):
    """The log; ``?last=n`` returns only the newest n entries."""
    if not LOG.exists():
        return []
    lines = LOG.read_text().splitlines()
    return [json.loads(line) for line in (lines[-last:] if last > 0 else lines)]
