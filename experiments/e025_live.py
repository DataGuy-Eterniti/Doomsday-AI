"""E025 live: one fresh evidence-bound investigation, traced in Future AGI, with hosted evaluation and dual verification.

PREPARED, NOT RUN. It sends nothing without a recorded authorization (`authorize --by NAME`) and
`run --confirm-free-tier --approved-by NAME`. The frozen protocol is evals/e025/protocol.json (budget 12 NVIDIA HTTP
attempts / 2 hosted evaluations / 1 trace, 0 blockchain requests; criteria C1-C4).

Same design as the E024 interruption-safe runner, which it reuses (ledger, hosted phase, dual verification). The
E024 module itself is not changed. Differences under test:
* ``evidence_bound=True``: cited assessment sentences, limitation-only uncertainty, bound revision feedback, and a
  note compiled from verified claims if the model's narrative cannot pass (reported as a fallback, never as LLM
  success);
* the runtime injection guard in local-regex-only mode. The protocol budgets no hosted calls for it, so hosted
  injection screening is NOT part of this run, and the summary says so.

What the run demonstrates, each read from the record: the statistical signal (E009 repeated_amounts ALERT on block
980780), autonomous planning and tool calls on recorded hash-verified evidence, claims compiled from tool evidence
and checked by the unchanged deterministic verifier, citation binding and explicit uncertainty, hosted Future AGI
evaluation, one Future AGI trace, and a PENDING case that only a named analyst can decide.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import Counter

from src.budget_ledger import BudgetLedger, LedgerSession
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json

PROTOCOL = REPO_ROOT / "evals/e025/protocol.json"
E024_PROTOCOL = REPO_ROOT / "evals/e024/protocol.json"  # holds the frozen SHA-256 of the same source database
STATE = REPO_ROOT / "data/state"
OUT_ROOT = REPO_ROOT / "results/raw/e025_live"
LEDGER = REPO_ROOT / "results/e025_evidence_bound/ledger.jsonl"
LOCK = STATE / "E025.lock"
COPY_DIR = STATE  # where the working copy of the source database is written
NV, HOSTED, TRACES = "nvidia_http_attempts", "hosted_evaluations", "traces"
MAX = {NV: 12, HOSTED: 2, TRACES: 1}
MAX_STEPS = 7
STOP_STATUSES = {401, 402, 403}
FALLBACK_MARK = "[narrative compiled from verified claims]"


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def protocol() -> dict:
    if sha256_file(PROTOCOL) != PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip():
        raise SystemExit("E025 protocol changed after freezing; run refused. Nothing was sent.")
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


def source_db(p: dict):
    path = STATE / p["target"]["source_db"]
    expected = json.loads(E024_PROTOCOL.read_text(encoding="utf-8"))["source_db_sha256"]
    if not path.exists() or sha256_file(path) != expected:
        raise SystemExit("Source database missing or changed since E024 froze its hash; run refused. Nothing was sent.")
    return path


def readiness(settings=None) -> dict:
    """Offline checks only: no network, no key values printed."""
    from src.llm import load_settings
    from src.llm.settings import FREE_TIER_PROVIDERS
    s = settings or load_settings()
    p = protocol()
    out = {"protocol_sha256_ok": True, "budget": p["budget"]}
    try:
        source_db(p)
        out["source_db_ok"] = True
    except SystemExit as exc:
        out["source_db_ok"], out["source_db_problem"] = False, str(exc)
    led = BudgetLedger(LEDGER)
    auth = led.current()
    out["authorization"] = {"present": bool(auth), "by": (auth or {}).get("by"),
                            "remaining": led.remaining(auth["auth_id"]) if auth else None}
    name = s.resolved_provider()
    out["provider"] = {"name": name, "free_tier_listed": name in FREE_TIER_PROVIDERS,
                       "nvidia_free_endpoint_confirmed": bool(s.nvidia_free_endpoint_confirmed),
                       "allow_paid_inference": bool(s.allow_paid_inference), "llm_max_calls": s.llm_max_calls}
    out["futureagi_keys_present"] = bool(s.fi_credentials_present)
    out["lock_present"] = LOCK.exists()
    blockers = []
    if not out["source_db_ok"]:
        blockers.append("source database")
    if not auth:
        blockers.append("no recorded authorization (authorize --by NAME)")
    elif any(out["authorization"]["remaining"].get(k, 0) < 1 for k in MAX):
        blockers.append("authorization has no remaining budget for one of NVIDIA / hosted / trace")
    if name != "nvidia" or s.allow_paid_inference or not s.nvidia_free_endpoint_confirmed or s.llm_max_calls != MAX[NV]:
        blockers.append("provider must be free-tier NVIDIA, ALLOW_PAID_INFERENCE=false, LLM_MAX_CALLS=12")
    if not s.fi_credentials_present:
        blockers.append("Future AGI keys not both set")
    if LOCK.exists():
        blockers.append("lock file present: inspect the previous run first")
    out["blockers"] = blockers
    out["ready"] = not blockers
    out["note"] = "Free-tier credit balances are not visible to this check; a person confirms them before the run."
    return out


def outcome(inv: dict, binding_flags: list, hosted: dict) -> dict:
    """Separate LLM narrative success from the compiled fallback (protocol C4)."""
    planner = inv.get("planner", "")
    log = inv.get("memory", {}).get("planner_log") or []
    fallback = FALLBACK_MARK in planner or any(e.get("kind") == "narrative_fallback" and e.get("verifier_passed")
                                               and not e.get("binding_flags") for e in log)
    ver = inv.get("verification") or {}
    unsupported = [r for r in ver.get("results") or [] if r.get("outcome") != "VERIFIED"
                   and r.get("claim_id") in {c.get("id") for c in inv.get("final_note", {}).get("claims") or []}]
    final_hosted = (hosted or {}).get("final") or {}
    c1 = not unsupported
    c2 = bool(ver.get("passed")) and not binding_flags
    c3 = bool(final_hosted.get("ok")) and bool(final_hosted.get("passed"))
    return {"C1_no_unsupported_claims": c1, "C2_verifier_and_binding_pass": c2,
            "C3_hosted_passes_final": c3 if final_hosted else None,
            "C4_narrative_source": "compiled fallback" if fallback else ("llm" if planner.startswith("llm:")
                                                                         else "deterministic"),
            "llm_narrative_success": bool(c1 and c2 and not fallback and planner.startswith("llm:")),
            "binding_flags": [f["issue"] for f in binding_flags]}


def run(approved_by: str, *, settings=None, provider_factory=None, tracer_factory=None) -> dict:
    """The live run. The factories exist only for the offline rehearsal test; the real run uses none of them."""
    from experiments.e024_fresh_traced_investigation import hosted_phase
    from src.agents.dual_verification import reconcile
    from src.agents.evidence_binding import check_binding
    from src.agents.injection_guard import build_guard
    from src.agents.investigator import Investigator
    from src.agents.recorded import RecordedClient, RecordedEvidenceStore
    from src.agents.tools import ToolRegistry
    from src.compliance.cases import CaseStore
    from src.pipeline import load_sanctions, render_text
    from src.state import StateDB

    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    p = protocol()
    src = source_db(p)
    ready = readiness(settings)
    if not ready["ready"] and provider_factory is None:
        raise SystemExit("Stop: " + "; ".join(ready["blockers"]) + ". Nothing was sent.")
    led = BudgetLedger(LEDGER)
    auth = led.current()
    if not auth:
        raise SystemExit("Stop: no recorded authorization. Nothing was sent.")
    run_id = make_run_id("E025")
    started = utc_now_iso()
    out = OUT_ROOT / run_id
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit("Stop: E025.lock exists; inspect the previous run. Nothing was sent.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"{run_id} pid={os.getpid()} at={utc_now_iso()}\n")
    progress = out / "progress.jsonl"

    def note_progress(event: str, **data) -> None:
        progress.parent.mkdir(parents=True, exist_ok=True)
        with progress.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"at": utc_now_iso(), "event": event, **data}) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        say(f"[e025] {event} {json.dumps(data)[:300]}")

    try:
        from src.llm import get_provider, load_settings
        s = settings or load_settings()
        statuses: list[int] = []
        session = LedgerSession(led, auth["auth_id"], run_id, NV)
        session.hooks["response"].append(lambda r, *a, **k: statuses.append(r.status_code))
        provider = provider_factory(session) if provider_factory else get_provider(s, session=session)
        provider.max_calls = min(MAX[NV], led.remaining(auth["auth_id"]).get(NV, 0))
        db_path = COPY_DIR / f"{run_id}-{src.name}"
        with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as a, sqlite3.connect(db_path) as b:
            a.backup(b)
        db = StateDB(db_path)
        client = RecordedClient(db)
        store = RecordedEvidenceStore(db, client_factory=lambda: client)
        sanctions = load_sanctions()
        guard, guard_status = build_guard(want_hosted=False)
        inv_ = Investigator(lambda m, t: ToolRegistry(db, store, m, t, sanctions=sanctions), provider=provider,
                            compile_claims=True, max_steps=MAX_STEPS, evidence_bound=True, injection_guard=guard)
        signal = db.signal(p["target"]["signal_id"])
        note_progress("started", approved_by=approved_by, auth_id=auth["auth_id"], guard=guard_status["mode"],
                      remaining=led.remaining(auth["auth_id"]))
        if tracer_factory:
            tracer = tracer_factory(s)
        else:
            from src.observability.tracing import init_tracing
            led.intent(auth["auth_id"], run_id, TRACES, f"{run_id}:trace")
            tracer = init_tracing(s)
            led.result(auth["auth_id"], run_id, TRACES, f"{run_id}:trace",
                       ok=tracer.status().get("future_agi") == "configured", status=tracer.status().get("future_agi"))
            if tracer.status().get("future_agi") != "configured":
                raise SystemExit(f"Stop: Future AGI tracing not configured ({tracer.status().get('reason')}). "
                                 "No inference was run.")
        t0 = time.monotonic()
        with tracer.span("e025.evidence_bound_investigation", kind="CHAIN",
                         attrs={"doomsday.run_id": run_id, "doomsday.signal_id": signal["signal_id"],
                                "doomsday.evidence_source": "historical_cache:no_live_refresh",
                                "doomsday.injection_guard": guard_status["mode"]}) as top:
            res = inv_.investigate(signal, tracer)
            inv = res.to_dict() | {"state_db": db_path.name, "nvidia_http_attempts": provider.calls_made,
                                   "provider_http_statuses": dict(Counter(statuses))}
            write_json(out / "investigation.json", inv)  # saved before any hosted call
            note_progress("investigation_done", nvidia_http_attempts=provider.calls_made, planner=res.planner,
                          verification_passed=res.verification.get("passed"))
            binding = check_binding(res.final_note, res.verification, signal)
            context = "\n".join(r["text"] for r in res.verification.get("results", []) if r.get("outcome") == "VERIFIED")
            hosted, stop = {}, None
            if STOP_STATUSES & set(statuses):
                stop = f"provider returned {sorted(STOP_STATUSES & set(statuses))}; no hosted evaluation sent"
            else:
                hosted, stop = hosted_phase(led, auth, run_id, s, [
                    ("final", res.final_note.get("assessment", "")),
                    ("draft", (res.draft_note or {}).get("assessment", ""))], context, tracer, False, note_progress)
            verdict = reconcile(res.verification, hosted.get("final"), revisions_left=0, offline=bool(stop and not hosted))
            top.set_attr("doomsday.dual_status", verdict.status)
        flushed = tracer.flush()
        spans = tracer.export()
        trace_ids = sorted({sp["otel_trace_id"] for sp in spans if sp.get("otel_trace_id")})
        note = dict(res.final_note, dual_verification=verdict.to_dict() | {
            "hosted_eval": "detect_hallucination", "hosted_model": "turing_flash",
            "context": "verified claims of the final note", "trace_id": trace_ids[0] if trace_ids else None})
        case = CaseStore(db).create(res.case_id, signal["signal_id"], signal["block_hash"], note, res.verification,
                                    res.memory, res.planner)
        db.close()
        inv["final_note"] = note
        oc = outcome(inv, binding, hosted)
        guards = [e for e in res.memory.get("planner_log") or [] if e.get("kind") == "injection_guard"]
        summary = {
            "run_id": run_id, "approved_by": approved_by, "auth_id": auth["auth_id"],
            "protocol_sha256": sha256_file(PROTOCOL), "signal": {k: signal.get(k) for k in ("signal_id", "name", "status",
                                                                                          "height", "score")},
            "case_id": case["case_id"], "case_status": case["status"], "planner": res.planner,
            "nvidia_http_attempts": provider.calls_made, "provider_http_statuses": dict(Counter(statuses)),
            "blockchain_requests": 0, "wall_s": round(time.monotonic() - t0, 2),
            "tool_calls": len(res.memory.get("steps") or []), "evidence_items": len(res.memory.get("evidence") or {}),
            "verification": {k: res.verification.get(k) for k in ("passed", "claims_total", "claims_verified",
                                                                 "claims_removed")},
            "uncertainty_present": bool(str(res.final_note.get("uncertainty") or "").strip()),
            "criteria": oc,
            "injection_guard": {**guard_status, "screen_events": len(guards),
                                "quarantined_fields": sum(e.get("quarantined_fields") or 0 for e in guards)},
            "hosted_evaluations": {k: {x: v.get(x) for x in ("ok", "passed", "score", "eval_id", "error")}
                                   for k, v in hosted.items()},
            "dual_verification": verdict.to_dict(), "trace_id": trace_ids[0] if len(trace_ids) == 1 else trace_ids,
            "trace_flushed": flushed, "spans": len(spans), "stop": stop, "ui_confirmed": False,
            "ledger_remaining_after": led.remaining(auth["auth_id"]),
            "rehearsal": provider_factory is not None,
        }
        files = [write_json(out / "summary.json", summary), write_json(out / "spans.json", spans),
                 write_json(out / f"{res.case_id}.json", inv), write_json(out / "hosted_evaluations.json", hosted),
                 out / "investigation.json"]
        txt = out / f"{res.case_id}.txt"
        txt.write_text(render_text(note, res.verification) + "\n", encoding="utf-8", newline="\n")
        files.append(txt)
        note_progress("finished", stop=stop)
        if provider_factory is None:  # a rehearsal never writes a manifest
            man = build_manifest(run_id=run_id, experiment="E025_live_evidence_bound", started_at=started,
                                 config={"protocol": "evals/e025/protocol.json", "source_db": src.name},
                                 files=files + [progress, PROTOCOL, LEDGER], extra={"summary": summary})
            write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
        print(json.dumps(summary, indent=1))
        return summary
    finally:
        LOCK.unlink(missing_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("check", "status", "authorize", "run"))
    ap.add_argument("--by")
    ap.add_argument("--approved-by")
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    if a.mode == "check":
        print(json.dumps(readiness(), indent=1))
    elif a.mode == "status":
        led = BudgetLedger(LEDGER)
        auth = led.current()
        print(json.dumps({"authorization": auth, "remaining": led.remaining(auth["auth_id"]) if auth else None,
                          "lock": LOCK.exists(), "runs": sorted(x.name for x in OUT_ROOT.glob("E025-*"))}, indent=1))
    elif a.mode == "authorize":
        if not a.by:
            raise SystemExit("authorize needs --by NAME (the person approving the budget).")
        print(json.dumps(BudgetLedger(LEDGER).authorize(a.by, dict(MAX), note=a.note or "E025 live run"), indent=1))
    elif not (a.confirm_free_tier and a.approved_by):
        raise SystemExit("run needs --confirm-free-tier and --approved-by NAME. Nothing was sent.")
    else:
        run(a.approved_by)


if __name__ == "__main__":
    main()
