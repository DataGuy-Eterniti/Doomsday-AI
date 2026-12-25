"""E027: observable workflow metrics from the recorded case exports ($0, offline, no network).

Measures only what the stored records show for each case the agent opened:
* recorded investigation span: first to last timestamp in the case's planner log and tool steps
  (the agent's own work; it excludes the human review, which has not happened: every case is pending);
* tool calls made, evidence items stored, model calls recorded;
* claims written, deterministically verified and removed, and narrative flags raised;
* whether a human decision is still required (always: no case is approved or dismissed by the system).

It does NOT measure or estimate how long a human analyst takes, money saved, losses prevented or
production detection accuracy. No such numbers exist in this project. See docs/business_value.md.
Inputs are the committed demo-site case exports; their SHA-256 values are recorded in the manifest.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime
from pathlib import Path

from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json

CASES = REPO_ROOT / "demo-site/cases"
OUT_ROOT = REPO_ROOT / "results/e027_workflow_metrics"


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def planner_kind(planner: str) -> str:
    p = planner or ""
    if "fallback after LLM failure" in p:
        return "deterministic fallback after LLM failure"
    if p.startswith("llm:"):
        return "LLM planner (claims compiled from tool evidence)" if "compiled" in p else "LLM planner"
    return "deterministic template (no LLM)"


def case_metrics(case: dict) -> dict:
    mem = case.get("memory") or {}
    log, steps = mem.get("planner_log") or [], mem.get("steps") or []
    ats = sorted(_ts(e["at"]) for e in log + steps if e.get("at"))
    v = case.get("verification") or {}
    return {
        "case_id": case["case_id"], "signal": case["case_id"].split("-")[2] if case["case_id"].count("-") >= 3 else None,
        "planner": planner_kind(case.get("planner", "")),
        "recorded_span_s": round((ats[-1] - ats[0]).total_seconds(), 1) if len(ats) >= 2 else None,
        "tool_calls": len(steps), "tool_calls_ok": sum(1 for s in steps if s.get("ok")),
        "evidence_items": len(mem.get("evidence") or {}),
        "model_calls": sum(1 for e in log if e.get("kind") == "llm_reply"),
        "claims_total": v.get("claims_total"), "claims_verified": v.get("claims_verified"),
        "claims_removed": v.get("claims_removed"), "verification_passed": v.get("passed"),
        "narrative_flags": len(v.get("narrative_flags") or []),
        "status": case.get("status"), "human_decision_required": case.get("status") == "pending",
    }


def summarise(rows: list[dict]) -> dict:
    spans = [r["recorded_span_s"] for r in rows if r["recorded_span_s"] is not None]
    by_planner: dict[str, int] = {}
    for r in rows:
        by_planner[r["planner"]] = by_planner.get(r["planner"], 0) + 1
    tot = lambda k: sum(r[k] or 0 for r in rows)  # noqa: E731
    return {
        "cases": len(rows), "by_planner": by_planner,
        "recorded_span_s": {"median": statistics.median(spans), "min": min(spans), "max": max(spans), "n": len(spans)},
        "tool_calls": tot("tool_calls"), "tool_calls_ok": tot("tool_calls_ok"),
        "evidence_items": tot("evidence_items"), "model_calls": tot("model_calls"),
        "claims_total": tot("claims_total"), "claims_verified": tot("claims_verified"),
        "claims_removed": tot("claims_removed"),
        "cases_verification_passed": sum(1 for r in rows if r["verification_passed"]),
        "cases_with_narrative_flags": sum(1 for r in rows if r["narrative_flags"]),
        "cases_pending_human_decision": sum(1 for r in rows if r["human_decision_required"]),
        "not_measured": ["human analyst time", "monetary savings", "prevented losses",
                         "production detection accuracy"],
        "note": "recorded_span_s is the agent's recorded work on stored evidence (replayed or live as recorded), "
                "not an end-to-end or human-comparison time.",
    }


def main() -> None:
    run_id, started = make_run_id("E027"), utc_now_iso()
    paths = sorted(CASES.glob("*/export.json"))
    rows = [case_metrics(json.loads(p.read_text(encoding="utf-8"))["case"]) for p in paths]
    s = summarise(rows)
    out = OUT_ROOT / run_id
    files = [write_json(out / "cases.json", rows), write_json(out / "summary.json", s)]
    man = build_manifest(run_id=run_id, experiment="E027_workflow_metrics", started_at=started,
                         config={"inputs": {p.relative_to(REPO_ROOT).as_posix(): sha256_file(p) for p in paths}},
                         files=files, extra={"summary": s})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
