"""Frozen provisional E006 challenge evaluation. Labels are loaded only after predictions are persisted."""
from __future__ import annotations

import argparse
import copy
import json
import os
import time

from experiments.e001_futureagi_reference_eval import network_blocked
from experiments.e005_hallucination_evals import SnapshotClient, claims_text, evidence_prose, system_verdict
from src.agents.evidence import EvidenceStore
from src.agents.verification import ClaimVerifier
from src.connectors.bitcoin import UpstreamError
from src.pipeline import load_sanctions
from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, verify_manifest, write_json
from src.state import StateDB


def run(label):
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    from fi.evals import evaluate
    root = REPO_ROOT / "evals/e006"
    freeze = json.loads((root / "freeze.json").read_text())
    if verify_manifest(freeze):
        raise RuntimeError("Frozen evaluation input changed")
    started, run_id = utc_now_iso(), make_run_id("E006")
    outdir = REPO_ROOT / "results/raw/e006_phase4" / run_id
    snap = json.loads((REPO_ROOT / "evals/e005/evidence_snapshot.json").read_text())
    candidates = [json.loads(x) for x in (root / "candidates.jsonl").read_text().splitlines()]
    sanctions, rows = load_sanctions(), []
    with network_blocked() as attempts:
        for candidate in candidates:
            scenario = copy.deepcopy(snap)
            fault = candidate.get("fault") or {}
            if fault.get("kind") == "conflicting_fee":
                scenario["tx"][fault["txid"]]["fee"] = fault["fresh_fee"]
            client = SnapshotClient(scenario)
            if fault.get("kind") == "api_failure":
                def unavailable(*args, **kwargs):
                    raise UpstreamError("Synthetic upstream outage", status=503)
                client.tx = unavailable
            db = StateDB(":memory:")
            for signal in scenario["signals"]:
                db.save_signal(signal, scenario["retrieved_at_utc"])
            store = EvidenceStore(db, client_factory=lambda: client)
            note = candidate["case_note"]
            t0 = time.perf_counter()
            output = ClaimVerifier(store, db, sanctions).verify_note(note)
            elapsed = (time.perf_counter() - t0) * 1000
            ctx = evidence_prose(note, scenario)
            if candidate["scenario_id"] == "H01":
                ctx = "\n".join(c["text"] for c in note["claims"])  # separately checked against E007 by verifier
            metrics = {}
            for metric in ("faithfulness", "groundedness", "hallucination_score", "claim_support"):
                result = evaluate(metric, engine="local", output=claims_text(note), context=ctx,
                                  input="Check supported factual claims for analyst review.")
                metrics[metric] = {"score": result.score, "status": result.status, "reason": (result.reason or result.error or "")[:300]}
            rows.append({"scenario_id": candidate["scenario_id"], "verdict": system_verdict(output["report"], note),
                         "verifier_ms": elapsed, "evidence_requests": client.requests_made,
                         "verification": output["report"], "futureagi_local": metrics,
                         "scope": "candidate-note verification; H10 live prompt-injection resistance is not measured"})
            db.close()
    # Keep labels out of the prediction loop and out of every investigator prompt.
    predictions = write_json(outdir / "predictions.json", rows)
    expected = {r["scenario_id"]: r for r in (json.loads(x) for x in (root / "expected.jsonl").read_text().splitlines())}
    scored = []
    with network_blocked():
        for row in rows:
            target = expected[row["scenario_id"]]["expected_verdict"]
            result = evaluate("equals", engine="local", output=row["verdict"], expected_output=target,
                              config={"case_sensitive": True})
            scored.append({"scenario_id": row["scenario_id"], "expected": target, "actual": row["verdict"],
                           "correct": row["verdict"] == target, "futureagi_verdict_equals": result.score})
    result = {"run_id": run_id, "label": label, "provisional": True, "independent": False,
              "human_review": "pending; user authorized provisional execution", "scenario_count": len(rows),
              "correct": sum(x["correct"] for x in scored), "outcomes": scored,
              "verifier_ms_total": sum(x["verifier_ms"] for x in rows),
              "evidence_requests_total": sum(x["evidence_requests"] for x in rows),
              "network_connection_attempts": len(attempts), "llm_calls": 0, "personal_cost_usd": 0,
              "hosted_trace_receipt": "not verified", "limitations": [
                  "Future AGI NLI model is unavailable; text metrics use the SDK word-overlap fallback.",
                  "Static candidate-note challenge; not a live investigation-agent evaluation.",
                  "H10 requires a separate tool-injection execution probe; passing this note alone proves nothing about model behavior.",
                  "Future AGI text scores use claims only; narrative failures require deterministic checks.",
                  "AI authored scenarios; human review and an independently authored set remain outstanding."]}
    summary = write_json(outdir / "summary.json", result)
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(
        run_id=run_id, experiment="E006_phase4_provisional", started_at=started,
        config={"label": label, "freeze": file_record(root / "freeze.json").to_dict()}, files=[predictions, summary]))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    run(parser.parse_args().label)
