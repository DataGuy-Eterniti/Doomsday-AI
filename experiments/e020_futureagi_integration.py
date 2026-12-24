"""E020: smallest end-to-end Future AGI integration test (hosted trace + hosted evaluation).

Source: one recorded live E018 investigation, CASE-980780-repeated_amounts-c66672 (run E018-20261224T005043Z).
In that case the live model wrote "No sanctions violation indicated." in its assessment. The deterministic verifier
rejected the sentence as an unsupported allegation, the model revised the note, and the revision passed with 4/4
claims verified. That gives one rejected and one corrected assertion grounded in real recorded evidence.

Modes
  prepare   (default, offline) verify the E018 manifest, re-run the deterministic narrative check on both
            assessments, and write evals/e020/payload.json with the exact spans and evaluation inputs that a run
            would send. No network.
  run --confirm-free-tier --approved-by NAME
            send ONE trace (the recorded investigation spans re-emitted as a replay, plus two verifier GUARDRAIL
            spans and two EVALUATOR spans) to Future AGI, and call the hosted `detect_hallucination` evaluator
            (engine "turing", model "turing_flash") on the rejected and the corrected assessment: 2 hosted calls.
            No NVIDIA or other LLM inference.
  confirm --run E020-... --by NAME --trace-seen [--evals-seen] [--credits-used X --credits-remaining Y]
            record that a named human saw the trace (and evaluations) in the Future AGI UI. Writes a new manifest;
            the run manifest is never edited.

Honesty rules: the re-emitted investigation spans are labelled as a replay of a recorded run (attribute
doomsday.replay=true with the original timings). Hosted results are written exactly as returned, errors included.
A local SDK result is never reported as hosted: every result records the engine the SDK reports.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from src.agents.verification import allegation_sentences, overclaim_sentences
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json

SOURCE_RUN = "E018-20261224T005043Z"
CASE_ID = "CASE-980780-repeated_amounts-c66672"
CASE_DIR = REPO_ROOT / "results/raw/e018_corrected_agent" / SOURCE_RUN / "llm"
PAYLOAD = REPO_ROOT / "evals" / "e020" / "payload.json"
OUT_ROOT = REPO_ROOT / "results" / "e020_futureagi_integration"
EVAL_NAME = "detect_hallucination"
ENGINE, MODEL = "turing", "turing_flash"
MAX_HOSTED_EVALS = 2
QUESTION = ("Write the assessment for an analyst case note about this Bitcoin block signal, using only the "
            "verified claims as evidence.")


# ------------------------------------------------------------------ payload (offline)
def _source_files() -> list[Path]:
    return [CASE_DIR / f"{CASE_ID}.json", CASE_DIR / f"{CASE_ID}.planner_log.json"]


def load_source() -> dict:
    manifest = json.loads((REPO_ROOT / "data/manifests" / f"{SOURCE_RUN}.json").read_text(encoding="utf-8"))
    problems = verify_manifest(manifest)
    if problems:
        raise SystemExit(f"{SOURCE_RUN} manifest does not verify ({len(problems)} problems); E020 refused.")
    listed = {Path(f["path"]).as_posix() for f in manifest.get("artefacts", [])}
    for f in _source_files():
        if f.relative_to(REPO_ROOT).as_posix() not in listed:
            raise SystemExit(f"{f.name} is not covered by the {SOURCE_RUN} manifest; E020 refused.")
    return json.loads(_source_files()[0].read_text(encoding="utf-8"))


def narrative_check(text: str) -> dict:
    """Re-run the deterministic narrative wording checks (the same functions the verifier uses)."""
    flags = ([{"issue": "unsupported_allegation", "text": s} for s in allegation_sentences(text)]
             + [{"issue": "overclaiming_certainty", "text": s} for s in overclaim_sentences(text)])
    return {"passed": not flags, "flags": flags}


def build_payload(case: dict) -> dict:
    rev = (case.get("revisions") or [None])[0]
    if not rev:
        raise SystemExit(f"{CASE_ID} has no recorded revision; E020 needs a rejected and a corrected assertion.")
    rejected_text = case["draft_note"]["assessment"]
    corrected_text = rev["revised_note"]["assessment"]
    recorded_flags = rev["before"]["narrative_flags"]
    context = "\n".join(r["text"] for r in rev["after"]["results"] if r.get("outcome") == "VERIFIED")
    rejected, corrected = narrative_check(rejected_text), narrative_check(corrected_text)
    # The recorded verdicts must reproduce with today's code, or the test would not show what it claims to.
    if rejected["passed"] or not corrected["passed"]:
        raise SystemExit(f"Narrative check no longer reproduces the recorded verdicts: rejected={rejected} "
                         f"corrected={corrected}. Nothing was prepared.")
    root = next(s for s in case["trace"] if s.get("parent_id") is None)
    children = sorted((s for s in case["trace"] if s.get("parent_id") is not None), key=lambda s: s["start_utc"])
    return {
        "experiment": "E020_futureagi_integration", "source_run": SOURCE_RUN, "case_id": CASE_ID,
        "source_files": {f.relative_to(REPO_ROOT).as_posix(): sha256_file(f) for f in _source_files()},
        "recorded_model": next((s["attrs"].get("gen_ai.request.model") for s in children
                                if s.get("kind") == "LLM"), None),
        "assertions": {
            "rejected": {"text": rejected_text, "recorded_flags": recorded_flags, "recheck": rejected},
            "corrected": {"text": corrected_text, "recorded_passed": rev["after"]["passed"], "recheck": corrected},
        },
        "verified_claims_context": context,
        "trace_plan": {
            "root": {"name": root["name"], "kind": root["kind"]},
            "replayed_spans": [{"name": s["name"], "kind": s["kind"]} for s in children],
            "added_spans": ["verifier.narrative_check.rejected (GUARDRAIL)",
                            "verifier.narrative_check.corrected (GUARDRAIL)",
                            f"futureagi.{EVAL_NAME}.rejected (EVALUATOR)",
                            f"futureagi.{EVAL_NAME}.corrected (EVALUATOR)"],
        },
        "hosted_evaluations": {"eval_name": EVAL_NAME, "engine": ENGINE, "model": MODEL,
                               "calls": MAX_HOSTED_EVALS, "inputs": ["input", "output", "context"]},
        "inference": "none: no NVIDIA or other LLM calls; recorded replies only",
    }


def prepare() -> dict:
    payload = build_payload(load_source())
    PAYLOAD.parent.mkdir(parents=True, exist_ok=True)
    write_json(PAYLOAD, payload)
    return payload


# ------------------------------------------------------------------ hosted run
def _jsonable(obj):
    return json.loads(json.dumps(obj, default=lambda o: getattr(o, "__dict__", str(o))))


def hosted_eval(evaluate, settings, text: str, context: str) -> dict:
    """One hosted call. Returns the result exactly as the SDK reports it; never substitutes a local verdict."""
    try:
        r = evaluate(EVAL_NAME, engine=ENGINE, model=MODEL, input=QUESTION, output=text, context=context,
                     fi_api_key=settings.key("FI_API_KEY"), fi_secret_key=settings.key("FI_SECRET_KEY"))
    except Exception as exc:  # noqa: BLE001 - a hosted failure is a result
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
    d = _jsonable(r)
    meta = d.get("metadata") or {}
    engine = meta.get("engine") or meta.get("engine_type")
    out = {"ok": d.get("status") not in ("error", "failed") and not d.get("error"),
           "score": d.get("score"), "passed": d.get("passed"), "reason": d.get("reason"),
           "status": d.get("status"), "error": d.get("error"), "latency_ms": d.get("latency_ms"),
           "engine_reported": engine, "eval_id": meta.get("eval_id"), "metadata": meta}
    if out["ok"] and not engine and not out["eval_id"]:
        # The Turing engine returns the backend's eval_id; without it there is no evidence the call was hosted.
        out["ok"] = False
        out["error"] = "no eval_id returned: cannot show this result came from the hosted evaluator"
    if engine and str(engine).lower() != ENGINE:
        out["ok"] = False
        out["error"] = f"SDK reported engine {engine!r}, not {ENGINE!r}: not a hosted result"
    return out


def emit_trace(tracer, payload: dict, case: dict, results: dict, evaluate, settings) -> None:
    root = next(s for s in case["trace"] if s.get("parent_id") is None)
    children = sorted((s for s in case["trace"] if s.get("parent_id") is not None), key=lambda s: s["start_utc"])
    a = payload["assertions"]
    root_attrs = {k: v for k, v in (root.get("attrs") or {}).items() if isinstance(v, (str, int, float, bool))}
    root_attrs.update({"doomsday.replay": True, "doomsday.source_run": SOURCE_RUN, "doomsday.case_id": CASE_ID,
                       "doomsday.recorded_start_utc": root["start_utc"]})
    with tracer.span(root["name"], kind=root["kind"], input=root.get("input"), attrs=root_attrs) as top:
        for s in children:
            attrs = {k: v for k, v in (s.get("attrs") or {}).items() if isinstance(v, (str, int, float, bool))}
            attrs.update({"doomsday.replay": True, "doomsday.recorded_start_utc": s["start_utc"],
                          "doomsday.recorded_duration_ms": s.get("duration_ms", 0)})
            with tracer.span(s["name"], kind=s["kind"], input=s.get("input"), attrs=attrs) as sp:
                if s.get("output") is not None:
                    sp.set_output(s["output"])
        for label in ("rejected", "corrected"):
            check = narrative_check(a[label]["text"])
            with tracer.span(f"verifier.narrative_check.{label}", kind="GUARDRAIL", input=a[label]["text"],
                             attrs={"doomsday.verification_passed": check["passed"]}) as sp:
                sp.set_output(check)
        for label in ("rejected", "corrected"):
            with tracer.span(f"futureagi.{EVAL_NAME}.{label}", kind="EVALUATOR", input=a[label]["text"],
                             attrs={"eval.name": EVAL_NAME, "eval.engine": ENGINE, "eval.model": MODEL}) as sp:
                res = hosted_eval(evaluate, settings, a[label]["text"], payload["verified_claims_context"])
                results[label] = res
                for k in ("score", "passed", "ok"):
                    if isinstance(res.get(k), (int, float, bool)):
                        sp.set_attr(f"eval.{k}", res[k])
                sp.set_output({k: res.get(k) for k in ("ok", "score", "passed", "reason", "error")})
        top.set_output(case["final_note"].get("headline", ""))


def run(approved_by: str) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from src.llm import load_settings
    from src.observability.tracing import init_tracing

    settings = load_settings()
    if not settings.fi_credentials_present:
        raise SystemExit("FI_API_KEY and FI_SECRET_KEY are not both set in .env. Nothing was sent.")
    case = load_source()
    payload = build_payload(case)
    run_id, started = make_run_id("E020"), utc_now_iso()
    tracer = init_tracing(settings)
    status = tracer.status()
    results: dict = {}
    if status.get("future_agi") != "configured":
        flushed, error = None, f"register failed: {status.get('reason')}"
    else:
        from fi.evals import evaluate
        error = None
        try:
            emit_trace(tracer, payload, case, results, evaluate, settings)
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {str(exc)[:300]}"
        flushed = tracer.flush()
    spans = tracer.export()
    trace_ids = sorted({s["otel_trace_id"] for s in spans if s.get("otel_trace_id")})
    out = OUT_ROOT / run_id
    files = [write_json(out / "spans.json", spans),
             write_json(out / "hosted_evaluations.json", results),
             write_json(out / "payload.json", payload)]
    summary = {
        "run_id": run_id, "hosted": status.get("future_agi") == "configured",
        "project": status.get("project"), "session_id": tracer.session_id,
        "trace_id": trace_ids[0] if len(trace_ids) == 1 else (trace_ids or "-"),
        "spans_sent": len(spans) if status.get("future_agi") == "configured" else 0,
        "flush_result": flushed, "error": error,
        "hosted_evaluations": f"{sum(1 for r in results.values() if r.get('ok'))}/{len(results)} returned",
        "evaluations": {k: {x: v.get(x) for x in ("ok", "score", "passed", "eval_id", "engine_reported", "error")}
                        for k, v in results.items()},
        "approved_by": approved_by, "ui_confirmed": False,
        "detail": ("Trace and hosted evaluations sent. Not verified until a named human finds this trace id in the "
                   "Future AGI UI and records it with the confirm command."),
    }
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E020_futureagi_integration", started_at=started,
                         config={"source_run": SOURCE_RUN, "case_id": CASE_ID, "eval_name": EVAL_NAME,
                                 "engine": ENGINE, "model": MODEL, "max_hosted_evals": MAX_HOSTED_EVALS,
                                 "inference": "none"},
                         files=files, extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


def confirm(run: str, by: str, trace_seen: bool, evals_seen: bool, credits_used: str | None = None,
            credits_remaining: str | None = None) -> None:
    if not trace_seen:
        raise SystemExit("Pass --trace-seen only after you have found the trace in the Future AGI UI.")
    src = json.loads((REPO_ROOT / "data/manifests" / f"{run}.json").read_text(encoding="utf-8"))
    if verify_manifest(src):
        raise SystemExit(f"{run} manifest does not verify.")
    s = src["summary"]
    run_id, started = make_run_id("E020"), utc_now_iso()
    summary = dict(s, run_id=run_id, confirms_run=run, ui_confirmed=True, ui_confirmed_by=by,
                   ui_confirmed_at_utc=started, evals_seen_in_ui=evals_seen,
                   credits_used=credits_used, credits_remaining=credits_remaining,
                   detail=f"{by} confirmed trace {s.get('trace_id')} in the Future AGI UI"
                          + (" together with the hosted evaluations." if evals_seen else "."))
    out = OUT_ROOT / run_id
    files = [write_json(out / "confirmation.json", summary)]
    man = build_manifest(run_id=run_id, experiment="E020_futureagi_ui_confirmation", started_at=started,
                         config={"confirms_run": run}, files=files, extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(f"manifest: data/manifests/{run_id}.json")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="prepare", choices=("prepare", "run", "confirm"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    ap.add_argument("--run")
    ap.add_argument("--by")
    ap.add_argument("--trace-seen", action="store_true")
    ap.add_argument("--evals-seen", action="store_true")
    ap.add_argument("--credits-used", help="AI credits consumed by the run, as read from the Future AGI account")
    ap.add_argument("--credits-remaining", help="AI credits remaining afterwards, as read from the account")
    a = ap.parse_args()
    if a.mode == "prepare":
        p = prepare()
        print(json.dumps({"payload": PAYLOAD.relative_to(REPO_ROOT).as_posix(),
                          "rejected": p["assertions"]["rejected"]["recheck"],
                          "corrected": p["assertions"]["corrected"]["recheck"],
                          "spans_planned": 1 + len(p["trace_plan"]["replayed_spans"]) + 4,
                          "hosted_calls_planned": MAX_HOSTED_EVALS, "network": "none"}, indent=1))
    elif a.mode == "run":
        if not (a.confirm_free_tier and a.approved_by):
            raise SystemExit("The hosted run needs --confirm-free-tier and --approved-by NAME. Nothing was sent.")
        run(a.approved_by)
    else:
        if not (a.run and a.by):
            raise SystemExit("confirm needs --run E020-... and --by NAME.")
        confirm(a.run, a.by, a.trace_seen, a.evals_seen, a.credits_used, a.credits_remaining)


if __name__ == "__main__":
    main()
