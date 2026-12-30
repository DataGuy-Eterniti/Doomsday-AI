"""Finished checks and the officer's decisions. Both tables are append-only; a check can be decided once."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from src.provenance import sha256_bytes, utc_now_iso

DECISIONS = {"release": "Released", "hold": "Held", "escalate": "Escalated"}


class DecisionError(ValueError):
    pass


class CheckStore:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock, self.path = threading.Lock(), path
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS checks (id TEXT PRIMARY KEY, at TEXT NOT NULL, result TEXT NOT NULL,
                                               sha256 TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS decisions (check_id TEXT PRIMARY KEY REFERENCES checks(id), at TEXT NOT NULL,
                officer TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL, result_sha256 TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS checks_no_update BEFORE UPDATE ON checks
                BEGIN SELECT RAISE(ABORT, 'append-only'); END;
            CREATE TRIGGER IF NOT EXISTS checks_no_delete BEFORE DELETE ON checks
                BEGIN SELECT RAISE(ABORT, 'append-only'); END;
            CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
                BEGIN SELECT RAISE(ABORT, 'append-only'); END;
            CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
                BEGIN SELECT RAISE(ABORT, 'append-only'); END;""")

    def save(self, check_id: str, result: dict) -> None:
        text = json.dumps(result, sort_keys=True)
        with self.lock, self.db:
            self.db.execute("INSERT INTO checks VALUES (?,?,?,?)",
                            (check_id, utc_now_iso(), text, sha256_bytes(text.encode())))

    def get(self, check_id: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM checks WHERE id=?", (check_id,)).fetchone()
            d = self.db.execute("SELECT * FROM decisions WHERE check_id=?", (check_id,)).fetchone()
        return None if r is None else {"id": r["id"], "at": r["at"], "sha256": r["sha256"],
                                       "result": json.loads(r["result"]), "decision": dict(d) if d else None}

    def recent(self, limit: int = 12) -> list[dict]:
        with self.lock:
            ids = [r["id"] for r in self.db.execute("SELECT id FROM checks ORDER BY at DESC LIMIT ?", (limit,))]
        rows = [self.get(i) for i in ids]
        return [{"id": r["id"], "at": r["at"], "address": r["result"]["address"], "advice": r["result"]["advice"],
                 "source": r["result"]["source"], "decision": (r["decision"] or {}).get("decision"),
                 "officer": (r["decision"] or {}).get("officer")} for r in rows]

    def decide(self, check_id: str, officer: str, decision: str, reason: str) -> dict:
        officer, reason = (officer or "").strip(), (reason or "").strip()
        if decision not in DECISIONS:
            raise DecisionError("Choose release, hold or escalate.")
        if not 2 <= len(officer) <= 80 or officer.lower().startswith("system"):
            raise DecisionError("Enter your name.")
        if not 5 <= len(reason) <= 500:
            raise DecisionError("Give a reason of 5 to 500 characters.")
        c = self.get(check_id)
        if c is None:
            raise DecisionError("This check no longer exists.")
        try:
            with self.lock, self.db:
                self.db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?)",
                                (check_id, utc_now_iso(), officer, decision, reason, c["sha256"]))
        except sqlite3.IntegrityError as exc:
            raise DecisionError("This check already has a decision.") from exc
        return self.get(check_id)
