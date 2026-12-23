"""E010 - Live LLM planner run on real signals (free tier only), recorded as evidence.

Run (after configuring an explicitly authorized free endpoint):
  .venv\\Scripts\\python.exe -m experiments.e010_live_planner [--max-cases 2]

Targets, in order (real signals, never demonstrations):
  1. the E008 sanctions screening hit (newest verified E008 state DB);
  2. the strongest ALERT from the newest E009 backfill state DB.
Each source DB is copied first (SQLite backup), so earlier evidence is never modified.

For every case it records: the LLM planner's thoughts and tool calls (planner_log), the tool-call steps, the draft
and final note, verification before and after the revision pass, LLM call count, tokens and latency. If the LLM
fails, the run falls back to the deterministic planner and records why. Sponsored or paid credits are never used:
only the configured free-tier providers are allowed, and ALLOW_PAID_INFERENCE must stay false.
"""

from __future__ import annotations

import argparse
import json
import sqlite3

from src.llm.settings import FREE_TIER_PROVIDERS
from src.observability.tracing import init_tracing
from src.pipeline import investigate_and_open, load_sanctions, make_investigator
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, write_json
from src.llm import get_provider, load_settings
from src.state import StateDB

STATE = REPO_ROOT / "data" / "state"


def _newest(prefix: str):
    dbs = sorted(STATE.glob(f"{prefix}-*.sqlite"))
    return dbs[-1] if dbs else None


def _copy(src, dst) -> None:
    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
        s.backup(d)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-cases", type=int, default=2)
    ap.add_argument("--evidence-budget", type=int, default=25)
    a = ap.parse_args()
    settings = load_settings()
    prov = settings.resolved_provider()
    if prov == "offline":
        raise SystemExit("No LLM provider configured. See docs/phase5_offline.md. Nothing was sent.")
    if prov not in FREE_TIER_PROVIDERS or settings.allow_paid_inference:
        raise SystemExit(f"Refusing provider {prov!r}: only free-tier {sorted(FREE_TIER_PROVIDERS)} with "
                         "ALLOW_PAID_INFERENCE=false are allowed.")

    provider = get_provider(settings)  # preflight before copying historical evidence
    run_id, started = make_run_id("E010"), utc_now_iso()
    out_dir = REPO_ROOT / "results" / "raw" / "e010_live_planner" / run_id
    targets = []
    e008, e009 = _newest("E008"), _newest("E009")
    if e008:
        targets.append(("E008 sanctions screening hit", e008, "SELECT payload FROM signals WHERE status = 'SCREENING_HIT' "
                                                            "ORDER BY height LIMIT 1"))
    if e009:
        targets.append(("E009 backfill strongest ALERT", e009,
                        "SELECT payload FROM signals WHERE status = 'ALERT' ORDER BY score / NULLIF(json_extract(payload, '$.threshold'), 0) DESC LIMIT 1"))
    sanctions = load_sanctions()
    rows, files = [], []
    for label, src, sql in targets[: a.max_cases]:
        db_path = STATE / f"{run_id}-{src.stem.split('-')[0]}.sqlite"
        _copy(src, db_path)
        db = StateDB(db_path)
        r = db.one(sql)
        if r is None:
            rows.append({"target": label, "skipped": "no matching signal"})
            continue
        sig = json.loads(r["payload"])
        clients: list = []
        _, inv = make_investigator(db, a.evidence_budget, clients, sanctions, settings, provider=provider)
        tracer = init_tracing(settings)
        row, fs = investigate_and_open(db, inv, sig, tracer, out_dir)
        tracer.flush()
        log = json.loads(fs[1].read_text(encoding="utf-8"))["planner_log"]
        llm = [e for e in log if e["kind"] == "llm_reply"]
        row |= {"target": label, "source_db": src.name, "db": db_path.name,
                "llm_replies": len(llm), "fallback": any(e["kind"] == "fallback" for e in log),
                "prompt_tokens": sum(e.get("prompt_tokens") or 0 for e in llm),
                "completion_tokens": sum(e.get("completion_tokens") or 0 for e in llm),
                "llm_latency_ms": round(sum(e.get("latency_ms") or 0 for e in llm), 1),
                "evidence_requests": sum(c.requests_made for c in clients), "tracing": tracer.status()}
        rows.append(row)
        files += fs
        print(fs[-1].read_text(encoding="utf-8"))
    summary = {"run_id": run_id, "settings": settings.public_summary(), "cases": rows}
    files.append(write_json(out_dir / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E010_live_planner", started_at=started,
                         config={"provider": prov, "model": settings.public_summary()["llm_model"], "max_cases": a.max_cases},
                         files=files, extra={"summary": summary})
    mp = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps(rows, indent=1, default=str))
    print("manifest:", mp.relative_to(REPO_ROOT).as_posix())


if __name__ == "__main__":
    main()
