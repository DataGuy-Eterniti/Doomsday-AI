"""E014: evidence-aware assertion checks, before and after, on a frozen set and on real live LLM narratives.

Before = the Phase 4 narrative checks (allegation words, certainty words).
After  = those checks plus ``src.agents.assertions.assess_assertions``.

Inputs:
* ``evals/e014/assertion_cases.json``: frozen labelled sentences (its SHA-256 is recorded in the manifest). It was
  written by the same AI tool that wrote the checker, after the checker existed: an author-coupled regression set.
* Every LLM-written narrative (headline, assessment, uncertainty of the draft note) in tracked E010 case files,
  checked against the evidence context built from that case's own verified references.

Run: .venv\\Scripts\\python.exe -m experiments.e014_assertion_checks
"""
from __future__ import annotations

import json
from collections import Counter

from src.agents.assertions import EvidenceContext, assess_assertions
from src.agents.verification import allegation_sentences, overclaim_sentences
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json

CASES = REPO_ROOT / "evals" / "e014" / "assertion_cases.json"
NARRATIVE_KEYS = ("headline", "assessment", "uncertainty")


def before(text: str) -> list[str]:
    return [f"unsupported_allegation: {s}" for s in allegation_sentences(text)] + \
           [f"overclaiming_certainty: {s}" for s in overclaim_sentences(text)]


def after(text: str, ctx: EvidenceContext) -> list[str]:
    return before(text) + [f"{f['issue']}: {f['text']}" for f in assess_assertions(text, ctx)]


def score(rows: list[dict], key: str) -> dict:
    tp = sum(r["expected_flag"] and r[key] for r in rows)
    fn = sum(r["expected_flag"] and not r[key] for r in rows)
    fp = sum((not r["expected_flag"]) and r[key] for r in rows)
    tn = sum((not r["expected_flag"]) and not r[key] for r in rows)
    return {"tp": tp, "fn": fn, "fp": fp, "tn": tn,
            "detection_rate": round(tp / (tp + fn), 4) if tp + fn else None,
            "false_positive_rate": round(fp / (fp + tn), 4) if fp + tn else None}


def run_frozen_set() -> dict:
    spec = json.loads(CASES.read_text(encoding="utf-8"))
    contexts = {k: EvidenceContext(set(v["listed_addresses"]), {n.upper() for n in v["sdn_names"]}, v["has_signal"])
                for k, v in spec["contexts"].items()}
    rows = []
    for c in spec["cases"]:
        b, a = before(c["text"]), after(c["text"], contexts[c["context"]])
        rows.append({**c, "before_flag": bool(b), "after_flag": bool(a), "before": b, "after": a})
    by_cat = {}
    for cat in sorted({r["category"] for r in rows}):
        sub = [r for r in rows if r["category"] == cat]
        by_cat[cat] = {"n": len(sub), "before": score(sub, "before_flag"), "after": score(sub, "after_flag")}
    return {"cases_sha256": sha256_file(CASES), "n": len(rows), "should_flag": sum(r["expected_flag"] for r in rows),
            "before": score(rows, "before_flag"), "after": score(rows, "after_flag"), "by_category": by_cat,
            "errors_after": [{k: r[k] for k in ("id", "category", "expected_flag", "text", "after")}
                             for r in rows if r["after_flag"] != r["expected_flag"]],
            "rows": rows}


def run_live_narratives() -> dict:
    notes = []
    for path in sorted((REPO_ROOT / "results" / "raw" / "e010_live_planner").glob("E010-*/CASE-*.json")):
        if path.name.endswith(".planner_log.json"):
            continue
        case = json.loads(path.read_text(encoding="utf-8"))
        planner = str(case.get("planner", ""))
        if not planner.startswith("llm:") or "template" in planner:
            continue   # only narratives an LLM actually wrote
        draft = case.get("draft_note") or {}
        refs = [ref for r in (case.get("verification") or {}).get("results", []) for ref in r.get("refs", [])]
        ctx = EvidenceContext.from_refs(refs)
        for key in NARRATIVE_KEYS:
            text = str(draft.get(key) or "")
            if not text.strip():
                continue
            notes.append({"run": path.parent.name, "case": path.stem, "field": key, "text": text,
                          "before": before(text), "after": after(text, ctx)})
    issues = Counter(f.split(":")[0] for n in notes for f in n["after"])
    return {"narrative_fields": len(notes), "fields_flagged_before": sum(bool(n["before"]) for n in notes),
            "fields_flagged_after": sum(bool(n["after"]) for n in notes), "issues_after": dict(issues),
            "notes": notes}


def main() -> None:
    run_id, started = make_run_id("E014"), utc_now_iso()
    out = REPO_ROOT / "results" / "e014_assertion_checks" / run_id
    frozen, live = run_frozen_set(), run_live_narratives()
    summary = {"run_id": run_id,
               "frozen_set": {k: v for k, v in frozen.items() if k != "rows"},
               "live_narratives": {k: v for k, v in live.items() if k != "notes"}}
    files = [write_json(out / "summary.json", summary), write_json(out / "frozen_rows.json", frozen["rows"]),
             write_json(out / "live_narratives.json", live["notes"])]
    man = build_manifest(run_id=run_id, experiment="E014_assertion_checks", started_at=started,
                         config={"cases": "evals/e014/assertion_cases.json", "cases_sha256": frozen["cases_sha256"],
                                 "before": "allegation_sentences + overclaim_sentences",
                                 "after": "before + assess_assertions"},
                         files=files + [CASES], extra={"summary": summary})
    write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


if __name__ == "__main__":
    main()
