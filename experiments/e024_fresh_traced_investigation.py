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

Interruption safety (added after attempt 1, E024-20261224T112121Z, was cut off with unknown spend):
* budget comes from an append-only ledger (results/e024_fresh_traced_investigation/ledger.jsonl), not from a
  per-process counter. Every NVIDIA HTTP attempt, the trace registration and each hosted evaluation is written
  there *before* it is sent; an attempt without a result counts as spent and is never resent silently;
* attempt 1 is recorded at its upper bound (12 / 2 / 1) until a human reconciles it from the provider dashboards,
  so a rerun needs a new authorization recorded with `authorize`;
* a lock file prevents two runs at once; an interrupted run leaves it in place until a human inspects it;
* the investigation is saved to disk before any hosted call, so `--resume RUN_ID` continues with the hosted
  evaluations and case creation without new inference (untraced, to keep the one-trace budget);
* progress lines go to progress.jsonl and to stderr unbuffered (do not pipe the run through `tail`).

Modes: freeze | status | authorize --by NAME [--nvidia 12 --hosted 2 --traces 1] |
       reconcile --run RUN --by NAME --source TEXT --nvidia N --hosted N --traces N |
       run --confirm-free-tier --approved-by NAME [--resume RUN_ID] [--allow-retry-unknown]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from collections import Counter

from src.agents.dual_verification import reconcile
from src.budget_ledger import BudgetExceeded, BudgetLedger, LedgerSession, UnknownOutcome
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
LEDGER = REPO_ROOT / "results/e024_fresh_traced_investigation/ledger.jsonl"
LOCK = STATE / "E024.lock"
ATTEMPT_1 = "E024-20261224T112121Z"
MAX_NVIDIA_CALLS, MAX_HOSTED_EVALS, MAX_STEPS = 12, 2, 7
NV, HOSTED, TRACES = "nvidia_http_attempts", "hosted_evaluations", "traces"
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


def ledger() -> BudgetLedger:
    """The E024 ledger, seeded with the original authorization and attempt 1 at its upper bound."""
    led = BudgetLedger(LEDGER)
    if not led.records():
        a = led.authorize("Adeniji Elijah Adetomiwa", {NV: MAX_NVIDIA_CALLS, HOSTED: MAX_HOSTED_EVALS, TRACES: 1},
                          note="original E024 authorization, 2026-12-24 (recorded retrospectively)")
        led.unreconciled(a["auth_id"], ATTEMPT_1, {NV: MAX_NVIDIA_CALLS, HOSTED: MAX_HOSTED_EVALS, TRACES: 1},
                         note="started 11:21:15Z; state copy written 11:21:22Z; session ended before a result; "
                              "no progress log existed; spend unknown, counted at the upper bound")
    return led


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def preflight(led: BudgetLedger, auth: dict, run_id: str):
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
    session = LedgerSession(led, auth["auth_id"], run_id, NV)
    session.hooks["response"].append(lambda r, *a, **k: statuses.append(r.status_code))
    provider = get_provider(s, session=session)
    provider.max_calls = min(MAX_NVIDIA_CALLS, led.remaining(auth["auth_id"]).get(NV, 0))
    return s, provider, statuses


def acquire_lock(run_id: str) -> None:
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"Stop: {LOCK.name} exists ({LOCK.read_text(encoding='utf-8').strip()}). Another E024 run is "
                         "active or was interrupted: inspect its progress.jsonl and the ledger, then remove the lock. "
                         "Nothing was sent.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"{run_id} pid={os.getpid()} at={utc_now_iso()}\n")


def hosted_phase(led, auth, run_id, settings, items, context, tracer, allow_unknown, note_progress) -> tuple[dict, str | None]:
    """Hosted evaluations, each gated by the ledger: a recorded result is reused, an unknown outcome is not resent."""
    from experiments.e020_futureagi_integration import hosted_eval
    from fi.evals import evaluate
    hosted: dict = {}
    for label, text in items[:MAX_HOSTED_EVALS]:
        key = f"{run_id}:{label}:{hashlib.sha256((text + '\n' + context).encode()).hexdigest()[:16]}"
        prior = led.result_for(HOSTED, key)
        if prior is not None:
            hosted[label] = prior["record"] | {"reused_from_ledger": True}
            note_progress("hosted_eval_reused", item=label, eval_id=prior["record"].get("eval_id"))
            continue
        if not text:
            hosted[label] = {"ok": False, "error": "no text to evaluate"}
            continue
        try:
            led.intent(auth["auth_id"], run_id, HOSTED, key, allow_unknown=allow_unknown)
        except (BudgetExceeded, UnknownOutcome) as exc:
            return hosted, f"hosted evaluation not sent: {exc}"
        if tracer is not None:
            with tracer.span(f"futureagi.{EVAL_NAME}.{label}", kind="EVALUATOR", input=text,
                             attrs={"eval.name": EVAL_NAME, "eval.model": MODEL}) as sp:
                r = hosted_eval(evaluate, settings, text, context)
                sp.set_output({k: r.get(k) for k in ("ok", "passed", "eval_id", "error")})
        else:
            r = hosted_eval(evaluate, settings, text, context)
        rec = {k: r.get(k) for k in ("ok", "passed", "score", "eval_id", "error", "reason")}
        led.result(auth["auth_id"], run_id, HOSTED, key, ok=bool(r.get("ok")), record=rec)
        hosted[label] = r
        note_progress("hosted_eval", item=label, ok=r.get("ok"), passed=r.get("passed"), eval_id=r.get("eval_id"),
                      error=r.get("error"))
        if not r.get("ok") and any(w in str(r.get("error")).lower()
                                   for w in ("402", "billing", "payment", "credit", "quota", "401", "403")):
            return hosted, f"hosted evaluation error: {str(r.get('error'))[:200]}"
    return hosted, None


def run(approved_by: str, resume: str | None = None, allow_unknown: bool = False) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    expected = PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip()
    if sha256_file(PROTOCOL) != expected:
        raise SystemExit("E024 protocol changed after freezing; run refused.")
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if sha256_file(STATE / SOURCE_DB) != protocol["source_db_sha256"]:
        raise SystemExit("Source database changed since freezing; run refused.")
    led = ledger()
    auth = led.current()
    rem = led.remaining(auth["auth_id"])
    if not resume and (rem.get(NV, 0) < 1 or rem.get(TRACES, 0) < 1):
        raise SystemExit(f"Stop: authorization {auth['auth_id']} has no budget left ({rem}). A rerun needs a new "
                         "authorization recorded with `authorize --by NAME`, or reconciliation of earlier attempts. "
                         "Nothing was sent.")
    run_id = resume or make_run_id("E024")
    out = OUT_ROOT / run_id
    saved = out / "investigation.json"
    if resume and not saved.exists():
        raise SystemExit(f"Stop: {run_id} has no saved investigation to resume. Nothing was sent.")
    acquire_lock(run_id)
    try:
        _run(approved_by, led, auth, run_id, out, saved, bool(resume), allow_unknown)
    finally:
        LOCK.unlink(missing_ok=True)  # only on a normal or handled exit; a killed process leaves the lock


def _run(approved_by, led, auth, run_id, out, saved, resuming, allow_unknown) -> None:
    settings, provider, statuses = preflight(led, auth, run_id)
    from src.observability.tracing import init_tracing
    started = utc_now_iso()
    progress = out / "progress.jsonl"

    def note_progress(event: str, **data) -> None:
        progress.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"at": utc_now_iso(), "event": event, **data})
        with progress.open("a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        say(f"[e024] {line}")

    note_progress("resumed" if resuming else "started", approved_by=approved_by, auth_id=auth["auth_id"],
                  remaining=led.remaining(auth["auth_id"]), protocol_sha256=sha256_file(PROTOCOL))
    stop = None
    tracer = None
    t0 = time.monotonic()
    if resuming:
        inv = json.loads(saved.read_text(encoding="utf-8"))
        db_path = STATE / inv["state_db"]
        db = StateDB(db_path)
        signal = db.signal(SIGNAL_ID)
        top = None
    else:
        db_path = STATE / f"{run_id}-{SOURCE_DB}"
        with sqlite3.connect(STATE / SOURCE_DB) as src, sqlite3.connect(db_path) as dst:
            src.backup(dst)
        db = StateDB(db_path)
        client = RecordedClient(db)
        store = RecordedEvidenceStore(db, client_factory=lambda: client)
        sanctions = load_sanctions()
        investigator = Investigator(lambda m, t: ToolRegistry(db, store, m, t, sanctions=sanctions),
                                    provider=provider, compile_claims=True, max_steps=MAX_STEPS)
        signal = db.signal(SIGNAL_ID)
        led.intent(auth["auth_id"], run_id, TRACES, f"{run_id}:trace")
        tracer = init_tracing(settings)
        tstatus = tracer.status()
        led.result(auth["auth_id"], run_id, TRACES, f"{run_id}:trace", ok=tstatus.get("future_agi") == "configured",
                   status=tstatus.get("future_agi"))
        if tstatus.get("future_agi") != "configured":
            db.close()
            raise SystemExit(f"Stop: Future AGI tracing not configured ({tstatus.get('reason')}). No inference was run.")
    hosted: dict = {}

    def finish_phase(inv: dict) -> tuple:
        nonlocal stop
        context = "\n".join(r["text"] for r in inv["verification"].get("results", []) if r.get("outcome") == "VERIFIED")
        items = [("final", inv["final_note"].get("assessment", "")),
                 ("draft", (inv.get("draft_note") or {}).get("assessment", ""))]
        denied = sorted({c for c in inv.get("provider_http_statuses_list", []) if c in STOP_STATUSES})
        if denied:
            stop = f"provider returned HTTP {denied}; hosted evaluations not sent"
            return {}, reconcile(inv["verification"], None, revisions_left=0, offline=True)
        h, stop = hosted_phase(led, auth, run_id, settings, items, context, tracer, allow_unknown, note_progress)
        verdict = reconcile(inv["verification"], h.get("final"), revisions_left=0, offline=bool(stop and not h))
        return h, verdict

    if resuming:
        hosted, verdict = finish_phase(inv)
    else:
        with tracer.span("e024.fresh_investigation", kind="CHAIN",
                         attrs={"doomsday.replay": False, "doomsday.run_id": run_id, "doomsday.signal_id": SIGNAL_ID,
                                "doomsday.evidence_source": "historical_cache:no_live_refresh"}) as top:
            res = investigator.investigate(signal, tracer)
            inv = res.to_dict() | {"state_db": db_path.name, "provider_http_statuses_list": list(statuses),
                                   "nvidia_http_attempts": provider.calls_made}
            write_json(saved, inv)  # saved before any hosted call, so a later failure can resume without inference
            note_progress("investigation_done", nvidia_http_attempts=provider.calls_made,
                          provider_http_statuses=dict(Counter(statuses)), planner=res.planner,
                          verification_passed=res.verification.get("passed"))
            hosted, verdict = finish_phase(inv)
            with tracer.span("dual_verification.reconcile", kind="GUARDRAIL",
                             attrs={"dual.status": verdict.status, "dual.action": verdict.action}) as sp:
                sp.set_output(verdict.to_dict())
            top.set_attr("doomsday.dual_status", verdict.status)
            top.set_output(res.final_note.get("headline", ""))
        flushed = tracer.flush()
        note_progress("trace_flushed", flush_result=flushed, spans=len(tracer.export()))
    spans = tracer.export() if tracer else json.loads((out / "spans.json").read_text(encoding="utf-8")) \
        if (out / "spans.json").exists() else []
    if tracer:
        write_json(out / "spans.json", spans)
    trace_ids = sorted({s["otel_trace_id"] for s in spans if s.get("otel_trace_id")})
    note = dict(inv["final_note"], dual_verification=verdict.to_dict() | {
        "hosted_eval": EVAL_NAME, "hosted_model": MODEL, "context": "verified claims of the final note",
        "trace_id": trace_ids[0] if trace_ids else None})
    store_ = CaseStore(db)
    case = store_.get(inv["case_id"]) or store_.create(inv["case_id"], SIGNAL_ID, signal["block_hash"], note,
                                                       inv["verification"], inv["memory"], inv["planner"])
    db.close()
    case_dict = dict(inv, final_note=note)
    files = [write_json(out / f"{inv['case_id']}.json", case_dict), out / "spans.json" if spans else None,
             write_json(out / "hosted_evaluations.json", hosted), saved]
    files = [f for f in files if f is not None and f.exists()]
    txt = out / f"{inv['case_id']}.txt"
    txt.write_text(render_text(note, inv["verification"]) + "\n", encoding="utf-8", newline="\n")
    files.append(txt)
    log = inv["memory"].get("planner_log") or []
    summary = {
        "run_id": run_id, "approved_by": approved_by, "auth_id": auth["auth_id"], "resumed": resuming,
        "protocol_sha256": sha256_file(PROTOCOL), "case_id": case["case_id"], "case_status": case["status"],
        "state_db": db_path.name, "planner": inv["planner"], "nvidia_http_attempts": inv.get("nvidia_http_attempts"),
        "provider_http_statuses": dict(Counter(inv.get("provider_http_statuses_list", []))),
        "blockchain_requests": 0, "wall_s": round(time.monotonic() - t0, 2),
        "verification": {k: inv["verification"].get(k) for k in ("passed", "claims_total", "claims_verified",
                                                                 "claims_removed")},
        "narrative_flags": [f["issue"] for f in inv["verification"].get("narrative_flags") or []],
        "revisions": sum(1 for e in log if e.get("kind") in ("revision_verified", "revision_outcome")),
        "fallback": any(e.get("kind") == "fallback" for e in log),
        "hosted_evaluations": {k: {x: v.get(x) for x in ("ok", "passed", "score", "eval_id", "error")}
                               for k, v in hosted.items()},
        "dual_verification": verdict.to_dict(), "trace_id": trace_ids[0] if len(trace_ids) == 1 else trace_ids,
        "spans_sent": len(spans), "stop": stop, "ui_confirmed": False,
        "ledger_remaining_after": led.remaining(auth["auth_id"]),
    }
    files.append(write_json(out / "summary.json", summary))
    note_progress("finished", stop=stop)
    man = build_manifest(run_id=run_id, experiment="E024_fresh_traced_investigation", started_at=started,
                         config={"protocol": PROTOCOL.relative_to(REPO_ROOT).as_posix(),
                                 "source_db": SOURCE_DB, "signal_id": SIGNAL_ID},
                         files=files + [progress, PROTOCOL, LEDGER], extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


def status() -> None:
    led = ledger()
    auth = led.current()
    pend = sorted({r["key"] for r in led.records() if r["event"] == "intent" and led.pending(r["kind"], r["key"])})
    print(json.dumps({"authorization": auth, "spent": dict(led.spent(auth["auth_id"])),
                      "remaining": led.remaining(auth["auth_id"]), "unknown_outcomes": pend,
                      "lock": LOCK.read_text(encoding="utf-8").strip() if LOCK.exists() else None,
                      "runs": sorted(p.name for p in OUT_ROOT.glob("E024-*"))}, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("freeze", "status", "authorize", "reconcile", "run"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    ap.add_argument("--by")
    ap.add_argument("--resume")
    ap.add_argument("--allow-retry-unknown", action="store_true")
    ap.add_argument("--run")
    ap.add_argument("--source")
    ap.add_argument("--nvidia", type=int, default=MAX_NVIDIA_CALLS)
    ap.add_argument("--hosted", type=int, default=MAX_HOSTED_EVALS)
    ap.add_argument("--traces", type=int, default=1)
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    budget = {NV: a.nvidia, HOSTED: a.hosted, TRACES: a.traces}
    if a.mode == "freeze":
        freeze()
    elif a.mode == "status":
        status()
    elif a.mode == "authorize":
        if not a.by or a.nvidia > MAX_NVIDIA_CALLS or a.hosted > MAX_HOSTED_EVALS or a.traces > 1:
            raise SystemExit("authorize needs --by NAME and a budget within the protocol (<=12 / <=2 / <=1).")
        print(json.dumps(ledger().authorize(a.by, budget, note=a.note), indent=1))
    elif a.mode == "reconcile":
        if not (a.run and a.by and a.source):
            raise SystemExit("reconcile needs --run, --by and --source (where the counts were read).")
        print(json.dumps(ledger().reconcile(a.run, budget, a.by, a.source), indent=1))
    elif not (a.confirm_free_tier and a.approved_by):
        raise SystemExit("The run needs --confirm-free-tier and --approved-by NAME. Nothing was sent.")
    else:
        run(a.approved_by, a.resume, a.allow_retry_unknown)


if __name__ == "__main__":
    main()
