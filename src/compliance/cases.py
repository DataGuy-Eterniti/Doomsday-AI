"""Case workflow with mandatory human approval and an append-only audit log.

Statuses: ``pending`` -> ``approved`` (escalate to the compliance team) or ``dismissed``.
Only a named human analyst, giving a reason, can move a case out of ``pending``. Decisions are
final. "approved" means approved for *internal escalation*: the system never blocks, freezes,
accuses or files anything with regulators.
"""

from __future__ import annotations

import json

from src.provenance import sha256_bytes, utc_now_iso
from src.state import StateDB

PENDING, APPROVED, DISMISSED = "pending", "approved", "dismissed"
TRANSITIONS = {PENDING: {APPROVED, DISMISSED}, APPROVED: set(), DISMISSED: set()}
SYSTEM_ACTOR = "system:doomsdayai-agent"


class CaseError(RuntimeError):
    pass


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, default=str)


class CaseStore:
    def __init__(self, db: StateDB):
        self.db = db

    def _audit(self, case_id: str, actor: str, action: str, frm: str | None, to: str | None,
               reason: str | None, payload) -> None:
        self.db.execute(
            "INSERT INTO audit_log (ts, case_id, actor, action, from_status, to_status, reason, payload_sha256) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (utc_now_iso(), case_id, actor, action, frm, to, reason,
             sha256_bytes(_canon(payload).encode()) if payload is not None else None))

    def create(self, case_id: str, signal_id: str, block_hash: str, note: dict, verification: dict,
               memory: dict, planner: str) -> dict:
        if self.get(case_id):
            raise CaseError(f"case {case_id} already exists")
        now = utc_now_iso()
        self.db.execute("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (case_id, now, now, PENDING, signal_id, block_hash, _canon(note),
                         _canon(verification), _canon(memory), planner))
        self._audit(case_id, SYSTEM_ACTOR, "case_opened", None, PENDING,
                    f"verification passed={verification.get('passed')}; "
                    f"{verification.get('claims_verified')}/{verification.get('claims_total')} claims verified",
                    note)
        self.db.commit()
        return self.get(case_id)

    def get(self, case_id: str) -> dict | None:
        r = self.db.one("SELECT * FROM cases WHERE case_id = ?", (case_id,))
        if r:
            for k in ("note", "verification", "memory"):
                r[k] = json.loads(r[k])
        return r

    def list(self, status: str | None = None) -> list[dict]:
        sql = "SELECT case_id, created_at, updated_at, status, signal_id, planner FROM cases"
        return self.db.query(sql + (" WHERE status = ?" if status else "") + " ORDER BY created_at",
                             (status,) if status else ())

    def decide(self, case_id: str, decision: str, analyst: str, reason: str) -> dict:
        case = self.get(case_id)
        if case is None:
            raise CaseError(f"case {case_id} not found")
        if not analyst or not analyst.strip() or analyst.strip().startswith("system:") or len(analyst) > 80:
            raise CaseError("a named human analyst is required")
        if not reason or not 5 <= len(reason.strip()) <= 500:
            raise CaseError("a reason (5 to 500 characters) is required")
        if decision not in TRANSITIONS[case["status"]]:
            raise CaseError(f"cannot move case from {case['status']!r} to {decision!r}")
        now = utc_now_iso()
        changed = self.db.execute("UPDATE cases SET status = ?, updated_at = ? WHERE case_id = ? AND status = ?",
                                  (decision, now, case_id, case["status"]))
        if changed.rowcount != 1:
            self.db.conn.rollback()
            raise CaseError("case changed concurrently; refresh before deciding")
        self._audit(case_id, analyst.strip(), f"case_{decision}", case["status"], decision, reason.strip(),
                    case["note"])
        self.db.commit()
        return self.get(case_id)

    def audit(self, case_id: str | None = None) -> list[dict]:
        if case_id:
            return self.db.query("SELECT * FROM audit_log WHERE case_id = ? ORDER BY id", (case_id,))
        return self.db.query("SELECT * FROM audit_log ORDER BY id")
