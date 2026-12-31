"""One-page app: paste an address, watch the agent work, read the cited note, record a human decision."""
from __future__ import annotations

import os
import secrets
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from starlette.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.provenance import utc_now_iso
from src.withdrawal import futureagi, metrics
from src.withdrawal.addresses import check_address
from src.withdrawal.agent import Investigation
from src.provenance import REPO_ROOT
from src.withdrawal.sources import SAMPLE_ADDRESSES, SAMPLES
from src.withdrawal.store import CheckStore, DecisionError

STATIC = Path(__file__).parent / "static"
LIBRARY = REPO_ROOT / "demo-site"
INNER = ("/investigate", "/workspace", "/cases", "/q-status-all", "/q-status-pending", "/q-status-approved",
         "/q-status-dismissed")
FILES = {"app.js": "application/javascript", "live.js": "application/javascript", "theme.css": "text/css",
         "shell.js": "application/javascript", "graph.js": "application/javascript", "replay.js": "application/javascript", "app.css": "text/css", "geist.woff2": "font/woff2",
         "geist-mono.woff2": "font/woff2", "scene.js": "application/javascript", "logo.svg": "image/svg+xml",
         "favicon.svg": "image/svg+xml", "wordmark.svg": "image/svg+xml", "wordmark-title.svg": "image/svg+xml", "payment.js": "application/javascript",
         "payment.css": "text/css", "robot-agent.webp": "image/webp", "robot-gate.webp": "image/webp",
         "robot-futureagi.webp": "image/webp"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")


class CheckIn(BaseModel):
    address: str = Field(max_length=120)


class DecisionIn(BaseModel):
    officer: str = Field(max_length=80)
    decision: str = Field(max_length=20)
    reason: str = Field(max_length=500)


def create_app(*, make: Callable[[bool], dict], store: CheckStore, sample: bool, planner: str, tracing: str,
               hosted_eval: bool, max_running: int = 2, payments: dict | None = None) -> FastAPI:
    """``make(is_sample)`` returns fresh per-check parts: source, sanctions, provider, tracer, reviewer.

    Built-in sample addresses always use the synthetic ledger and list; every other address uses real data. A real
    address can therefore never be judged against sample data. ``sample`` means offline: real addresses are refused."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    hosts = [h.strip() for h in os.environ.get("DOOMSDAY_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    token = secrets.token_urlsafe(24)
    runs: OrderedDict[str, dict] = OrderedDict()
    lock = threading.Lock()

    @app.middleware("http")
    async def headers(request: Request, call_next):
        r = await call_next(request)
        if not request.url.path.startswith(INNER):  # the recorded pages carry their own policy
            r.headers["Content-Security-Policy"] = CSP
        r.headers.update({"X-Content-Type-Options": "nosniff",
                          "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
        return r

    def guard(request: Request) -> None:
        if not secrets.compare_digest(request.headers.get("x-doomsday-token", ""), token):
            raise HTTPException(403, "Reload the page and try again.")

    def work(check_id: str, address: str) -> None:
        run = runs[check_id]

        def emit(kind: str, **data) -> None:
            run["events"].append({"n": len(run["events"]), "at": utc_now_iso(), "kind": kind, **data})
        metrics.RUNNING.inc()
        try:
            parts = make(address in SAMPLE_ADDRESSES)
            result = Investigation(address, emit=emit, **parts).run()
            result["events"] = run["events"]  # so an old check can be replayed step by step
            if result["trace_id"]:
                result["trace_sent"] = futureagi.reachable()
            store.save(check_id, result)
            if result.get("trace_sent"):
                parts["tracer"].flush()
            run["state"] = "done"
        except Exception as exc:  # noqa: BLE001 - shown as a failed check, never as a clear result
            metrics.CHECK_ERRORS.inc()
            run.update(state="error", error=f"The check stopped before a result ({type(exc).__name__}). Nothing was cleared.")
        finally:
            metrics.RUNNING.dec()

    def bitcoin():
        return Response((STATIC / "address.html").read_text(encoding="utf-8").replace("__TOKEN__", token),
                        media_type="text/html")

    for path in ("/address", "/address.html") + (() if payments else ("/", "/index.html")):
        app.get(path)(bitcoin)  # the front page is the stolen-payment page whenever that mode is on

    for folder in INNER if LIBRARY.is_dir() else ():  # recorded cases, at the same addresses as on the public site
        app.mount(folder, StaticFiles(directory=LIBRARY / folder.strip("/"), html=True, check_dir=False))

    @app.get("/static/{name}")
    def static(name: str):
        if name not in FILES:
            raise HTTPException(404)
        path = STATIC / name if (STATIC / name).is_file() else LIBRARY / "static" / name
        if not path.is_file():
            raise HTTPException(404)
        return Response(path.read_bytes(), media_type=FILES[name])

    @app.get("/static/brand/{name}")
    def brand(name: str):
        if name != "favicon.svg":
            raise HTTPException(404)
        return static(name)

    @app.get("/api/status")
    def status():
        return {"sample": sample, "planner": planner, "tracing": tracing, "hosted_eval": hosted_eval,
                "samples": SAMPLES, "library": LIBRARY.is_dir(), "recorded": False,
                "reachable": tracing != "configured" or futureagi.reachable(), "recent": store.recent()}

    @app.post("/api/checks")
    def start(body: CheckIn, request: Request):
        guard(request)
        try:
            address = check_address(body.address)
        except ValueError as exc:
            msg = str(exc)
            raise HTTPException(422, msg[0].upper() + msg[1:] + ".") from exc
        if sample and address not in SAMPLE_ADDRESSES:
            raise HTTPException(422, "The app is running offline with sample data, so it cannot check a real address. "
                                     "Restart it without --sample.")
        with lock:
            if sum(r["state"] == "running" for r in runs.values()) >= max_running:
                raise HTTPException(429, "Two checks are already running. Try again when one finishes.")
            check_id = uuid.uuid4().hex[:12]
            runs[check_id] = {"state": "running", "events": [], "error": None}
            while len(runs) > 50:
                runs.popitem(last=False)
        threading.Thread(target=work, args=(check_id, address), daemon=True).start()
        return {"id": check_id}

    @app.get("/api/checks/{check_id}")
    def read(check_id: str, after: int = 0):
        run, saved = runs.get(check_id), store.get(check_id)
        if run is None and saved is None:
            raise HTTPException(404, "Check not found.")
        return {"id": check_id, "state": run["state"] if run else "done", "error": run["error"] if run else None,
                "events": run["events"][max(after, 0):] if run else [], "saved": saved}

    @app.post("/api/checks/{check_id}/decision")
    def decide(check_id: str, body: DecisionIn, request: Request):
        guard(request)
        try:
            c = store.decide(check_id, body.officer, body.decision, body.reason)
        except DecisionError as exc:
            raise HTTPException(422, str(exc)) from exc
        metrics.DECISIONS.labels(body.decision, str(body.decision == c["result"]["advice"]).lower()).inc()
        return c

    @app.get("/metrics")
    def prom():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    if payments:
        from src.payments.web import add_payments

        add_payments(app, guard=guard, token=token, **payments)

    @app.get("/healthz")
    def healthz():
        return JSONResponse({"ok": True})

    return app
