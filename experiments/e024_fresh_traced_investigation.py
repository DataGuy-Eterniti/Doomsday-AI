"""E024: one fresh, live investigation traced end to end in Future AGI, with dual verification.

Approved by the owner on 2026-12-24 within: at most 12 NVIDIA free-tier calls, one Future AGI trace and two hosted
evaluations, using cached blockchain data only. Stop at once if the free tier cannot be confirmed, a billing or
authorisation error appears, or any spend would be required.

Target: signal 980780 repeated_amounts (block 0000…25de), the signal of E018 case c66672 and of E020/E021, so the
fresh run can be compared with the recorded one. It is in the E019 *regression* set, not the held-out set.

What runs
1. a copy of the E018 state database (cached block/tx evidence) is made; evidence comes from RecordedEvidenceStore,
   which never opens a socket; sanctions screening uses the local checksum-verified SDN extract;
2. the live NVIDIA model plans and calls tools; the deterministic verifier (with the E021 screening rules) checks the
   note; the bounded revision loop runs if needed;
3. hosted detect_hallucination (turing_flash) on the final note and on the model's first draft, both against the
   final note's verified claims (complete context, as in E021);
4. dual verification reconciles the deterministic report with the hosted verdict on the final note;
5. the case is opened as PENDING for a named analyst; this script never decides it.
Everything from step 2 to 4 is one OpenTelemetry trace exported to Future AGI.

Modes: freeze | run --confirm-free-tier --approved-by NAME
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
from collections import Counter

import requests

from src.agents.dual_verification import reconcile
from src.agents.investigator import Investigator
from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.pipeline import load_sanctions, render_text
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json
from src.state import StateDB

SOURCE_DB = "E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite"
SIGNAL_ID = "0000000000000000000162ae389328adf70bd3856cd1aff101209465ea1725de:repeated_amounts"
STATE = REPO_ROOT / "data/state"
PROTOCOL = REPO_ROOT / "evals/e024/protocol.json"
OUT_ROOT = REPO_ROOT / "results/raw/e024_fresh_traced_investigation"
MAX_NVIDIA_CALLS, MAX_HOSTED_EVALS, MAX_STEPS = 12, 2, 7
STOP_STATUSES = {401, 402, 403}
EVAL_NAME, ENGINE, MODEL = "detect_hallucination", "turing", "turing_flash"
QUESTION = ("Write the assessment for an analyst case note about this Bitcoin block signal, using only the "
            "verified claims as evidence.")


def freeze() -> None:
    protocol = {
        "experiment": "E024_fresh_traced_investigation", "frozen_at_utc": utc_now_iso(),
        "approval": "owner, 2026-12-24: <=12 NVIDIA free-tier calls, 1 trace, 2 hosted evaluations, cached data only",
        "source_db": SOURCE_DB, "source_db_sha256": sha256_file(STATE / SOURCE_DB), "signal_id": SIGNAL_ID,
        "budget": {"nvidia_http_attempts": MAX_NVIDIA_CALLS, "hosted_evaluations": MAX_HOSTED_EVALS, "traces": 1,
                   "blockchain_requests": 0, "max_steps": MAX_STEPS},
        "hosted": {"eval": EVAL_NAME, "engine": ENGINE, "model": MODEL,
                   "items": ["final note assessment", "model's first draft assessment"],
                   "context": "the verified claim texts of the final note"},
        "stop_rules": ["provider not nvidia, free tier not confirmed, paid inference allowed or LLM_MAX_CALLS != 12",
                       "any HTTP 401/402/403 from the provider: no hosted evaluation is sent",
                       "any hosted error mentioning billing, payment, credit, quota or authorisation"],
        "criteria": {
            "C1_trace": "one trace exported (register + flush succeed); confirmed in the UI by a named human",
            "C2_budget": "NVIDIA attempts <= 12, hosted evaluations <= 2, blockchain requests = 0",
            "C3_verification": "the final note passes the deterministic verifier, or the case abstains/redacts; "
                               "no unverified claim in the final note",
            "C4_dual": "a dual-verification verdict is recorded; a disputed verdict is escalated, never accepted",
            "C5_human": "the case is pending; only a named analyst decides it",
        },
        "reporting": "all outcomes are reported, including fallbacks, timeouts and disputes",
    }
    write_json(PROTOCOL, protocol)
    PROTOCOL.with_suffix(".sha256").write_text(sha256_file(PROTOCOL) + "\n", encoding="utf-8", newline="\n")
    print(f"frozen {PROTOCOL.relative_to(REPO_ROOT).as_posix()} sha256={sha256_file(PROTOCOL)}")


def preflight():
    from src.llm import get_provider, load_settings
    from src.llm.settings import FREE_TIER_PROVIDERS
    s = load_settings()
    name = s.resolved_provider()
    if name != "nvidia" or name not in FREE_TIER_PROVIDERS or s.allow_paid_inference or \
            not s.nvidia_free_endpoint_confirmed or s.llm_max_calls != MAX_NVIDIA_CALLS:
        raise SystemExit("Stop: free-tier NVIDIA with ALLOW_PAID_INFERENCE=false and LLM_MAX_CALLS=12 is required. "
                         "Nothing was sent.")
    if not s.fi_credentials_present:
        raise SystemExit("Stop: Future AGI keys are not both set. Nothing was sent.")
    statuses: list[int] = []
    session = requests.Session()
    session.hooks["response"].append(lambda r, *a, **k: statuses.append(r.status_code))
    provider = get_provider(s, session=session)
    provider.max_calls = MAX_NVIDIA_CALLS
    return s, provider, statuses


def run(approved_by: str) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    expected = PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip()
    if sha256_file(PROTOCOL) != expected:
        raise SystemExit("E024 protocol changed after freezing; run refused.")
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if sha256_file(STATE / SOURCE_DB) != protocol["source_db_sha256"]:
        raise SystemExit("Source database changed since freezing; run refused.")
    settings, provider, statuses = preflight()
    from experiments.e020_futureagi_integration import hosted_eval
    from src.observability.tracing import init_tracing

    run_id, started = make_run_id("E024"), utc_now_iso()
    out = OUT_ROOT / run_id
    progress = out / "progress.jsonl"

    def note_progress(event: str, **data) -> None:
        # Written as it happens, so an interrupted run still shows what was spent (E024 attempt 1 left nothing).
        progress.parent.mkdir(parents=True, exist_ok=True)
        with progress.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": utc_now_iso(), "event": event, **data}) + "\n")

    note_progress("started", approved_by=approved_by, protocol_sha256=sha256_file(PROTOCOL))
    db_path = STATE / f"{run_id}-{SOURCE_DB}"
    with sqlite3.connect(STATE / SOURCE_DB) as src, sqlite3.connect(db_path) as dst:
        src.backup(dst)
    db = StateDB(db_path)
    client = RecordedClient(db)
    store = RecordedEvidenceStore(db, client_factory=lambda: client)
    sanctions = load_sanctions()
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t, sanctions=sanctions), provider=provider,
                       compile_claims=True, max_steps=MAX_STEPS)
    signal = db.signal(SIGNAL_ID)
    tracer = init_tracing(settings)
    tstatus = tracer.status()
    if tstatus.get("future_agi") != "configured":
        db.close()
        raise SystemExit(f"Stop: Future AGI tracing not configured ({tstatus.get('reason')}). No inference was run.")
    hosted: dict = {}
    stop = None
    t0 = time.monotonic()
    with tracer.span("e024.fresh_investigation", kind="CHAIN",
                     attrs={"doomsday.replay": False, "doomsday.run_id": run_id, "doomsday.signal_id": SIGNAL_ID,
                            "doomsday.evidence_source": "historical_cache:no_live_refresh"}) as top:
        res = inv.investigate(signal, tracer)
        note_progress("investigation_done", nvidia_http_attempts=provider.calls_made,
                      provider_http_statuses=dict(Counter(statuses)), planner=res.planner,
                      verification_passed=res.verification.get("passed"))
        denied = sorted({c for c in statuses if c in STOP_STATUSES})
        if denied:
            stop = f"provider returned HTTP {denied}; hosted evaluations not sent"
        context = "\n".join(r["text"] for r in res.verification.get("results", []) if r.get("outcome") == "VERIFIED")
        items = [("final", res.final_note.get("assessment", "")), ("draft", (res.draft_note or {}).get("assessment", ""))]
        if not stop:
            from fi.evals import evaluate
            for label, text in items[:MAX_HOSTED_EVALS]:
                with tracer.span(f"futureagi.{EVAL_NAME}.{label}", kind="EVALUATOR", input=text,
                                 attrs={"eval.name": EVAL_NAME, "eval.model": MODEL}) as sp:
                    r = hosted_eval(evaluate, settings, text, context) if text else \
                        {"ok": False, "error": "no text to evaluate"}
                    hosted[label] = r
                    note_progress("hosted_eval", item=label, ok=r.get("ok"), passed=r.get("passed"),
                                  eval_id=r.get("eval_id"), error=r.get("error"))
                    sp.set_output({k: r.get(k) for k in ("ok", "passed", "eval_id", "error")})
                    if not r.get("ok") and any(w in str(r.get("error")).lower()
                                               for w in ("402", "billing", "payment", "credit", "quota", "401", "403")):
                        stop = f"hosted evaluation error: {str(r.get('error'))[:200]}"
                        break
        verdict = reconcile(res.verification, hosted.get("final"), revisions_left=0,
                            offline=bool(stop and not hosted))
        with tracer.span("dual_verification.reconcile", kind="GUARDRAIL",
                         attrs={"dual.status": verdict.status, "dual.action": verdict.action}) as sp:
            sp.set_output(verdict.to_dict())
        top.set_attr("doomsday.dual_status", verdict.status)
        top.set_output(res.final_note.get("headline", ""))
    flushed = tracer.flush()
    note_progress("trace_flushed", flush_result=flushed, spans=len(tracer.export()))
    note = dict(res.final_note, dual_verification=verdict.to_dict() | {
        "hosted_eval": EVAL_NAME, "hosted_model": MODEL, "context": "verified claims of the final note",
        "trace_id": next((s.get("otel_trace_id") for s in tracer.export() if s.get("otel_trace_id")), None)})
    case = CaseStore(db).create(res.case_id, SIGNAL_ID, signal["block_hash"], note, res.verification, res.memory,
                                res.planner)
    db.close()
    case_dict = res.to_dict() | {"final_note": note}
    spans = tracer.export()
    files = [write_json(out / f"{res.case_id}.json", case_dict),
             write_json(out / "spans.json", spans),
             write_json(out / "hosted_evaluations.json", hosted)]
    txt = out / f"{res.case_id}.txt"
    txt.write_text(render_text(note, res.verification) + "\n", encoding="utf-8", newline="\n")
    files.append(txt)
    trace_ids = sorted({s["otel_trace_id"] for s in spans if s.get("otel_trace_id")})
    log = res.memory.get("planner_log") or []
    summary = {
        "run_id": run_id, "approved_by": approved_by, "protocol_sha256": sha256_file(PROTOCOL),
        "case_id": case["case_id"], "case_status": case["status"], "state_db": db_path.name,
        "planner": res.planner, "nvidia_http_attempts": provider.calls_made,
        "provider_http_statuses": dict(Counter(statuses)), "blockchain_requests": 0,
        "wall_s": round(time.monotonic() - t0, 2),
        "verification": {k: res.verification.get(k) for k in ("passed", "claims_total", "claims_verified",
                                                                "claims_removed")},
        "narrative_flags": [f["issue"] for f in res.verification.get("narrative_flags") or []],
        "revisions": sum(1 for e in log if e.get("kind") in ("revision_verified", "revision_outcome")),
        "fallback": any(e.get("kind") == "fallback" for e in log),
        "hosted_evaluations": {k: {x: v.get(x) for x in ("ok", "passed", "score", "eval_id", "error")}
                               for k, v in hosted.items()},
        "dual_verification": verdict.to_dict(),
        "trace_id": trace_ids[0] if len(trace_ids) == 1 else trace_ids,
        "spans_sent": len(spans), "flush_result": flushed, "project": tstatus.get("project"),
        "session_id": tracer.session_id, "stop": stop, "ui_confirmed": False,
    }
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E024_fresh_traced_investigation", started_at=started,
                         config={"protocol": PROTOCOL.relative_to(REPO_ROOT).as_posix(),
                                 "source_db": SOURCE_DB, "signal_id": SIGNAL_ID},
                         files=files + [progress, PROTOCOL], extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("freeze", "run"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    a = ap.parse_args()
    if a.mode == "freeze":
        freeze()
    elif not (a.confirm_free_tier and a.approved_by):
        raise SystemExit("The run needs --confirm-free-tier and --approved-by NAME. Nothing was sent.")
    else:
        run(a.approved_by)


if __name__ == "__main__":
    main()
