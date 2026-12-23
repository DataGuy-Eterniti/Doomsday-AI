"""E016: Future AGI hosted evaluation of real live LLM narratives (prepared; runs only with keys and consent).

Dataset: every LLM-written narrative field from the tracked E010 live runs (the same 23 fields E014 rechecked), each
paired with the case's *verified* claims as context and with the deterministic verifier's verdict from E014.
The question is whether Future AGI's hosted evaluators agree with the deterministic gate, and in particular whether
they flag the live sentence "pattern matches known CYBER2 program usage" that E014 was built to catch.

Modes:
  --build              write the dataset (JSONL) for upload or review; no network          (default)
  --run --confirm-free-tier
                       call the hosted evaluators (engine "turing") for each row and each eval name, at most
                       --max-calls calls in total. Requires FI_API_KEY and FI_SECRET_KEY in .env, and your
                       confirmation that the calls are within the free allowance of your Future AGI account.

Nothing here claims an integration works: hosted results are written exactly as returned, errors included, and the
README must not describe hosted evaluation as working until a run's manifest verifies and the results are reviewed.
"""
from __future__ import annotations

import argparse
import json
import os

from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json

DATASET = REPO_ROOT / "evals" / "e016" / "live_narratives.jsonl"
DEFAULT_EVALS = ("detect_hallucination", "context_adherence")


def latest_e014() -> tuple[str, list[dict]]:
    runs = sorted((REPO_ROOT / "results" / "e014_assertion_checks").glob("E014-*"))
    run = runs[-1]
    return run.name, json.loads((run / "live_narratives.json").read_text(encoding="utf-8"))


def verified_context(run: str, case: str) -> str:
    data = json.loads((REPO_ROOT / "results/raw/e010_live_planner" / run / f"{case}.json").read_text(encoding="utf-8"))
    return "\n".join(r["text"] for r in data["verification"].get("results", []) if r.get("outcome") == "VERIFIED")


def build() -> list[dict]:
    e014_run, notes = latest_e014()
    rows = []
    for i, n in enumerate(notes):
        rows.append({"id": f"N{i + 1:02d}", "run": n["run"], "case": n["case"], "field": n["field"],
                     "output": n["text"], "context": verified_context(n["run"], n["case"]),
                     "deterministic_flagged": bool(n["after"]), "deterministic_issues": n["after"],
                     "source": f"E014 {e014_run}"})
    DATASET.parent.mkdir(parents=True, exist_ok=True)
    with DATASET.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def run_hosted(rows: list[dict], evals: list[str], max_calls: int) -> list[dict]:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from fi.evals import evaluate
    from src.llm import load_settings
    s = load_settings()
    if not s.fi_credentials_present:
        raise SystemExit("FI_API_KEY and FI_SECRET_KEY are not both set in .env. Nothing was sent.")
    results, calls = [], 0
    for r in rows:
        for name in evals:
            if calls >= max_calls:
                results.append({"id": r["id"], "eval": name, "skipped": "call budget"})
                continue
            calls += 1
            try:
                out = evaluate(name, output=r["output"], context=r["context"], model="turing_flash",
                               fi_api_key=s.key("FI_API_KEY"), fi_secret_key=s.key("FI_SECRET_KEY"))
                results.append({"id": r["id"], "eval": name, "raw": json.loads(json.dumps(out, default=lambda o: getattr(o, "__dict__", str(o))))})
            except Exception as exc:   # noqa: BLE001 - a hosted failure is a result
                results.append({"id": r["id"], "eval": name, "error": f"{type(exc).__name__}: {str(exc)[:300]}"})
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--evals", nargs="+", default=list(DEFAULT_EVALS))
    ap.add_argument("--max-calls", type=int, default=50)
    a = ap.parse_args()
    rows = build()
    print(f"dataset: {DATASET.relative_to(REPO_ROOT).as_posix()}  rows={len(rows)}  "
          f"deterministic flagged={sum(r['deterministic_flagged'] for r in rows)}  sha256={sha256_file(DATASET)[:12]}…")
    if not a.run:
        return
    if not a.confirm_free_tier:
        raise SystemExit("Hosted evaluation needs --confirm-free-tier: confirm in your Future AGI account that these "
                         "calls are within the free allowance. Nothing was sent.")
    run_id, started = make_run_id("E016"), utc_now_iso()
    out = REPO_ROOT / "results" / "raw" / "e016_futureagi_hosted" / run_id
    results = run_hosted(rows, a.evals, a.max_calls)
    files = [write_json(out / "hosted_results.json", results)]
    summary = {"run_id": run_id, "rows": len(rows), "evals": a.evals, "calls": sum("skipped" not in r for r in results),
               "errors": sum("error" in r for r in results), "reviewed": False,
               "note": "Raw hosted responses; agreement with the deterministic verdict is computed after review."}
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E016_futureagi_hosted", started_at=started,
                         config={"dataset": DATASET.relative_to(REPO_ROOT).as_posix(), "dataset_sha256": sha256_file(DATASET),
                                 "evals": a.evals, "model": "turing_flash", "max_calls": a.max_calls},
                         files=files + [DATASET], extra={"summary": summary})
    write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
