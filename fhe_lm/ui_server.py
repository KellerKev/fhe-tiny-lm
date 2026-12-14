"""The browser demo: the client side of fhe-tiny-lm, with a web page on top.

    pixi run ui            # then open http://127.0.0.1:8000

This process plays *your computer*: it holds the secret key, embeds and
encrypts the letters, and decrypts the scores, exactly like ``client.py``.
The model server stays a separate process (``fhe_lm.server`` on port 8765);
if none is running, this starts one and stops it again on exit.

The page shows both sides of every step: on the left what your computer
knows (letters, top suggestions), on the right what the server logged
about the same message, fetched from the server's own ``/seen`` log.
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import backend as fhe
from .circuit import pack_input
from .model import MODEL_DIR, embed, load_client_part

ROOT = Path(__file__).resolve().parent.parent
UI = Path(__file__).resolve().parent / "ui"
SERVER = "http://127.0.0.1:8765"
N_SLOTS = 64
MAX_PREFIX = 8

app = FastAPI(title="fhe-tiny-lm browser demo")
app.mount("/static", StaticFiles(directory=UI), name="static")

_lock = threading.Lock()
_state: dict = {}          # be, sid, key info; created on first use


@app.get("/")
def index() -> FileResponse:
    return FileResponse(UI / "index.html")


@app.get("/logo.svg")
def logo() -> FileResponse:
    return FileResponse(ROOT / "docs" / "logo.svg", media_type="image/svg+xml")


def _http() -> httpx.Client:
    return httpx.Client(base_url=_state.get("server", SERVER), timeout=600)


def _connect(fresh: bool = False) -> dict:
    """Make a key pair (once) and open a session with the server."""
    if fresh or "be" not in _state:
        t0 = time.perf_counter()
        be = fhe.create_owner()
        bundle = be.export_public()
        _state.update(be=be, bundle=bundle, key_seconds=round(time.perf_counter() - t0, 2))
    be, bundle = _state["be"], _state["bundle"]
    with _http() as http:
        r = http.post("/session", json=fhe.bundle_to_json(bundle))
        r.raise_for_status()
        info = r.json()
    _state["sid"] = info["session"]
    return {
        "backend": be.name,
        "encrypted": be.name != "plain",
        "key_seconds": _state["key_seconds"],
        "sent_mb": {k: round(len(v) / 1e6, 2) for k, v in bundle.items()},
        "sent_total_mb": round(sum(len(v) for v in bundle.values()) / 1e6, 1),
        "secret_key_here": be.secret_key_present(),
        "secret_key_on_server": info["secret_key_present"],
        "session": info["session"],
    }


@app.post("/api/connect")
def connect():
    with _lock:
        try:
            return _connect(fresh=True)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"model server not reachable: {e}") from e


def _server_entry(http: httpx.Client, sid: str) -> dict | None:
    """The server's own log line for our latest step."""
    for e in reversed(http.get("/seen", params={"last": 10}).json()):
        if e.get("session") == sid and e.get("event") == "step":
            return e
    return None


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


def _complete(prefix: str, count: int, temperature: float):
    C, vocab, ctx_len = load_client_part()
    stoi = {c: i for i, c in enumerate(vocab)}
    rng = np.random.default_rng()
    if "sid" not in _state:
        yield _sse({"type": "keys", **_connect()})
    be, sid = _state["be"], _state["sid"]
    with _http() as http:
        for n in range(count):
            name = prefix
            ctx = ([0] * ctx_len + [stoi[c] for c in name])[-ctx_len:]
            yield _sse({"type": "name", "n": n, "prefix": name})
            while len(name) < 12:
                payload = be.ct_to_bytes(be.encrypt(pack_input(embed(C, ctx), N_SLOTS)))
                t0 = time.perf_counter()
                r = http.post("/step", content=payload, headers={
                    "x-session": sid, "content-type": "application/octet-stream"})
                if r.status_code == 404:          # server restarted: new session, same key
                    sid = _connect()["session"]
                    r = http.post("/step", content=payload, headers={
                        "x-session": sid, "content-type": "application/octet-stream"})
                r.raise_for_status()
                rtt = time.perf_counter() - t0
                scores = be.decrypt(be.ct_from_bytes(r.content))[: len(vocab)]
                s = scores / max(temperature, 1e-6)
                p = np.exp(s - s.max())
                p /= p.sum()
                ix = int(np.argmax(p)) if temperature <= 0 else int(rng.choice(len(vocab), p=p))
                top = np.argsort(p)[::-1][:3]
                mid = len(payload) // 2
                yield _sse({
                    "type": "letter", "n": n, "letter": "" if ix == 0 else vocab[ix],
                    "top": [[vocab[int(t)], round(float(p[t]), 3)] for t in top],
                    "sent_mb": round(len(payload) / 1e6, 2),
                    "got_mb": round(len(r.content) / 1e6, 2),
                    "sha": hashlib.sha256(payload).hexdigest()[:16],
                    "sample": payload[mid:mid + 24].hex(" "),
                    "rtt": round(rtt, 2),
                    "server": _server_entry(http, sid),
                })
                if ix == 0:
                    break
                name += vocab[ix]
                ctx = ctx[1:] + [ix]
            yield _sse({"type": "done_name", "n": n, "name": name})


@app.get("/api/complete")
def complete(prefix: str = "", count: int = 3, temperature: float = 0.8):
    prefix = prefix.strip().lower()
    _, vocab, _ = load_client_part()
    if len(prefix) > MAX_PREFIX or any(c not in vocab[1:] for c in prefix):
        raise HTTPException(400, f"use up to {MAX_PREFIX} letters a-z")
    count = max(1, min(count, 5))
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "already running")

    def stream():
        try:
            yield from _complete(prefix, count, temperature)
            yield _sse({"type": "done"})
        except Exception as e:  # shown on the page instead of a broken stream
            yield _sse({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            _lock.release()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


def _server_up(url: str) -> bool:
    try:
        return httpx.get(url + "/", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--server", default=SERVER,
                    help="model server URL; started here if it is the default and not running")
    args = ap.parse_args()
    _state["server"] = args.server.rstrip("/")

    if not (MODEL_DIR / "server_part.npz").exists():
        print("no trained model yet: training (a few seconds) ...", flush=True)
        subprocess.run([sys.executable, "-m", "fhe_lm.model", "train"], check=True, cwd=ROOT)

    if not _server_up(_state["server"]):
        if _state["server"] != SERVER:
            sys.exit(f"model server {_state['server']} is not reachable")
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "fhe_lm.server:app",
                                 "--host", "127.0.0.1", "--port", "8765", "--log-level", "warning"],
                                cwd=ROOT)
        atexit.register(proc.terminate)
        # uvicorn re-raises SIGTERM after shutting down; exit normally so atexit runs.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        for _ in range(100):
            if _server_up(SERVER):
                break
            time.sleep(0.1)
        else:
            sys.exit("the model server did not start")
        print(f"model server started as a separate process (pid {proc.pid}) on {SERVER}")
    else:
        print(f"using the model server at {_state['server']}")

    print(f"open http://{args.host}:{args.port}  (Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
