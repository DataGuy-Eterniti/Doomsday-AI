"""E025: evidence-bound narratives, offline regression before any live run.

  analyse    offline: no network, no inference. Writes one manifest.
             (1) E024 diagnosis: the recorded final note and both revisions of E024-20261224T203309Z through the
                 new binding check, and the evidence-bound fallback note built from its verified claims and re-run
                 through the unchanged deterministic verifier;
             (2) every stored final case note in the local databases through the binding check (how many recorded
                 notes carry uncited or background statements);
             (3) deterministic regression on the frozen E019 targets (9 regression, 4 held-out controls) with
                 recorded evidence: the gate off, then on. The verifier and its thresholds are unchanged.
  protocol   write evals/e025/protocol.json for the bounded live run proposed for approval (never re-frozen).

The live run itself is not implemented as a free-standing command here: it reuses the interruption-safe E024
runner design and needs the owner's approval first (see evals/e025/protocol.json).

  .venv\\Scripts\\python.exe -m experiments.e025_evidence_bound analyse|protocol
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

from src.agents.evidence_binding import check_binding, compose_bound_note
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json

STATE = REPO_ROOT / "data" / "state"
OUT_ROOT = REPO_ROOT / "results" / "e025_evidence_bound"
MANIFESTS = REPO_ROOT / "data" / "manifests"
E024_RUN = "E024-20261224T203309Z"
E024_DIR = REPO_ROOT / "results/raw/e024_fresh_traced_investigation" / E024_RUN
E024_DB = f"{E024_RUN}-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite"
E019_PROTOCOL = REPO_ROOT / "evals/e019/protocol.json"
DET_DBS = {"E008-20261219T144218Z.sqlite": "E018-20261224T005043Z-deterministic-E008-20261219T144218Z.sqlite",
           "E009-20261219T144510Z.sqlite": "E018-20261224T005043Z-deterministic-E009-20261219T144510Z.sqlite"}
PROTOCOL = REPO_ROOT / "evals/e025/protocol.json"


def _signal_for(db, signal_id):
    return db.signal(signal_id) or {}


def e024_diagnosis() -> dict:
    from src.agents.recorded import RecordedClient, RecordedEvidenceStore
    from src.agents.verification import ClaimVerifier
    from src.state import StateDB
    inv = json.loads((E024_DIR / "investigation.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="e025-"))
    try:
        shutil.copy(STATE / E024_DB, tmp / "e024.sqlite")
        db = StateDB(tmp / "e024.sqlite")
        signal = db.signal(inv["final_note"]["signal_id"])
        report = inv["verification"]
        final_flags = check_binding(inv["final_note"], report, signal)
        revs = []
        for r in inv.get("revisions") or []:
            note = r.get("revised_note") or {}
            after = r.get("after") or {}
            revs.append({"request": r.get("request"), "deterministic_flags": [f["issue"] for f in after.get("narrative_flags") or []],
                         "binding_flags": [f["issue"] for f in check_binding(note, after or report, signal)],
                         "uncertainty_empty": not str(note.get("uncertainty", "")).strip()})
        composed = compose_bound_note(inv["final_note"], report, signal)
        client = RecordedClient(db)
        from src.pipeline import load_sanctions
        verifier = ClaimVerifier(RecordedEvidenceStore(db, client_factory=lambda: client), db,
                                 sanctions=load_sanctions())
        out = verifier.verify_note(composed, narrative_numbers=True)
        bound = check_binding(out["note"], out["report"], signal)
        db.close()
        return {
            "run": E024_RUN,
            "final_note_binding_flags": [{"issue": f["issue"], "text": f["text"]} for f in final_flags],
            "revisions": revs,
            "fallback_note": {"assessment": composed["assessment"], "uncertainty": composed["uncertainty"]},
            "fallback_deterministic": {k: out["report"][k] for k in ("passed", "claims_verified", "claims_total")}
            | {"narrative_flags": [f["issue"] for f in out["report"]["narrative_flags"]]},
            "fallback_binding_flags": [f["issue"] for f in bound],
            "note": "The hosted evaluator has not seen the fallback note; that needs an approved hosted call.",
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def stored_notes() -> dict:
    from src.compliance.cases import CaseStore
    from src.state import StateDB
    seen, rows = set(), []
    for path in sorted(STATE.glob("*.sqlite")):
        db = StateDB(path)
        try:
            st = CaseStore(db)
            for r in st.list():
                c = st.get(r["case_id"])
                if c["case_id"] in seen:
                    continue
                seen.add(c["case_id"])
                flags = check_binding(c["note"], c["verification"], db.signal(c["signal_id"]) or {})
                rows.append({"case_id": c["case_id"], "planner": (c["planner"] or "").split(" [")[0],
                             "verifier_passed": bool(c["verification"].get("passed")),
                             "binding_flags": sorted({f["issue"] for f in flags})})
        finally:
            db.close()
    issues = Counter(i for r in rows for i in r["binding_flags"])
    return {"notes": len(rows), "binding_passed": sum(1 for r in rows if not r["binding_flags"]),
            "verifier_passed": sum(1 for r in rows if r["verifier_passed"]),
            "verifier_passed_but_binding_flagged": sum(1 for r in rows if r["verifier_passed"] and r["binding_flags"]),
            "issues": dict(issues), "rows": rows}


def deterministic_regression() -> dict:
    from src.agents.investigator import Investigator
    from src.agents.recorded import RecordedClient, RecordedEvidenceStore
    from src.agents.tools import ToolRegistry
    from src.observability.tracing import Tracer
    from src.pipeline import load_sanctions
    from src.state import StateDB
    protocol = json.loads(E019_PROTOCOL.read_text(encoding="utf-8"))
    sanctions = load_sanctions()
    rows = []
    for t in protocol["targets"]:
        row = {k: t[k] for k in ("stratum", "category", "height", "name", "status")}
        for arm in ("baseline", "bound"):
            tmp = Path(tempfile.mkdtemp(prefix="e025-"))
            try:
                src = STATE / DET_DBS[t["source_db"]]
                with sqlite3.connect(src) as a, sqlite3.connect(tmp / "d.sqlite") as b:
                    a.backup(b)
                db = StateDB(tmp / "d.sqlite")
                client = RecordedClient(db)
                store = RecordedEvidenceStore(db, client_factory=lambda: client)
                inv = Investigator(lambda m, tr: ToolRegistry(db, store, m, tr, sanctions=sanctions),
                                   evidence_bound=(arm == "bound"))
                res = inv.investigate(db.signal(t["signal_id"]), Tracer())
                rep = res.verification
                row[arm] = {"passed": bool(rep["passed"]), "claims_verified": rep["claims_verified"],
                            "claims_total": rep["claims_total"],
                            "unsupported_in_final": sum(1 for c in res.final_note.get("claims") or []
                                                        if c["id"] not in {r["claim_id"] for r in rep["results"]
                                                                           if r["outcome"] == "VERIFIED"}),
                            "binding_flags": sorted({f["issue"] for f in check_binding(
                                res.final_note, rep, db.signal(t["signal_id"]) or {})}),
                            "planner": res.planner, "recommended_action": res.final_note.get("recommended_action")}
                db.close()
            except Exception as exc:  # noqa: BLE001 - recorded, never hidden
                row[arm] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        rows.append(row)
    ok = [r for r in rows if "error" not in r["baseline"] and "error" not in r["bound"]]
    return {
        "targets": len(rows), "completed": len(ok),
        "baseline_verifier_passed": sum(r["baseline"]["passed"] for r in ok),
        "bound_verifier_passed": sum(r["bound"]["passed"] for r in ok),
        "bound_binding_passed": sum(1 for r in ok if not r["bound"]["binding_flags"]),
        "baseline_binding_passed": sum(1 for r in ok if not r["baseline"]["binding_flags"]),
        "unsupported_claims_in_final_bound": sum(r["bound"]["unsupported_in_final"] for r in ok),
        "decision_changed": sum(1 for r in ok if r["baseline"]["recommended_action"] != r["bound"]["recommended_action"]),
        "held_out_alerts": "not run: no unused ALERT exists in the local data (E019 held-out alert stratum)",
        "rows": rows,
    }


def analyse() -> dict:
    run_id, started = make_run_id("E025"), utc_now_iso()
    out = {"run_id": run_id, "mode": "offline analysis: no network, no inference, no hosted calls",
           "e024_diagnosis": e024_diagnosis(), "stored_notes": stored_notes(),
           "deterministic_regression": deterministic_regression()}
    d = OUT_ROOT / run_id
    files = [write_json(d / "analysis.json", out)]
    inputs = [E024_DIR / "investigation.json", E019_PROTOCOL]
    write_json(MANIFESTS / f"{run_id}.json", build_manifest(
        run_id=run_id, experiment="E025_evidence_bound_analysis", started_at=started,
        config={"network": "none", "e019_protocol_sha256": sha256_file(E019_PROTOCOL)}, files=files + inputs,
        extra={"summary": {"stored_notes": {k: v for k, v in out["stored_notes"].items() if k != "rows"},
                           "deterministic_regression": {k: v for k, v in out["deterministic_regression"].items()
                                                        if k != "rows"},
                           "e024_fallback": out["e024_diagnosis"]["fallback_deterministic"]}}))
    return out


def protocol() -> None:
    if PROTOCOL.exists():
        raise SystemExit("evals/e025/protocol.json exists and is never re-frozen.")
    p = {
        "schema": 1, "title": "E025: one fresh evidence-bound investigation (proposed; needs approval)",
        "frozen_at_utc": utc_now_iso(),
        "question": "With evidence-bound narratives, does a fresh live note pass both the deterministic verifier "
                    "(unchanged) and the hosted Future AGI evaluator on the signal where E024 failed both?",
        "target": {"signal_id": "0000000000000000000162ae389328adf70bd3856cd1aff101209465ea1725de:repeated_amounts",
                   "source_db": "E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite",
                   "why": "same signal as E024 attempt 2 for a direct comparison; it is a regression target, not "
                          "held out"},
        "changes_under_test": ["evidence_bound=True: cited assessment, limitation-only uncertainty, bound revision "
                               "feedback, compiled fallback"],
        "unchanged": ["deterministic verifier and every threshold", "hosted evaluator (detect_hallucination, "
                      "turing_flash) and its context (verified claims)", "dual verification rules"],
        "budget": {"nvidia_http_attempts": 12, "hosted_evaluations": 2, "traces": 1, "blockchain_requests": 0},
        "criteria": {"C1": "0 unsupported claims in the final note (hard)",
                     "C2": "deterministic verifier and binding check both pass on the final note",
                     "C3": "hosted evaluator passes the final note",
                     "C4": "report separately whether the final narrative is the model's or the compiled fallback"},
        "reporting": "A pass via the compiled fallback is reported as a fallback, not as an LLM narrative success. "
                     "One run is a demonstration, not a reliability measurement.",
    }
    PROTOCOL.parent.mkdir(parents=True, exist_ok=True)
    write_json(PROTOCOL, p)
    PROTOCOL.with_suffix(".sha256").write_text(sha256_file(PROTOCOL) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(p, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("analyse", "protocol"))
    a = ap.parse_args()
    if a.mode == "protocol":
        protocol()
        return
    out = analyse()
    s = out["deterministic_regression"]
    print(json.dumps({"run_id": out["run_id"], "e024_diagnosis": {k: v for k, v in out["e024_diagnosis"].items()
                                                                   if k != "fallback_note"},
                      "stored_notes": {k: v for k, v in out["stored_notes"].items() if k != "rows"},
                      "deterministic_regression": {k: v for k, v in s.items() if k != "rows"}}, indent=1))


if __name__ == "__main__":
    main()
