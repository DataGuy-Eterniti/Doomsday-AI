"""Bounded, offline investigation of existing recorded alerts on a separate SQLite copy."""
from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from src.agents.investigator import Investigator
from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.detection.screening import list_version
from src.observability.tracing import Tracer
from src.pipeline import load_sanctions
from src.state import StateDB

# A screening hit is a priority for review, not proof of wrongdoing.
_QUERY = """
SELECT s.signal_id FROM signals s
JOIN blocks b ON b.hash=s.block_hash AND b.height=s.height AND b.verified=1
WHERE s.status IN ('SCREENING_HIT', 'ALERT')
AND NOT EXISTS (SELECT 1 FROM cases c WHERE c.signal_id=s.signal_id)
ORDER BY CASE s.status WHEN 'SCREENING_HIT' THEN 0 ELSE 1 END,
         s.height DESC, s.signal_id
LIMIT ?
"""


def triage(db: StateDB, max_cases: int, sanctions=None) -> dict:
    if not 1 <= max_cases <= 10:
        raise ValueError("max_cases must be 1..10")
    targets = db.query(_QUERY, (max_cases,))
    rows = []
    for target in targets:
        signal = db.signal(target["signal_id"])
        if signal is None or signal["status"] not in ("ALERT", "SCREENING_HIT"):
            raise ValueError("stored signal status mismatch")
        applicable_list = sanctions
        if signal["status"] == "SCREENING_HIT":
            recorded_version = signal.get("evidence", {}).get("list_version")
            if sanctions is None or recorded_version != list_version(sanctions):
                applicable_list = None  # a different list version cannot corroborate a historical hit
        client = RecordedClient(db)
        store = RecordedEvidenceStore(db, client_factory=lambda: client)
        tracer = Tracer()
        inv = Investigator(lambda mem, tr: ToolRegistry(db, store, mem, tr, sanctions=applicable_list),
                           provider=None)
        result = inv.investigate(signal, tracer)
        note = dict(result.final_note)
        note["data_mode"] = "historical_replay"
        note["demonstration"] = "Batch triage of recorded evidence; no live refresh or LLM execution."
        case = CaseStore(db).create(result.case_id, signal["signal_id"], signal["block_hash"],
                                    note, result.verification, result.memory, result.planner)
        rows.append({"case_id": case["case_id"], "signal_id": signal["signal_id"],
                     "status": case["status"], "signal_status": signal["status"],
                     "claims_verified": result.verification["claims_verified"],
                     "claims_total": result.verification["claims_total"],
                     "verification_passed": result.verification["passed"],
                     "evaluations": result.evaluations, "trace": result.trace})
    return {"mode": "historical_replay", "max_cases": max_cases, "cases_opened": len(rows),
            "cases": rows, "hosted_inference_calls": 0, "live_evidence_requests": 0,
            "hosted_tracing": False}


def replay(source: Path, output: Path, max_cases: int) -> dict:
    if not 1 <= max_cases <= 10:
        raise ValueError("max_cases must be 1..10")
    source, output = source.resolve(), output.resolve()
    if not source.is_file():
        raise FileNotFoundError("source database not found")
    if source == output or output.exists():
        raise FileExistsError("choose a new output database; historical sources are not overwritten")
    output.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        # Exclusive creation prevents accidental overwrite.
        with output.open("xb"):
            pass
        with closing(sqlite3.connect(output)) as dst:
            src.backup(dst)
    with closing(StateDB(output)) as db:
        report = triage(db, max_cases, sanctions=load_sanctions())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-cases", type=int, default=3)
    args = parser.parse_args()
    report = replay(args.source, args.output, args.max_cases)
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
