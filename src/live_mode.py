"""Bounded live investigation mode: a real LLM investigation of a curated case, under hard limits.

Off by default. When enabled, a visitor may only ask for one of the curated targets below; they never supply a
prompt, a block, an address or a provider. Each run:

* uses server-side credentials (``.env`` / host secrets); keys never reach the browser;
* spends from an append-only ``BudgetLedger`` authorization made by a named person. Every LLM HTTP attempt is
  logged as intent before it is sent (``LedgerSession``), so the global budget cannot be exceeded by restarts;
* is limited per client (hashed address, daily cap, minimum interval) and globally (one run at a time);
* replays recorded, hash-verified blockchain evidence from a temporary copy of the curated database: no
  blockchain requests, no writes to the source database, no access to any other database;
* runs the evidence-bound narrative gate and the local injection guard; hosted checks are off unless budgeted;
* opens nothing for decision: the result is a read-only, in-memory case. Approve or dismiss does not exist here.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.provenance import REPO_ROOT

STATE = REPO_ROOT / "data/state"
NV = "nvidia_http_attempts"

# Curated targets: recorded evidence only. Keys are the only thing a visitor can choose. A target is listed only if
# every item its claims reference is in the recorded cache: the E010 sanctions case is not (3 of the screened
# transactions were cached), so running it would need live blockchain requests, which this mode never makes.
LIVE_TARGETS: dict[str, dict[str, str]] = {
    "repeated-amounts-980780": {
        "title": "Repeated payment amounts, block 980,780",
        "db": "E024-20261224T203309Z-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite",
        "signal_id": "0000000000000000000162ae389328adf70bd3856cd1aff101209465ea1725de:repeated_amounts",
        "about": "The same signal as E024: a statistical alert where the earlier narrative failed verification.",
    },
}


@dataclass(frozen=True)
class LiveLimits:
    per_client_per_day: int = 2
    min_interval_s: int = 60  # between any two runs, globally
    llm_calls_per_run: int = 12  # planner max 8 steps + 4 bounded extra calls
    max_steps: int = 8
    kept_results: int = 20

    @classmethod
    def from_env(cls, env: dict | None = None) -> "LiveLimits":
        e = os.environ if env is None else env

        def num(k, d, lo, hi):
            try:
                v = int(e.get(k, d))
            except (TypeError, ValueError):
                v = d
            return max(lo, min(hi, v))
        return cls(per_client_per_day=num("LIVE_PER_CLIENT_PER_DAY", 2, 1, 5),
                   min_interval_s=num("LIVE_MIN_INTERVAL_S", 60, 10, 3600),
                   llm_calls_per_run=num("LIVE_LLM_CALLS_PER_RUN", 12, 1, 12))


class LiveRefused(RuntimeError):
    """A run was refused before any request was sent. The message is safe to show to a visitor."""


@dataclass
class LiveService:
    ledger: Any  # BudgetLedger
    limits: LiveLimits = field(default_factory=LiveLimits)
    provider_factory: Callable[[Any], Any] | None = None  # session -> provider; default: free-tier settings
    state_dir: Path = STATE
    clock: Callable[[], float] = time.time
    salt: bytes = field(default_factory=lambda: secrets.token_bytes(16))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _usage: dict = field(default_factory=dict)  # (day, client_hash) -> runs
    _last_run: float = 0.0
    results: dict = field(default_factory=dict)  # token -> result (in memory only, newest kept)

    def client_key(self, peer: str) -> str:
        return hashlib.sha256(self.salt + peer.encode()).hexdigest()[:16]  # raw addresses are never stored

    def _day(self) -> str:
        return datetime.fromtimestamp(self.clock(), timezone.utc).strftime("%Y-%m-%d")

    def status(self, peer: str | None = None) -> dict:
        auth = self.ledger.current()
        remaining = self.ledger.remaining(auth["auth_id"]).get(NV, 0) if auth else 0
        used = self._usage.get((self._day(), self.client_key(peer)), 0) if peer else 0
        return {"authorized": bool(auth), "authorized_by": (auth or {}).get("by"),
                "llm_attempts_remaining": remaining, "runs_left_today": max(0, self.limits.per_client_per_day - used),
                "busy": self._lock.locked(), "limits": self.limits.__dict__}

    def _check(self, target: str, peer: str) -> dict:
        if target not in LIVE_TARGETS:
            raise LiveRefused("Unknown case. Only the listed cases can be investigated live.")
        auth = self.ledger.current()
        if not auth:
            raise LiveRefused("Live mode has no budget authorization. Use the recorded replays instead.")
        if self.ledger.remaining(auth["auth_id"]).get(NV, 0) < self.limits.llm_calls_per_run:
            raise LiveRefused("The approved live budget is used up. Recorded replays remain available.")
        if self._usage.get((self._day(), self.client_key(peer)), 0) >= self.limits.per_client_per_day:
            raise LiveRefused("Daily live-run limit reached for this visitor. Recorded replays remain available.")
        wait = self.limits.min_interval_s - (self.clock() - self._last_run)
        if wait > 0:
            raise LiveRefused(f"Another live run finished recently. Try again in {int(wait) + 1} s.")
        return auth

    def _provider(self, session):
        if self.provider_factory is not None:
            return self.provider_factory(session)
        from src.llm import get_provider, load_settings
        s = load_settings()
        if s.allow_paid_inference or s.resolved_provider() not in ("nvidia", "groq", "gemini"):
            raise LiveRefused("Live mode needs a configured free-tier provider; it is not available here.")
        p = get_provider(s, session=session)
        if p is None:
            raise LiveRefused("Live mode needs a configured free-tier provider; it is not available here.")
        return p

    def run(self, target: str, peer: str) -> str:
        """Run one bounded investigation; returns a result token. Raises LiveRefused without spending."""
        if not self._lock.acquire(blocking=False):
            raise LiveRefused("A live investigation is already running. Please wait for it to finish.")
        try:
            auth = self._check(target, peer)
            key = (self._day(), self.client_key(peer))
            self._usage[key] = self._usage.get(key, 0) + 1  # counted before sending, even if the run fails
            try:
                return self._run(target, auth)
            finally:
                self._last_run = self.clock()  # only attempted runs start the interval; refusals do not
        finally:
            self._lock.release()

    def _run(self, target: str, auth: dict) -> str:
        from src.agents.injection_guard import InjectionGuard
        from src.agents.investigator import Investigator
        from src.agents.recorded import RecordedClient, RecordedEvidenceStore
        from src.agents.tools import ToolRegistry
        from src.budget_ledger import LedgerSession
        from src.observability.tracing import Tracer
        from src.pipeline import load_sanctions
        from src.state import StateDB

        t = LIVE_TARGETS[target]
        run_id = "LIVE-" + datetime.fromtimestamp(self.clock(), timezone.utc).strftime("%Y%m%dT%H%M%SZ") + \
            "-" + secrets.token_hex(3)
        session = LedgerSession(self.ledger, auth["auth_id"], run_id, NV)
        provider = self._provider(session)
        provider.max_calls = min(self.limits.llm_calls_per_run, self.ledger.remaining(auth["auth_id"]).get(NV, 0))
        tmp = Path(tempfile.mkdtemp(prefix="doomsday-live-"))
        started = time.monotonic()
        try:
            db_path = tmp / "case.sqlite"
            with sqlite3.connect(f"file:{self.state_dir / t['db']}?mode=ro", uri=True) as src, \
                    sqlite3.connect(db_path) as dst:
                src.backup(dst)
            db = StateDB(db_path)
            client = RecordedClient(db)
            store = RecordedEvidenceStore(db, client_factory=lambda: client)
            sanctions = load_sanctions()
            inv = Investigator(lambda m, tr: ToolRegistry(db, store, m, tr, sanctions=sanctions),
                               provider=provider, compile_claims=True, max_steps=self.limits.max_steps,
                               evidence_bound=True, injection_guard=InjectionGuard())
            signal = db.signal(t["signal_id"])
            res = inv.investigate(signal, Tracer())
            db.close()
            # Not written to any case table: a live result is read-only and cannot be approved or dismissed.
            case = {"case_id": res.case_id, "status": "live result (read-only, not a case)",
                    "created_at": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
                    "signal_id": signal["signal_id"], "block_hash": signal["block_hash"], "note": res.final_note,
                    "verification": res.verification, "memory": res.memory, "planner": res.planner}
        except Exception as exc:  # noqa: BLE001 - the visitor sees a class name, never a key or a path
            result = {"ok": False, "target": target, "run_id": run_id, "error": type(exc).__name__,
                      "llm_attempts": getattr(provider, "calls_made", None)}
        else:
            result = {"ok": True, "target": target, "run_id": run_id, "case": case, "signal": signal,
                      "llm_attempts": getattr(provider, "calls_made", None)}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        result |= {"seconds": round(time.monotonic() - started, 1), "authorized_by": auth.get("by"),
                   "mode": "live LLM on recorded, hash-verified evidence"}
        self._log(result)
        token = secrets.token_urlsafe(12)
        self.results[token] = result
        while len(self.results) > self.limits.kept_results:
            self.results.pop(next(iter(self.results)))
        return token

    def _log(self, result: dict) -> None:
        live_dir = self.state_dir / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        row = {k: result.get(k) for k in ("run_id", "target", "ok", "error", "llm_attempts", "seconds")}
        if result.get("ok"):
            v = result["case"].get("verification") or {}
            row |= {"case_id": result["case"]["case_id"], "planner": result["case"].get("planner"),
                    "verification_passed": v.get("passed")}
        with (live_dir / "runs.jsonl").open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row) + "\n")
