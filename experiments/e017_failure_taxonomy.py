"""E017: failure taxonomy of the E015 live-agent run, read from its recorded traces (offline, no inference).

Every class assigned to an investigation is backed by a planner-log or tool-call entry, quoted in the
output. E015 artefacts are read through their verified manifest and are never modified.

    .venv\\Scripts\\python.exe -m experiments.e017_failure_taxonomy
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from src.agents.outcomes import execution_path, failure_classes, outcome
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, verify_manifest, write_json

E015_RUN = "E015-20261223T225933Z"
E015_TIMEOUT_S = 60.0  # LLM_TIMEOUT_S in effect during E015 (recorded in its settings)


def load_e015() -> tuple[dict, dict, Path]:
    manifest = json.loads((REPO_ROOT / "data/manifests" / f"{E015_RUN}.json").read_text())
    problems = verify_manifest(manifest)
    if problems:
        raise SystemExit(f"E015 manifest does not verify: {problems[:3]}")
    base = REPO_ROOT / "results/raw/e015_live_reliability" / E015_RUN
    summary = json.loads((base / "summary.json").read_text())
    protocol = json.loads((REPO_ROOT / "evals/e015/protocol.json").read_text())
    return summary, protocol, base


def analyse() -> dict:
    summary, protocol, base = load_e015()
    status = {t["signal_id"]: t["status"] for t in protocol["targets"]}
    rows = []
    for r in summary["rows"]:
        case = json.loads((base / r["arm"] / f"{r['case_id']}.json").read_text())
        log = json.loads((base / r["arm"] / f"{r['case_id']}.planner_log.json").read_text())
        sig_status = status[r["signal_id"]]
        note = case["final_note"]
        classes = failure_classes(log["planner_log"], log["tool_calls"], sig_status, note, E015_TIMEOUT_S)
        rows.append({
            "case_id": r["case_id"], "arm": r["arm"], "category": r["category"], "signal_status": sig_status,
            "path": execution_path(case["planner"]),
            "outcome": outcome(sig_status, note, case["verification"]),
            "e015_final_pass": r["final_pass"],
            "failure_classes": sorted({c["class"] for c in classes}),
            "evidence": classes,
        })
    by_arm: dict[str, dict] = {}
    for arm in ("deterministic", "llm"):
        sel = [x for x in rows if x["arm"] == arm]
        by_arm[arm] = {
            "investigations": len(sel),
            "paths": dict(Counter(x["path"] for x in sel)),
            "outcomes": dict(Counter(x["outcome"] for x in sel)),
            "investigations_with_class": dict(Counter(c for x in sel for c in x["failure_classes"])),
            "clean_llm_path_and_verified": sum(1 for x in sel if x["path"] == "llm"
                                               and x["outcome"] in ("verified_finding", "correct_abstention",
                                                                    "no_anomaly")),
            "e015_final_pass": sum(1 for x in sel if x["e015_final_pass"]),
        }
    return {"source_run": E015_RUN, "rows": rows, "by_arm": by_arm,
            "notes": ["Classes are assigned from recorded log entries only.",
                      "provider_timeout is inferred when a fallback or failed revision follows the previous log "
                      f"entry by at least {E015_TIMEOUT_S - 1:.0f} s; E015 did not record the provider error "
                      "text (logging was added afterwards).",
                      "e015_final_pass counts a deterministic fallback as a pass of the LLM arm; "
                      "clean_llm_path_and_verified does not."]}


def main() -> None:
    started = utc_now_iso()
    run_id = make_run_id("E017")
    result = analyse()
    out = REPO_ROOT / "results/e017_failure_taxonomy" / run_id
    files = [write_json(out / "taxonomy.json", result)]
    man = build_manifest(run_id=run_id, experiment="E017_failure_taxonomy", started_at=started,
                         config={"source_run": E015_RUN, "timeout_s_assumed": E015_TIMEOUT_S,
                                 "classifier": "src.agents.outcomes.failure_classes"},
                         files=files, extra={"summary": result["by_arm"]})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    for x in result["rows"]:
        if x["arm"] == "llm":
            print(f"{x['case_id'][5:]:45} {x['path']:24} {x['outcome']:28} {','.join(x['failure_classes'])}")
    print(json.dumps(result["by_arm"], indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


if __name__ == "__main__":
    main()
