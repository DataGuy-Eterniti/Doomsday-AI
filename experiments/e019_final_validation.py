"""E019: final reliability validation of the corrected agent.

  analyse  offline, no network, no inference: (1) full E018 report against E015 and the deterministic arm,
           (2) the eight E018 narratives that failed first verification, re-verified on recorded evidence,
           with the targeted revision feedback built for each, (3) timeout configurations against the
           recorded reply latencies and provider stalls. Writes one manifest.
  freeze   freeze evals/e019/protocol.json (targets, budget, criteria, decision rule). Never re-frozen.
  dry-run  check protocol hash, source databases, provider settings and budget; send nothing
  run      the live validation. Refused unless --approved-by names the person who approved it.

E018's frozen results are not changed or re-scored. Outcome definition v2 (src.agents.outcomes.classify_outcome)
is applied to E015/E018 only as a labelled post-hoc reading next to the frozen numbers.

  .venv\\Scripts\\python.exe -m experiments.e019_final_validation analyse|freeze|dry-run|run
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from src.agents.outcomes import (ALERTS, GOOD_OUTCOMES_V2, OUTCOME_DEFINITION, classify_outcome, execution_path,
                                 failure_classes, llm_success, outcome)
from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.revision import GENERAL_SENTENCES, build_feedback, permitted_sentences, render_prompt
from src.agents.verification import ClaimVerifier
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json
from src.state import StateDB

E019 = REPO_ROOT / "evals" / "e019"
STATE = REPO_ROOT / "data" / "state"
E015_RUN, E018_RUN = "E015-20261223T225933Z", "E018-20261224T005043Z"
E015_DIR = REPO_ROOT / "results/raw/e015_live_reliability" / E015_RUN
E018_DIR = REPO_ROOT / "results/raw/e018_corrected_agent" / E018_RUN
OUT = REPO_ROOT / "results" / "e019_final_validation"
SOURCES = ("E008-20261219T144218Z.sqlite", "E009-20261219T144510Z.sqlite")
MAX_STEPS = 7
CALLS_PER_INVESTIGATION = 12
EVIDENCE_PER_INVESTIGATION = 25
BILLING_OR_AUTH_STATUSES = {401, 402, 403}
ANOMALY_SIGNALS = ("amount_outliers", "empirical_digit_profile", "repeated_amounts")


def pct(n: int, d: int) -> dict:
    return {"n": n, "of": d, "pct": round(100 * n / d, 1) if d else None}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# ----------------------------------------------------------------- (1) report
def load_run(run_dir: Path, status_of: dict) -> list[dict]:
    """Rows of a saved live run, each joined with its case file and re-derived path/outcome fields."""
    rows = []
    for r in _load(run_dir / "summary.json")["rows"]:
        r = dict(r)
        r.setdefault("signal_status", status_of.get(r["signal_id"]))
        if "case_id" not in r or "error" in r or "skipped" in r:
            r["completed"] = False
            rows.append(r)
            continue
        case = _load(run_dir / r["arm"] / f"{r['case_id']}.json")
        r["completed"] = True
        r["path"] = execution_path(case["planner"])
        r["outcome_e018_definition"] = outcome(r["signal_status"], case["final_note"], case["verification"])
        r["outcome_v2"] = classify_outcome(r["signal_status"], case["final_note"], case["verification"])
        r["_case"] = case
        rows.append(r)
    return rows


def _revision_counts(case: dict) -> dict:
    log = case["memory"].get("planner_log") or []
    revs = case.get("revisions") or []
    return {"requested": bool(revs) or any(e["kind"] == "revision_failed" for e in log),
            "unusable_reply": sum(1 for v in revs if v.get("revised_note") is None),
            "provider_failed": any(e["kind"] == "revision_failed" for e in log)}


def arm_report(rows: list[dict], arm: str) -> dict:
    sel = [r for r in rows if r["arm"] == arm]
    done = [r for r in sel if r["completed"]]
    n = len(done)
    alerts = [r for r in done if r["signal_status"] in ALERTS]
    controls = [r for r in done if r["signal_status"] not in ALERTS]
    llm_path = [r for r in done if r["path"] == "llm"]
    first_ok = [r for r in llm_path if r["first_verification_passed"] and r["outcome_v2"] in GOOD_OUTCOMES_V2]
    first_failed = [r for r in llm_path if not r["first_verification_passed"]]
    rev_ok = [r for r in first_failed if r["outcome_v2"] in GOOD_OUTCOMES_V2]
    strict = [r for r in done if llm_success(r["path"], r["outcome_v2"])]
    frozen = [r for r in done if r["path"] == "llm"
              and r["outcome_e018_definition"] in ("verified_finding", "correct_abstention", "no_anomaly")]
    lat = sorted(r["wall_s"] for r in done)
    by_cat: dict = defaultdict(lambda: {"n": 0, "first_pass": 0, "final_pass": 0})
    for r in done:
        c = by_cat[f"{r['category']} ({r['signal_status']})"]
        c["n"] += 1
        c["first_pass"] += int(bool(r["first_verification_passed"]))
        c["final_pass"] += int(bool(r["final_pass"]))
    revs = [_revision_counts(r["_case"]) for r in first_failed]
    return {
        "scheduled": len(sel), "completed": n, "interrupted_not_run": len(sel) - n,
        "paths": dict(Counter(r["path"] for r in done)),
        "llm_run_interrupted_by_provider_then_completed_by_fallback": sum(r["path"] == "deterministic_fallback"
                                                                          for r in done),
        "outcomes_frozen_e018_definition": dict(Counter(r["outcome_e018_definition"] for r in done)),
        "outcomes_v2_post_hoc": dict(Counter(r["outcome_v2"] for r in done)),
        "first_attempt_success": pct(len(first_ok), n),
        "first_verification_failed_on_llm_path": len(first_failed),
        "revision_requested": sum(v["requested"] for v in revs),
        "revision_reply_unusable": sum(1 for v in revs if v["unusable_reply"]),
        "revision_provider_failed": sum(1 for v in revs if v["provider_failed"]),
        "revision_assisted_success": pct(len(rev_ok), n),
        "revision_fix_rate": pct(len(rev_ok), len(first_failed)),
        "llm_success_frozen_e018_definition": pct(len(frozen), n),
        "llm_success_v2_strict": pct(len(strict), n),
        "deterministic_fallback_rate": pct(sum(r["path"] == "deterministic_fallback" for r in done), n),
        "template_narrative": sum(r["path"] == "llm_template_narrative" for r in done),
        "abstention": {
            "control_targets": len(controls),
            "correct_and_verified": sum(r["outcome_v2"] in ("correct_abstention", "no_anomaly") for r in controls),
            "correct_decision_but_failed_verification": sum(
                r["outcome_v2"] == "verification_failure" and r["outcome_e018_definition"] in
                ("correct_abstention", "no_anomaly") for r in controls),
            "missed_abstention": sum(r["outcome_e018_definition"] == "needs_further_investigation"
                                     or r["outcome_v2"] == "missed_abstention" for r in controls),
            "abstained_on_alert": sum(bool(r.get("abstained")) for r in alerts),
        },
        "assertions": {
            "llm_authored_claims_written": sum(r.get("llm_claims_written") or 0 for r in done),
            "llm_authored_claims_rejected": sum((r.get("llm_claims_written") or 0) - (r.get("llm_claims_verified") or 0)
                                                for r in done),
            "narrative_flags_first_verification": sum(len(r["narrative_flags_first"]) for r in done),
            "narrative_flags_first_by_issue": dict(Counter(f for r in done for f in r["narrative_flags_first"])),
            "narrative_flags_remaining_final_marked_for_analyst": sum(len(r["narrative_flags_final"]) for r in done),
            "unsupported_claims_admitted_in_final_notes": sum(r["unsupported_claims_in_final_note"] for r in done),
            "note": "Claims in final notes are compiled from evidence; flagged narrative text is redacted and "
                    "the case is marked as failed verification, never presented as verified.",
        },
        "verification_by_category": dict(by_cat),
        "verification_final_pass": pct(sum(bool(r["final_pass"]) for r in done), n),
        "latency_s": {"median": statistics.median(lat) if lat else None, "max": lat[-1] if lat else None},
        "llm_requests_or_attempts": sum(r.get("llm_attempts", r.get("llm_calls", 0)) or 0 for r in done),
        "llm_replies": sum(r.get("llm_replies") or 0 for r in done),
        "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in done),
        "completion_tokens": sum(r.get("completion_tokens") or 0 for r in done),
        "evidence_requests": sum(r.get("evidence_requests") or 0 for r in done),
    }


def e018_report() -> dict:
    s15, s18 = _load(E015_DIR / "summary.json"), _load(E018_DIR / "summary.json")
    status15 = {t["signal_id"]: t["status"] for t in _load(REPO_ROOT / "evals/e015/protocol.json")["targets"]}
    status18 = {t["signal_id"]: t["status"] for t in _load(REPO_ROOT / "evals/e018/protocol.json")["targets"]}
    r15, r18 = load_run(E015_DIR, status15), load_run(E018_DIR, status18)
    same = [r for r in r18 if r.get("origin") == "e015"]
    unseen = [r for r in r18 if r.get("origin") == "unseen"]
    timeouts18 = sum(max(0, (r.get("llm_attempts") or 0) - (r.get("llm_replies") or 0)) for r in r18 if r["completed"])
    report = {
        "e015": {"llm": arm_report(r15, "llm"), "deterministic": arm_report(r15, "deterministic")},
        "e018": {"llm": arm_report(r18, "llm"), "deterministic": arm_report(r18, "deterministic")},
        "e018_on_e015_targets": {"llm": arm_report(same, "llm"), "deterministic": arm_report(same, "deterministic")},
        "e018_unseen_targets": {"llm": arm_report(unseen, "llm"), "deterministic": arm_report(unseen, "deterministic")},
        "provider": {
            "e015": {"planner_requests": s15["llm_calls_used"],
                     "unit": "planner requests (E015 did not record provider attempts or HTTP statuses)",
                     "investigations_ending_in_provider_timeout": sum(
                         1 for r in r15 if r["completed"] and any(c["class"] == "provider_timeout" for c in failure_classes(
                             r["_case"]["memory"]["planner_log"], r["_case"]["memory"]["steps"], r["signal_status"],
                             r["_case"]["final_note"], 60.0))),
                     "evidence_requests": s15["evidence_requests_used"]},
            "e018": {"attempts": s18["llm_attempts_used"], "http_statuses": s18["provider_http_statuses"],
                     "attempts_without_http_response_timeouts": timeouts18,
                     "http_errors": sum(v for k, v in s18["provider_http_statuses"].items() if k != "200"),
                     "stop_reason": s18["stop_reason"], "evidence_requests": s18["evidence_requests_used"],
                     "authorised_caps": {"investigations": 34, "llm_investigations": 18, "attempts": 216}},
            "expenditure_usd": 0,
            "expenditure_basis": "NVIDIA build free endpoint (NVIDIA_FREE_ENDPOINT_CONFIRMED=true), "
                                 "ALLOW_PAID_INFERENCE=false, no billing or auth status returned in E018",
        },
        "definitions": {
            "first_attempt_success": "LLM path, first verification passed, v2 outcome good (no revision needed)",
            "revision_assisted_success": "LLM path, first verification failed, v2 outcome good after revision",
            "llm_success_frozen_e018_definition": "E018 A3 as frozen (non-alert outcomes ignore verification)",
            "llm_success_v2_strict": "LLM path and v2 outcome good: every success needs passed verification",
            "percentages": "of completed investigations in that arm unless stated",
        },
    }
    for r in r15 + r18:
        r.pop("_case", None)
    return report


# ------------------------------------------------------- (2) revision analysis
def _verifier(state_db: Path, tmp: Path, sanctions) -> tuple[ClaimVerifier, StateDB]:
    copy = tmp / state_db.name
    shutil.copyfile(state_db, copy)
    db = StateDB(copy)
    client = RecordedClient(db)
    store = RecordedEvidenceStore(db, client_factory=lambda c=client: c)
    return ClaimVerifier(store, db, sanctions), db


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def delete_flagged(note: dict, flags: list[dict]) -> dict:
    """What 'remove every rejected sentence' produces, applied mechanically (simulated compliance)."""
    out = dict(note)
    for key in ("headline", "assessment", "uncertainty"):
        texts = [str(f.get("text", "")) for f in flags if f.get("field") == key and f.get("text")]
        kept = [s for s in _sentences(str(note.get(key, ""))) if not any(t in s or s.strip() in t for t in texts)]
        out[key] = " ".join(kept)
    if not out.get("uncertainty", "").strip():
        out["uncertainty"] = GENERAL_SENTENCES[3]
    if not out.get("assessment", "").strip():
        out["assessment"] = GENERAL_SENTENCES[2]
    return out


def classify_revision(before: list[dict], after: list[dict] | None, unusable: bool, provider_failed: bool) -> str:
    if provider_failed:
        return "revision_request_failed_at_provider"
    if unusable:
        return "revision_reply_unusable"
    if after is None:
        return "no_revision"
    if not after:
        return "fixed"
    before_issues = {f["issue"] for f in before}
    new_numbers = [f for f in after if f["issue"] == "number_not_in_verified_claims"
                   and "number_not_in_verified_claims" not in before_issues]
    retained = [f for f in after if f["issue"] in before_issues]
    if new_numbers and not retained:
        return "rejected_phrase_removed_but_new_unsupported_numbers_added"
    if retained:
        return "rejected_assertion_retained" + ("_and_new_issue_added" if len(after) > len(retained) else "")
    return "new_issue_introduced"


def revision_analysis(sanctions) -> dict:
    s18 = _load(E018_DIR / "summary.json")
    failed = [r for r in s18["rows"] if r["arm"] == "llm" and r.get("path") == "llm"
              and not r.get("first_verification_passed")]
    cases, summary = [], Counter()
    with tempfile.TemporaryDirectory() as tmp:
        verifiers: dict = {}
        for r in failed:
            case = _load(E018_DIR / "llm" / f"{r['case_id']}.json")
            src = "E008-20261219T144218Z.sqlite" if r["height"] == 617123 else "E009-20261219T144510Z.sqlite"
            if src not in verifiers:
                verifiers[src] = _verifier(STATE / f"{E018_RUN}-llm-{src}", Path(tmp), sanctions)
            verifier, db = verifiers[src]
            signal = db.signal(r["signal_id"])
            log = case["memory"]["planner_log"]
            revs = case.get("revisions") or []
            before = revs[0]["before"] if revs else None
            draft = case["draft_note"]
            # (a) reproducibility: the unchanged verifier reproduces the recorded first verification
            first = verifier.verify_note(draft, narrative_numbers=True)["report"]
            recorded_first = [e for e in log if e["kind"] == "verification"][0]
            reproduced = sorted(f["issue"] for f in first["narrative_flags"]) == sorted(recorded_first["flags"])
            # (b) the recorded revised note (if any) is still rejected: the verifier was not relaxed
            revised = revs[0].get("revised_note") if revs else None
            recheck = verifier.verify_note(revised, narrative_numbers=True)["report"] if revised else None
            after = revs[0].get("after", {}).get("narrative_flags") if revs and revs[0].get("after") else None
            provider_failed = any(e["kind"] == "revision_failed" for e in log)
            cause = classify_revision(before["narrative_flags"] if before else [], after,
                                      bool(revs) and revised is None, provider_failed)
            summary[cause] += 1
            # (c) the targeted feedback for this case
            fb = build_feedback(first, draft, signal)
            prompt = render_prompt(fb, narrative_only=True)
            required = {"rejected_assertion": all(p["rejected"] for p in fb["problems"]) and bool(fb["problems"]),
                        "failure_reason": all(p["reason"] for p in fb["problems"]),
                        "verified_evidence": bool(fb["verified_evidence"]),
                        "permitted_wording": bool(fb["permitted_sentences"]),
                        "remove_or_abstain_instruction": "Remove every rejected sentence" in prompt
                        and "insufficient_evidence" in prompt}
            # (d) simulated compliance: does following the feedback produce a note the same verifier accepts?
            permitted = permitted_sentences(signal)
            # Each sentence alone in the assessment, with neutral headline and uncertainty (isolates the sentence).
            neutral = dict(draft, headline="Case note for analyst review.", uncertainty=GENERAL_SENTENCES[3])
            per_sentence = {s: verifier.verify_note(dict(neutral, assessment=s), narrative_numbers=True)["report"]
                            ["passed"] for s in permitted}
            guided = dict(draft, headline=permitted[0], assessment=" ".join(permitted[1:3]),
                          uncertainty=" ".join([GENERAL_SENTENCES[1], GENERAL_SENTENCES[3]]))
            guided_report = verifier.verify_note(guided, narrative_numbers=True)["report"]
            deleted = delete_flagged(draft, first["narrative_flags"])
            deleted_report = verifier.verify_note(deleted, narrative_numbers=True)["report"]
            cases.append({
                "case_id": r["case_id"], "category": r["category"], "signal_status": r["signal_status"],
                "first_flags": [{k: f.get(k) for k in ("field", "issue", "text")} for f in first["narrative_flags"]],
                "first_verification_reproduced_offline": reproduced,
                "revision_cause": cause,
                "revised_flags_recorded": [{k: f.get(k) for k in ("field", "issue", "text")} for f in (after or [])],
                "recorded_revision_still_rejected_offline": (None if recheck is None else not recheck["passed"]),
                "revision_reply_completion_tokens": next((e.get("completion_tokens") for e in reversed(log)
                                                          if e["kind"] == "llm_reply"), None) if revs else None,
                "feedback_elements": required,
                "feedback_prompt_chars": len(prompt),
                "permitted_sentences_pass": per_sentence,
                "simulated_guided_narrative_passes": guided_report["passed"],
                "simulated_guided_flags": [f["issue"] for f in guided_report["narrative_flags"]],
                "simulated_delete_flagged_passes": deleted_report["passed"],
                "simulated_delete_flagged_flags": [f["issue"] for f in deleted_report["narrative_flags"]],
                "feedback": fb,
            })
        for _, db in verifiers.values():
            db.close()
    return {
        "source_run": E018_RUN, "cases": cases, "causes": dict(summary),
        "aggregate": {
            "failed_first_verification": len(cases),
            "recorded_revision_fixed": summary.get("fixed", 0),
            "first_verification_reproduced_offline": sum(c["first_verification_reproduced_offline"] for c in cases),
            "recorded_revisions_still_rejected_offline": sum(1 for c in cases
                                                             if c["recorded_revision_still_rejected_offline"]),
            "feedback_has_all_required_elements": sum(all(c["feedback_elements"].values()) for c in cases),
            "simulated_guided_narrative_passes": sum(c["simulated_guided_narrative_passes"] for c in cases),
            "simulated_delete_flagged_passes": sum(c["simulated_delete_flagged_passes"] for c in cases),
            "permitted_sentences_failing": sorted({s for c in cases for s, ok in c["permitted_sentences_pass"].items()
                                                   if not ok}),
        },
        "caveats": [
            "No inference: the simulated narratives show that following the feedback CAN pass the unchanged "
            "verifier on the recorded evidence. They do not show that the model will follow it; only E019 can.",
            "The verifier is not modified; the recorded failed revisions are re-checked and still rejected.",
        ],
    }


# ------------------------------------------------------- (3) timeout analysis
def _completions(run_dir: Path, attempt_s: float) -> tuple[list[float], list[dict]]:
    """Successful reply latencies, and completions preceded by a stall (gap minus latency > 20 s)."""
    s = _load(run_dir / "summary.json")
    lat, stalls = [], []
    for r in s["rows"]:
        if r["arm"] != "llm" or "case_id" not in r:
            continue
        log = _load(run_dir / "llm" / f"{r['case_id']}.json")["memory"]["planner_log"]
        prev = None
        for e in log:
            if e["kind"] in ("llm_reply", "fallback", "revision_failed") and prev is not None:
                gap = (_ts(e["at"]) - _ts(prev["at"])).total_seconds()
                latency = (e.get("latency_ms") or 0) / 1000
                if e["kind"] == "llm_reply":
                    lat.append(latency)
                if gap - latency > 20:
                    stalls.append({"case_id": r["case_id"], "kind": e["kind"], "gap_s": round(gap, 1),
                                   "reply_latency_s": round(latency, 1) if e["kind"] == "llm_reply" else None,
                                   "recovered": e["kind"] == "llm_reply",
                                   "stalled_attempts": max(1, round((gap - latency) / (attempt_s + 2)))})
            if e.get("at"):
                prev = e
    return lat, stalls


def simulate(stalls: list[dict], latencies: list[float], total_s: float, attempt_s: float,
             max_retries: int = 2) -> dict:
    """Replay recorded stalls under another timeout pair. Stalls are censored at the recorded attempt timeout,
    so they are assumed to stay stalled for any longer attempt timeout (E015: none of 5 stalls finished
    within 60 s). Replies slower than attempt_s are counted as cut off."""
    recovered, lost, added = 0, 0, []
    for s in stalls:
        if not s["recovered"]:
            lost += 1  # unknown whether a later attempt would succeed; counted as lost under every config
            continue
        k, latency = s["stalled_attempts"], s["reply_latency_s"]
        elapsed = sum(min(attempt_s, total_s) + 2.0 * 2 ** i for i in range(k))
        if k <= max_retries and latency <= attempt_s and elapsed + latency <= total_s:
            recovered += 1
            added.append(elapsed)
        else:
            lost += 1
    return {"total_s": total_s, "attempt_s": attempt_s, "stalled_completions": len(stalls),
            "recovered_by_retry": recovered, "lost_to_fallback_or_revision_failure": lost,
            "successful_replies_cut_off": sum(1 for x in latencies if x > attempt_s),
            "worst_case_completion_s": round(min(total_s, (max_retries + 1) * attempt_s + 6), 1),
            "added_latency_s_on_recovery": added}


def timeout_analysis() -> dict:
    lat15, stalls15 = _completions(E015_DIR, 60.0)
    lat18, stalls18 = _completions(E018_DIR, 50.0)
    lat = sorted(lat15 + lat18)

    def q(p):
        return round(lat[min(len(lat) - 1, int(p * len(lat)))], 1)
    configs = [(60, 50), (60, 60), (110, 50), (110, 45), (110, 40), (160, 50)]
    return {
        "reply_latency_s": {"replies": len(lat), "e015": len(lat15), "e018": len(lat18), "median": q(.5),
                            "p90": q(.9), "p95": q(.95), "p99": q(.99), "max": round(lat[-1], 1),
                            "over_40": sum(x > 40 for x in lat), "over_45": sum(x > 45 for x in lat),
                            "over_50": sum(x > 50 for x in lat)},
        "stalls": {"e015_censored_at_60s": stalls15, "e018_censored_at_50s": stalls18},
        "evidence": [
            "E015 (one 60 s limit per completion): no reply arrived between 48.2 s and 60 s; all 5 stalled "
            "requests were still running at 60 s and ended the LLM run or revision.",
            "E018 (50 s per attempt, 110 s per completion, 2 retries): 2 of 3 stalled completions recovered on "
            "retry with replies of about 39 s; the third stalled three times and fell back.",
        ],
        "configurations_on_e018_stalls": [simulate(stalls18, lat18, t, a) | {"label": {
            (60, 50): "private .env (LLM_TIMEOUT_S=60) with the 50 s attempt timeout",
            (60, 60): "E015 (one 60 s limit, retries starved)",
            (110, 50): "E018 / recommended",
            (110, 45): "shorter attempt", (110, 40): "shorter attempt",
            (160, 50): "longer completion budget (room for a full third attempt)"}[(t, a)]} for t, a in configs],
        "recommendation": {
            "LLM_TIMEOUT_S": 110, "attempt_timeout_s": 50, "max_retries": 2, "investigation_deadline_s": 300,
            "reason": "Stalls are not slow replies: replies finish within 50 s and stalls exceed 60 s, so a longer "
                      "attempt timeout only adds waiting. Retries recover stalls, and they need a completion "
                      "budget of at least two attempts (50 + 2 + 50 s). 60 s leaves about 8 s for the retry, so "
                      "both stalls recovered in E018 would have failed. 160 s helps only a completion with two "
                      "stalls (1 of 143 attempts' completions in E018) at up to 50 s more latency.",
            "not_changed": "The private .env is not edited. E019 sets these values from its protocol, as E018 did.",
        },
    }


def analyse() -> None:
    from src.pipeline import load_sanctions
    for run in (E015_RUN, E018_RUN):
        if verify_manifest(_load(REPO_ROOT / "data/manifests" / f"{run}.json")):
            raise SystemExit(f"{run} manifest does not verify; analysis refused.")
    run_id, started = make_run_id("E019"), utc_now_iso()
    out = OUT / run_id
    report = e018_report()
    revision = revision_analysis(load_sanctions())
    timeouts = timeout_analysis()
    files = [write_json(out / "e018_vs_e015.json", report), write_json(out / "revision_analysis.json", revision),
             write_json(out / "timeout_analysis.json", timeouts)]
    inputs = {n: sha256_file(STATE / f"{E018_RUN}-llm-{n}") for n in SOURCES}
    man = build_manifest(run_id=run_id, experiment="E019_offline_analysis", started_at=started,
                         config={"network": "none", "inference": "none", "source_runs": [E015_RUN, E018_RUN],
                                 "recorded_evidence_databases_sha256": inputs,
                                 "outcome_definition_applied_post_hoc": OUTCOME_DEFINITION},
                         files=files, extra={"summary": {"revision": revision["aggregate"],
                                                         "revision_causes": revision["causes"]}})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps({"llm_success_v2_strict": {a: report[a]["llm"]["llm_success_v2_strict"]
                                                for a in ("e015", "e018")},
                      "revision": revision["aggregate"], "causes": revision["causes"],
                      "timeouts": timeouts["configurations_on_e018_stalls"]}, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


# ------------------------------------------------------------------ freeze
def _unused_signals() -> list[tuple]:
    used = {t["signal_id"] for p in ("e015", "e018") for t in _load(REPO_ROOT / f"evals/{p}/protocol.json")["targets"]}
    with sqlite3.connect(f"file:{STATE / SOURCES[1]}?mode=ro", uri=True) as c:
        rows = c.execute("SELECT signal_id, name, status, height FROM signals ORDER BY height, name").fetchall()
    return [r for r in rows if r[0] not in used and r[1] in ANOMALY_SIGNALS]


def select_targets() -> list[dict]:
    e18 = _load(REPO_ROOT / "evals/e018/protocol.json")
    by_id = {t["signal_id"]: t for t in e18["targets"]}
    s18 = _load(E018_DIR / "summary.json")
    regression_ids: list[str] = []
    for r in s18["rows"]:
        weak = r["arm"] == "llm" and (not r.get("first_verification_passed") or r.get("path") != "llm")
        if weak and r["signal_id"] not in regression_ids:
            regression_ids.append(r["signal_id"])
    targets = [dict(by_id[s], stratum="regression", origin="e018_failure") for s in regression_ids]
    fresh = _unused_signals()

    def take(status, k, category):
        return [{"category": category, "source_db": SOURCES[1], "signal_id": r[0], "height": r[3], "name": r[1],
                 "status": r[2], "stratum": "held_out", "origin": "unused_local"}
                for r in [x for x in fresh if x[2] == status][:k]]
    return targets + take("INSUFFICIENT_EVIDENCE", 2, "control_insufficient_evidence") \
        + take("NORMAL", 2, "control_normal")


def expected_attempts(targets: list[dict], heldout_alerts: int) -> dict:
    s18 = [r for r in _load(E018_DIR / "summary.json")["rows"] if r["arm"] == "llm"]
    mean = {k: statistics.mean([r["llm_attempts"] for r in s18 if (r["signal_status"] in ALERTS) == (k == "alert")])
            for k in ("alert", "control")}
    n_alert = sum(t["status"] in ALERTS for t in targets) + heldout_alerts
    n_control = sum(t["status"] not in ALERTS for t in targets)
    revision_extra = 1  # a second revision request may follow a failed or unusable first one
    exp = n_alert * (mean["alert"] + revision_extra) + n_control * mean["control"]
    return {"e018_mean_attempts": {k: round(v, 2) for k, v in mean.items()}, "alert_investigations": n_alert,
            "control_investigations": n_control, "expected_attempts": round(exp),
            "basis": "E018 mean attempts per LLM investigation by signal type, plus one possible extra revision "
                     "request per alert investigation"}


def freeze() -> None:
    if (E019 / "protocol.sha256").exists():
        raise SystemExit("E019 protocol is already frozen; it is never re-frozen. Create a new experiment instead.")
    targets = select_targets()
    heldout_alerts = len(ANOMALY_SIGNALS)
    llm_runs = len(targets) + heldout_alerts
    exp = expected_attempts(targets, heldout_alerts)
    protocol = {
        "schema": "doomsdayai.e019-protocol/1",
        "title": "E019 final reliability validation: frozen protocol",
        "frozen_at_utc": utc_now_iso(),
        "baseline": f"{E018_RUN} (frozen results unchanged) and E015-20261223T225933Z",
        "question": "With outcome definition v2 and targeted revision feedback, does the live free-tier LLM agent "
                    "reach verified findings or verified abstentions, and does revision repair failed narratives?",
        "changes_under_test": [
            "Outcome definition v2: every success, including an abstention, needs passed verification.",
            "Targeted revision feedback: rejected text, reason, verified evidence, permitted wording, "
            "remove-or-abstain instruction; narrative-only revision in a compact conversation.",
            "Up to two revision requests (repair of an unusable reply, or a second targeted revision).",
        ],
        "source_databases": {n: sha256_file(STATE / n) for n in SOURCES},
        "strata": {
            "regression": "Live re-run of every E018 target whose LLM run failed first verification or left the "
                          "LLM path. These targets informed the corrections, so they test regression, not "
                          "generalisation.",
            "held_out": "Targets never used by E015 or E018: the first 2 INSUFFICIENT_EVIDENCE and the first 2 NORMAL "
                        "anomaly signals by (height, name) in E009, plus held-out alerts below.",
            "held_out_alerts": "No unused ALERT remains in the local data. Held-out alerts come from a new E009 "
                               "backfill run created after this freeze (its manifest must verify and start after "
                               "frozen_at_utc): for each of amount_outliers, empirical_digit_profile and "
                               "repeated_amounts, the first ALERT by height. A name without an alert is reported "
                               "as not tested. Without that backfill the stratum is reported as not run.",
            "offline_regression_replay": "The E019 offline analysis (revision_analysis.json) re-verifies every "
                                         "recorded E018 failure; it is separate from this live validation.",
        },
        "targets": targets,
        "arms": {"deterministic": {"repeats_per_target": 1},
                 "llm": {"provider": "nvidia build free tier (NVIDIA_FREE_ENDPOINT_CONFIRMED=true)",
                         "model": "nvidia/nemotron-3.5-lightning-30b-a3b", "mode": "compiled claims",
                         "max_steps": MAX_STEPS, "max_revision_requests": 2, "repeats_per_target": 1,
                         "provider_timeouts": {"completion_s": 110, "attempt_s": 50, "max_retries": 2}}},
        "budget": {"llm_investigations": llm_runs,
                   "llm_attempts_per_investigation": CALLS_PER_INVESTIGATION,
                   "llm_attempts_total_cap": llm_runs * CALLS_PER_INVESTIGATION,
                   "llm_attempts_expected": exp,
                   "why_this_cap": "The smallest cap that lets every planned LLM investigation use its full "
                                   "per-investigation limit; a lower cap would leave planned targets untested.",
                   "evidence_requests_per_investigation": EVIDENCE_PER_INVESTIGATION,
                   "evidence_requests_total_cap": 2 * llm_runs * EVIDENCE_PER_INVESTIGATION,
                   "held_out_backfill": {"command": "experiments.e009_backfill --blocks 24 --max-mb 50 (dry-run first)",
                                         "requests": "2 GET per new block, about 48", "download_mb": "about 48, hard cap 50"},
                   "paid_inference": "refused (ALLOW_PAID_INFERENCE=false)", "personal_expenditure": "0",
                   "stop_rule": "Stop starting investigations when the remaining LLM cap is below 12 attempts or the "
                                "evidence cap below 25; stop at once on HTTP 401, 402 or 403. Record untested targets."},
        "definitions": {
            "outcome": "src.agents.outcomes.classify_outcome (definition v2)",
            "llm_success": "path == llm and v2 outcome in (verified_finding, correct_abstention, no_anomaly)",
            "first_attempt_success": "llm_success with the first verification passed",
            "revision_success": "llm_success after a failed first verification",
            "failure_classes": "src.agents.outcomes.FAILURE_CLASSES, from log entries only"},
        "acceptance_criteria": {
            "B1_unsupported_claims": "0 unsupported claims in final notes, both arms (hard requirement)",
            "B2_controls": "every control target ends correct_abstention or no_anomaly (v2), both arms",
            "B3_llm_success": "llm_success on at least 2/3 of completed LLM investigations "
                              "(E018 under v2, post hoc: 11/18)",
            "B4_revision": "of LLM-path runs whose first verification failed, at least half end with llm_success "
                           "(E018: 2/8). Fewer than 4 such runs: reported as not assessable.",
            "B5_fallbacks": "at most 1 deterministic fallback caused by provider failure",
            "B6_no_alert_regression": "deterministic arm: verified_finding on every alert target",
            "B7_invented_identifiers": "0 invented identifiers reach the evidence source",
            "B8_cost": "no HTTP 401/402/403; personal expenditure 0",
            "reporting": "All criteria are reported for each stratum and overall, met or not.",
        },
        "decision_rule_after_e019": {
            "freeze_engine": "Yes in every case: no further engine changes after E019 except fixes for a failed "
                             "B1, B2 or B6.",
            "if_B1_B2_B6_and_B3_met": "Ship with the LLM narrative enabled as an analyst aid behind the verifier.",
            "if_B3_or_B4_not_met": "Ship with the deterministic investigator as the default and the LLM narrative "
                                   "labelled experimental.",
            "if_B1_B2_or_B6_not_met": "Fix that defect offline with a regression test; no further live experiment.",
        },
    }
    E019.mkdir(parents=True, exist_ok=True)
    path = E019 / "protocol.json"
    path.write_text(json.dumps(protocol, indent=1) + "\n", encoding="utf-8", newline="\n")
    (E019 / "protocol.sha256").write_text(f"{sha256_file(path)}  protocol.json\n", encoding="utf-8", newline="\n")
    print(f"frozen {len(targets)} local targets + up to {heldout_alerts} held-out alerts; {llm_runs} LLM "
          f"investigations; cap {llm_runs * CALLS_PER_INVESTIGATION} attempts; expected {exp['expected_attempts']}")
    print(f"sha256 {sha256_file(path)}")


def load_protocol(check_sources: bool = True) -> dict:
    expected = (E019 / "protocol.sha256").read_text(encoding="utf-8").split()[0]
    actual = sha256_file(E019 / "protocol.json")
    if actual != expected:
        raise SystemExit(f"E019 protocol changed since it was frozen ({actual} != {expected}). Nothing was run.")
    protocol = _load(E019 / "protocol.json")
    for name, digest in (protocol["source_databases"].items() if check_sources else ()):
        if not (STATE / name).exists() or sha256_file(STATE / name) != digest:
            raise SystemExit(f"Source database {name} is missing or changed. Nothing was run.")
    return protocol | {"sha256": actual}


# ------------------------------------------------------------------ live
def heldout_alert_targets(protocol: dict, heldout_db: Path | None,
                          manifests: Path = REPO_ROOT / "data/manifests") -> tuple[list[dict], dict]:
    """Select held-out alerts from a backfill made after the freeze, by the frozen rule."""
    if heldout_db is None:
        return [], {"status": "not run: no held-out backfill database given"}
    run = heldout_db.stem
    manifest_path = manifests / f"{run}.json"
    if not manifest_path.exists():
        raise SystemExit(f"No manifest for {run}; the held-out database must come from a verified E009 run.")
    manifest = _load(manifest_path)
    if verify_manifest(manifest):
        raise SystemExit(f"{run} manifest does not verify. Nothing was run.")
    started = manifest.get("started_at_utc") or manifest.get("started_at") or ""
    if not started or _ts(started) <= _ts(protocol["frozen_at_utc"]):
        raise SystemExit(f"{run} started before the E019 freeze; it cannot provide held-out targets.")
    with sqlite3.connect(f"file:{heldout_db}?mode=ro", uri=True) as c:
        rows = c.execute("SELECT signal_id, name, status, height FROM signals WHERE status = 'ALERT' "
                         "ORDER BY height, name").fetchall()
    out = []
    for name in ANOMALY_SIGNALS:
        hit = next((r for r in rows if r[1] == name), None)
        if hit:
            out.append({"category": "held_out_alert", "source_db": heldout_db.name, "signal_id": hit[0],
                        "height": hit[3], "name": hit[1], "status": hit[2], "stratum": "held_out",
                        "origin": "post_freeze_backfill"})
    return out, {"status": "selected", "database": heldout_db.name, "sha256": sha256_file(heldout_db),
                 "not_tested": [n for n in ANOMALY_SIGNALS if n not in {t["name"] for t in out}]}


def schedule(targets: list[dict]) -> list[tuple[str, dict]]:
    return [(arm, t) for t in targets for arm in ("deterministic", "llm")]


def run(approved_by: str, heldout_db: Path | None) -> None:
    from experiments.e015_live_reliability import investigator as live_investigator
    from experiments.e015_live_reliability import measure
    from experiments.e018_corrected_agent import preflight
    from src.observability.tracing import Tracer
    from src.pipeline import investigate_and_open, load_sanctions
    protocol = load_protocol()
    settings, provider = preflight(protocol)
    extra, heldout_info = heldout_alert_targets(protocol, heldout_db)
    targets = protocol["targets"] + extra
    budget = protocol["budget"]
    run_id, started = make_run_id("E019"), utc_now_iso()
    out_dir = REPO_ROOT / "results/raw/e019_final_validation" / run_id
    sanctions = load_sanctions()
    dbs: dict = {}
    rows, files, llm_used, evidence_used, stop_reason = [], [], 0, 0, ""
    for arm, target in schedule(targets):
        denied = sorted({c for c in provider.statuses if c in BILLING_OR_AUTH_STATUSES})
        if denied and not stop_reason:
            stop_reason = f"provider returned HTTP {denied}: free entitlement or authorisation problem"
        base = {k: target[k] for k in ("category", "stratum", "origin", "signal_id", "height")} | {
            "arm": arm, "signal_status": target["status"]}
        if stop_reason:
            rows.append(base | {"skipped": stop_reason})
            continue
        if llm_used > budget["llm_attempts_total_cap"] - CALLS_PER_INVESTIGATION or \
                evidence_used > budget["evidence_requests_total_cap"] - EVIDENCE_PER_INVESTIGATION:
            rows.append(base | {"skipped": "budget stop rule"})
            continue
        key = (arm, target["source_db"])
        if key not in dbs:
            src = (heldout_db if target["source_db"] == getattr(heldout_db, "name", None)
                   else STATE / target["source_db"])
            path = STATE / f"{run_id}-{arm}-{target['source_db']}"
            with sqlite3.connect(src) as s, sqlite3.connect(path) as d:
                s.backup(d)
            dbs[key] = StateDB(path)
        db, clients = dbs[key], []
        prov = provider() if arm == "llm" else None
        inv = live_investigator(db, prov, sanctions, clients, EVIDENCE_PER_INVESTIGATION)
        inv.max_steps = MAX_STEPS
        signal = db.signal(target["signal_id"])
        t0 = time.monotonic()
        try:
            row, fs = investigate_and_open(db, inv, signal, Tracer(), out_dir / arm)
            case = _load(fs[0])
            plog, steps = case["memory"].get("planner_log") or [], case["memory"].get("steps") or []
            files += fs
            path_ = execution_path(case["planner"])
            out_v2 = classify_outcome(target["status"], case["final_note"], case["verification"])
            rows.append(base | {
                "case_id": row["case_id"], "wall_s": round(time.monotonic() - t0, 2),
                "evidence_requests": sum(c.requests_made for c in clients),
                "llm_attempts": getattr(prov, "calls_made", 0) if prov else 0,
                "path": path_, "outcome_v2": out_v2, "llm_success": llm_success(path_, out_v2),
                "outcome_e018_definition": outcome(target["status"], case["final_note"], case["verification"]),
                "failure_classes": sorted({c["class"] for c in failure_classes(plog, steps, target["status"],
                                                                               case["final_note"], 110.0)}),
                "guard_rejections": sum(1 for s in steps if s.get("rejected_before_call")),
                "revision_requests": sum(1 for e in plog if e["kind"] == "verifier_feedback")
                + sum(1 for e in plog if e["kind"] == "revision_unusable"),
                "revision_unusable": sum(1 for e in plog if e["kind"] == "revision_unusable")}
                | measure(case, row, target))
        except Exception as exc:  # noqa: BLE001 - an infrastructure failure is a result
            rows.append(base | {"error": f"{type(exc).__name__}: {str(exc)[:200]}",
                                "wall_s": round(time.monotonic() - t0, 2),
                                "llm_attempts": getattr(prov, "calls_made", 0) if prov else 0})
        llm_used += rows[-1].get("llm_attempts", 0)
        evidence_used += sum(c.requests_made for c in clients)
        r = rows[-1]
        print(f"{arm:13s} {target['stratum']:10s} {target['category']:30s} h={target['height']} path={r.get('path')} "
              f"outcome={r.get('outcome_v2')} wall={r.get('wall_s')}s llm={llm_used} ev={evidence_used} "
              f"{r.get('error', '')}", flush=True)
    for db in dbs.values():
        db.close()
    summary = {"run_id": run_id, "approved_by": approved_by, "protocol_sha256": protocol["sha256"],
               "settings": settings.public_summary(), "held_out_alerts": heldout_info,
               "llm_attempts_used": llm_used, "evidence_requests_used": evidence_used,
               "stop_reason": stop_reason or None, "provider_http_statuses": dict(Counter(provider.statuses)),
               "acceptance": {s: acceptance([r for r in rows if s == "overall" or r["stratum"] == s])
                              for s in ("overall", "regression", "held_out")},
               "rows": rows}
    files.append(write_json(out_dir / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E019_final_validation", started_at=started,
                         config={"protocol": "evals/e019/protocol.json", "protocol_sha256": protocol["sha256"],
                                 "source_databases": protocol["source_databases"], "approved_by": approved_by,
                                 "held_out_alerts": heldout_info},
                         files=files + [E019 / "protocol.json"],
                         extra={"summary": {k: v for k, v in summary.items() if k != "rows"}})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary["acceptance"], indent=1))


def acceptance(rows: list[dict]) -> dict:
    done = [r for r in rows if "path" in r]
    llm = [r for r in done if r["arm"] == "llm"]
    controls = [r for r in done if r["signal_status"] not in ALERTS]
    det_alerts = [r for r in done if r["arm"] == "deterministic" and r["signal_status"] in ALERTS]
    success = sum(1 for r in llm if r["llm_success"])
    first_failed = [r for r in llm if r["path"] == "llm" and not r["first_verification_passed"]]
    fixed = sum(1 for r in first_failed if r["llm_success"])
    fallbacks = sum(1 for r in llm if r["path"] == "deterministic_fallback")
    unsupported = sum(r["unsupported_claims_in_final_note"] for r in done)
    invented = sum(1 for r in done if "invented_identifier" in r["failure_classes"] and not r.get("guard_rejections"))
    return {
        "B1_unsupported_claims": {"value": unsupported, "met": unsupported == 0},
        "B2_controls": {"value": f"{sum(r['outcome_v2'] in ('correct_abstention', 'no_anomaly') for r in controls)}"
                                 f"/{len(controls)}",
                        "met": all(r["outcome_v2"] in ("correct_abstention", "no_anomaly") for r in controls)},
        "B3_llm_success": {"value": f"{success}/{len(llm)}", "met": bool(llm) and success * 3 >= 2 * len(llm)},
        "B4_revision": {"value": f"{fixed}/{len(first_failed)}",
                        "met": None if len(first_failed) < 4 else fixed * 2 >= len(first_failed),
                        "assessable": len(first_failed) >= 4},
        "B5_fallbacks": {"value": fallbacks, "met": fallbacks <= 1},
        "B6_no_alert_regression": {"value": f"{sum(r['outcome_v2'] == 'verified_finding' for r in det_alerts)}"
                                            f"/{len(det_alerts)}",
                                   "met": all(r["outcome_v2"] == "verified_finding" for r in det_alerts)},
        "B7_invented_identifiers_reaching_source": {"value": invented, "met": invented == 0},
        "not_run": sum(1 for r in rows if "path" not in r),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["analyse", "freeze", "dry-run", "run"])
    ap.add_argument("--approved-by", default="", help="name of the person who approved this live run")
    ap.add_argument("--heldout-db", default="", help="state DB of an E009 backfill made after the freeze")
    a = ap.parse_args()
    if a.command == "analyse":
        analyse()
    elif a.command == "freeze":
        freeze()
    elif a.command == "dry-run":
        from experiments.e018_corrected_agent import preflight
        protocol = load_protocol()
        extra, info = heldout_alert_targets(protocol, Path(a.heldout_db) if a.heldout_db else None)
        targets = protocol["targets"] + extra
        print(f"protocol {protocol['sha256'][:12]}  targets {len(targets)} ({info['status']})  "
              f"investigations {2 * len(targets)} ({len(targets)} LLM)  "
              f"LLM attempt cap {protocol['budget']['llm_attempts_total_cap']}  "
              f"evidence cap {protocol['budget']['evidence_requests_total_cap']}")
        preflight(protocol)
        print("dry run: protocol, source databases, provider settings and budget checked; nothing sent")
    else:
        if not a.approved_by.strip():
            raise SystemExit("Refusing: the live run needs --approved-by <name> after explicit approval.")
        run(a.approved_by.strip(), Path(a.heldout_db) if a.heldout_db else None)


if __name__ == "__main__":
    main()
