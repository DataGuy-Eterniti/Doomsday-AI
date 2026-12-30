"""The stolen-payment page. The uploaded file is read in memory and never saved; only results with cut account numbers are."""
from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from src.payments.agents import Case
from src.payments.ledger import LedgerError, read_csv
from src.payments.messages import drafts
from src.payments.samples import samples
from src.provenance import utc_now_iso
from src.withdrawal import futureagi
from src.withdrawal.store import CheckStore, DecisionError

STATIC = Path(__file__).parents[1] / "withdrawal/static"
MAX_CHARS = 6_000_000


class CaseIn(BaseModel):
    csv: str = Field(default="", max_length=MAX_CHARS)
    sample: str = Field(default="", max_length=20)
    account: str = Field(default="", max_length=40)
    message: str = Field(default="", max_length=1000)
    stolen: list[str] = Field(default_factory=list, max_length=20)


class DecisionIn(BaseModel):
    officer: str = Field(max_length=80)
    decision: str = Field(max_length=20)
    reason: str = Field(max_length=500)


def add_payments(app: FastAPI, *, guard: Callable[[Request], None], token: str, make: Callable[[], dict], store: CheckStore) -> None:
    runs: OrderedDict[str, dict] = OrderedDict()
    lock, made_up = threading.Lock(), {s["key"]: s for s in samples()}

    def work(cid: str, ledger, account: str, message: str, stolen: list[str]) -> None:
        run = runs[cid]

        def emit(who: str, text: str, **data) -> None:
            run["events"].append({"n": len(run["events"]), "at": utc_now_iso(), "who": who, "text": text, **data})
        try:
            parts = make()
            case = Case(ledger, account, message, stolen, emit=emit, **parts)
            result = case.run()
            if result["trace_id"]:
                result["trace_sent"] = futureagi.reachable()
            if result["status"] == "done":
                result.update(made_up=run["made_up"], events=[e for e in run["events"]])
                store.save(cid, result)
                run["drafts"] = drafts(case.trail, result["actions"])
            else:
                run["choose"] = result
            if result.get("trace_sent"):
                parts["tracer"].flush()
            run["state"] = result["status"]
        except LedgerError as exc:
            run.update(state="error", error=str(exc))
        except Exception as exc:  # noqa: BLE001 - shown as a failed case, never as a result
            run.update(state="error", error=f"The case stopped before a result ({type(exc).__name__}). Nothing was decided.")

    @app.get("/")
    @app.get("/index.html")  # the inner pages link back to the front page by file name
    @app.get("/payment")
    @app.get("/payment.html")
    def page():
        return Response((STATIC / "payment.html").read_text(encoding="utf-8").replace("__TOKEN__", token), media_type="text/html")

    @app.get("/api/payments/samples")
    def sample_list():
        return [{k: s[k] for k in ("key", "title", "account", "message")} for s in made_up.values()]

    @app.get("/api/payments/samples/{key}.csv")
    def sample_file(key: str):
        if key not in made_up:
            raise HTTPException(404)
        return Response(made_up[key]["csv"], media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="made-up-{key}.csv"'})

    @app.post("/api/payments")
    def start(body: CaseIn, request: Request):
        guard(request)
        s = made_up.get(body.sample)
        text, account, message = (s["csv"], s["account"], body.message or s["message"]) if s else (body.csv, body.account, body.message)
        if not text.strip():
            raise HTTPException(422, "Add your transaction export (CSV) first.")
        if not account.strip():
            raise HTTPException(422, "Enter the customer's account number.")
        try:
            ledger = read_csv(text)
        except LedgerError as exc:
            raise HTTPException(422, str(exc)) from exc
        with lock:
            if sum(r["state"] == "running" for r in runs.values()) >= 2:
                raise HTTPException(429, "Two cases are already running. Try again when one finishes.")
            cid = uuid.uuid4().hex[:12]
            runs[cid] = {"state": "running", "events": [], "error": None, "choose": None, "drafts": None, "made_up": bool(s)}
            while len(runs) > 20:
                runs.popitem(last=False)
        threading.Thread(target=work, args=(cid, ledger, account, message, body.stolen), daemon=True).start()
        return {"id": cid}

    @app.get("/api/payments/recent")
    def recent():
        return store.recent()

    @app.get("/api/payments/{cid}")
    def read(cid: str, after: int = 0):
        run, saved = runs.get(cid), store.get(cid)
        if run is None and saved is None:
            raise HTTPException(404, "Case not found.")
        return {"id": cid, "state": run["state"] if run else "done", "error": run["error"] if run else None,
                "events": run["events"][max(after, 0):] if run else [], "choose": run["choose"] if run else None, "saved": saved}

    @app.post("/api/payments/{cid}/drafts")
    def get_drafts(cid: str, request: Request):  # full account numbers: only while the app is running, only with the page's token
        guard(request)
        run = runs.get(cid)
        if not run or not run["drafts"]:
            raise HTTPException(404, "The drafts were not kept, because they hold full account numbers. Run the case again to make them.")
        return run["drafts"]

    @app.post("/api/payments/{cid}/decision")
    def decide(cid: str, body: DecisionIn, request: Request):
        guard(request)
        try:
            return store.decide(cid, body.officer, body.decision, body.reason)
        except DecisionError as exc:
            raise HTTPException(422, str(exc)) from exc
