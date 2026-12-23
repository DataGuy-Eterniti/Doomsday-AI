"""Replay the recorded real screening case with local evaluation; preserve source cases and their decisions."""
import json
import sqlite3
import time

from experiments.e001_futureagi_reference_eval import network_blocked
from src.agents.investigator import Investigator
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.observability.tracing import Tracer
from src.pipeline import load_sanctions
from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, verify_manifest, write_json
from src.state import StateDB
from src.ui.dashboard import RecordedClient, RecordedEvidenceStore


def run():
    started, run_id = utc_now_iso(), make_run_id("E012")
    source_path = REPO_ROOT / "data/state/E008-20261219T144218Z.sqlite"
    original_record = file_record(source_path).to_dict()
    mp = REPO_ROOT / "data/manifests/E008-20261219T144218Z.json"
    if verify_manifest(json.loads(mp.read_text())):
        raise RuntimeError("E008 manifest failed")
    db = StateDB(":memory:")
    source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    source.backup(db.conn)
    source.close()
    signal = json.loads(db.one("SELECT payload FROM signals WHERE status='SCREENING_HIT' LIMIT 1")["payload"])
    client = RecordedClient(db)
    store = RecordedEvidenceStore(db, client_factory=lambda: client)
    sanctions = load_sanctions()
    inv = Investigator(lambda memory, tracer: ToolRegistry(db, store, memory, tracer, sanctions=sanctions))
    tracer = Tracer()
    start = time.perf_counter()
    with network_blocked() as attempts:
        result = inv.investigate(signal, tracer)
        result.final_note["data_mode"] = "historical_replay"
        result.final_note["demonstration"] = "Offline historical replay of recorded E008 evidence, no live source refresh."
        case = CaseStore(db).create(result.case_id, signal["signal_id"], signal["block_hash"], result.final_note,
                                    result.verification, result.memory, result.planner)
    elapsed = time.perf_counter() - start
    if file_record(source_path).to_dict() != original_record:
        raise RuntimeError("Source database changed")
    summary = {"run_id": run_id, "case_id": case["case_id"], "case_status": case["status"],
               "mode": "historical_replay", "planner": result.planner, "llm_calls": result.llm_calls,
               "claims_total": result.verification["claims_total"], "claims_verified": result.verification["claims_verified"],
               "verification_passed": result.verification["passed"], "futureagi_local_status": result.evaluations["status"],
               "numerical_checks": len(result.evaluations.get("numerical_value_checks", [])),
               "reference_checks": len(result.evaluations.get("reference_value_checks", [])),
               "local_spans": len(result.trace), "hosted_trace_receipt": False,
               "execution_seconds": elapsed, "network_connection_attempts": len(attempts), "personal_cost_usd": 0,
               "source_database_unchanged": True, "human_decisions_made": 0,
               "limitation": "Deterministic historical replay, not the required genuine live LLM execution."}
    out = REPO_ROOT / "results/raw/e012_offline_workflow" / run_id
    files = [write_json(out / "investigation.json", result.to_dict()), write_json(out / "summary.json", summary)]
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(run_id=run_id,
        experiment="E012_offline_workflow", started_at=started, config={"source_database": original_record}, files=files,
        extra={"inputs": [file_record(mp).to_dict()]}))
    db.close()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
