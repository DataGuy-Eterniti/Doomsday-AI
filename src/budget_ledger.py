"""Append-only, fsync'd budget ledger for authorized external calls (NVIDIA free tier, Future AGI).

Why: the first E024 attempt was interrupted after it started, and nothing on disk said how many calls it had made.
Every external call is now written to the ledger *before* it is sent ("intent") and again when it returns
("result"). An intent without a result is counted as spent: its outcome is unknown, and it is never resent silently.

Records (one JSON object per line):
  authorization  {auth_id, by, budget: {kind: n}, note}
  intent         {auth_id, run_id, kind, key}
  result         {auth_id, run_id, kind, key, ok, ...}
  unreconciled   {auth_id, run_id, upper_bound: {kind: n}, note}  - spend that cannot be known; counted at the bound
  reconciled     {auth_id, run_id, observed: {kind: n}, by, source} - replaces that run's upper bound
"""
from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import requests

from src.provenance import utc_now_iso


class BudgetExceeded(RuntimeError):
    pass


class UnknownOutcome(RuntimeError):
    """A previous request with the same key was sent, but its result was never recorded."""


class BudgetLedger:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    # -- storage ------------------------------------------------------------------------------------------------
    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def _append(self, event: str, **data: Any) -> dict:
        rec = {"at": utc_now_iso(), "event": event, **data}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return rec

    # -- authorizations -----------------------------------------------------------------------------------------
    def authorize(self, by: str, budget: dict[str, int], note: str = "") -> dict:
        if not by.strip():
            raise ValueError("an authorization needs a named person")
        n = 1 + max((r["auth_id"] for r in self.records() if r["event"] == "authorization"), default=0)
        return self._append("authorization", auth_id=n, by=by, budget=dict(budget), note=note)

    def current(self) -> dict | None:
        auths = [r for r in self.records() if r["event"] == "authorization"]
        return auths[-1] if auths else None

    def unreconciled(self, auth_id: int, run_id: str, upper_bound: dict[str, int], note: str) -> dict:
        return self._append("unreconciled", auth_id=auth_id, run_id=run_id, upper_bound=dict(upper_bound), note=note)

    def reconcile(self, run_id: str, observed: dict[str, int], by: str, source: str) -> dict:
        rec = next((r for r in self.records() if r["event"] == "unreconciled" and r["run_id"] == run_id), None)
        if rec is None:
            raise ValueError(f"no unreconciled record for {run_id}")
        return self._append("reconciled", auth_id=rec["auth_id"], run_id=run_id, observed=dict(observed), by=by,
                            source=source)

    # -- accounting ---------------------------------------------------------------------------------------------
    def spent(self, auth_id: int) -> Counter:
        recs = [r for r in self.records() if r.get("auth_id") == auth_id]
        out: Counter = Counter()
        for r in recs:
            if r["event"] == "intent":
                out[r["kind"]] += 1
        reconciled = {r["run_id"]: r for r in recs if r["event"] == "reconciled"}
        for r in recs:
            if r["event"] == "unreconciled":
                out.update(reconciled[r["run_id"]]["observed"] if r["run_id"] in reconciled else r["upper_bound"])
        return out

    def remaining(self, auth_id: int) -> dict[str, int]:
        auth = next(r for r in self.records() if r["event"] == "authorization" and r["auth_id"] == auth_id)
        spent = self.spent(auth_id)
        return {k: max(0, v - spent.get(k, 0)) for k, v in auth["budget"].items()}

    def result_for(self, kind: str, key: str) -> dict | None:
        return next((r for r in reversed(self.records())
                     if r["event"] == "result" and r["kind"] == kind and r["key"] == key), None)

    def pending(self, kind: str, key: str) -> bool:
        recs = self.records()
        intents = sum(1 for r in recs if r["event"] == "intent" and r["kind"] == kind and r["key"] == key)
        results = sum(1 for r in recs if r["event"] == "result" and r["kind"] == kind and r["key"] == key)
        return intents > results

    # -- calls --------------------------------------------------------------------------------------------------
    def intent(self, auth_id: int, run_id: str, kind: str, key: str, allow_unknown: bool = False) -> dict:
        """Record a call before it is made. Refuses past the budget and refuses to resend an unknown outcome."""
        if self.pending(kind, key) and not allow_unknown:
            raise UnknownOutcome(f"{kind} {key} was sent before and its outcome is unknown; not resent")
        if self.remaining(auth_id).get(kind, 0) < 1:
            raise BudgetExceeded(f"no authorized {kind} left under authorization {auth_id}")
        return self._append("intent", auth_id=auth_id, run_id=run_id, kind=kind, key=key)

    def result(self, auth_id: int, run_id: str, kind: str, key: str, **data: Any) -> dict:
        return self._append("result", auth_id=auth_id, run_id=run_id, kind=kind, key=key, **data)


class LedgerSession(requests.Session):
    """requests.Session that writes every HTTP attempt to the ledger before sending it (retries included)."""

    def __init__(self, ledger: BudgetLedger, auth_id: int, run_id: str, kind: str):
        super().__init__()
        self.ledger, self.auth_id, self.run_id, self.kind = ledger, auth_id, run_id, kind
        self.n = 0

    def send(self, request, **kwargs):  # type: ignore[override]
        self.n += 1
        key = f"{self.run_id}:{self.kind}:{self.n}"
        self.ledger.intent(self.auth_id, self.run_id, self.kind, key)
        try:
            resp = super().send(request, **kwargs)
        except Exception as exc:
            self.ledger.result(self.auth_id, self.run_id, self.kind, key, ok=False, error=type(exc).__name__)
            raise
        self.ledger.result(self.auth_id, self.run_id, self.kind, key, ok=resp.status_code == 200,
                           status=resp.status_code)
        return resp
