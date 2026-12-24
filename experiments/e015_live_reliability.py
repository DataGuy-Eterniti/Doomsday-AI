"""E015: live-agent reliability under a frozen protocol (evals/e015/protocol.json).

The same real signals are investigated by the deterministic workflow and by the live free-tier LLM agent. Every
investigation is reported, including provider errors and budget stops. The protocol's SHA-256 and the source
databases' SHA-256 are checked before anything runs; if either changed, nothing is sent.

Run (free tier only; the shell must not carry a stale NVIDIA_API_KEY):
  .venv\\Scripts\\python.exe -m experiments.e015_live_reliability [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from collections import Counter, defaultdict

from src.agents.evidence import EvidenceStore
from src.agents.investigator import Investigator
from src.agents.tools import ToolRegistry
from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.llm import get_provider, load_settings
from src.llm.settings import FREE_TIER_PROVIDERS
from src.observability.tracing import Tracer
from src.pipeline import investigate_and_open, load_sanctions
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, write_json
from src.state import StateDB

E015 = REPO_ROOT / "evals" / "e015"
STATE = REPO_ROOT / "data" / "state"


def load_protocol(check_sources: bool = True) -> dict:
    expected = (E015 / "protocol.sha256").read_text(encoding="utf-8").split()[0]
    actual = sha256_file(E015 / "protocol.json")
    if actual != expected:
        raise SystemExit(f"Protocol changed since it was frozen ({actual} != {expected}). Nothing was run.")
    protocol = json.loads((E015 / "protocol.json").read_text(encoding="utf-8"))
    for name, digest in (protocol["source_databases"].items() if check_sources else ()):
        if not (STATE / name).exists() or sha256_file(STATE / name) != digest:
            raise SystemExit(f"Source database {name} is missing or changed since the protocol was frozen. Nothing was run.")
    return protocol | {"sha256": actual}


def schedule(protocol: dict) -> list[tuple[str, dict, int]]:
    """(arm, target, repeat) in the frozen order: deterministic then LLM per target, extra LLM repeats after."""
    out = []
    extra = protocol["arms"]["llm"].get("extra_repeats", {})
    for t in protocol["targets"]:
        out.append(("deterministic", t, 1))
        out.append(("llm", t, 1))
        for r in range(extra.get(t["category"], 0)):
            out.append(("llm", t, r + 2))
    return out


def investigator(db, provider, sanctions, clients, evidence_budget):
    def client_factory():
        c = EsploraClient(EsploraConfig(max_requests=evidence_budget, min_interval_s=0.5))
        clients.append(c)
        return c
    store = EvidenceStore(db, client_factory=client_factory)
    return Investigator(lambda mem, tr: ToolRegistry(db, store, mem, tr, sanctions=sanctions), provider=provider,
                        compile_claims=True)


def measure(case: dict, row: dict, target: dict) -> dict:
    log = case["memory"].get("planner_log") or []
    kinds = [e["kind"] for e in log]
    verifs = [e for e in log if e["kind"] == "verification"]
    revised = [e for e in log if e["kind"] == "revision_verified"]
    own = [e for e in log if e["kind"] == "llm_claims_checked" and "claims_total" in e]
    llm = [e for e in log if e["kind"] == "llm_reply"]
    note, ver = case["final_note"], case["verification"]
    bad = {r["claim_id"] for r in ver.get("results", []) if r.get("outcome") != "VERIFIED"}
    planner = case["planner"]
    fallback = "fallback" in kinds
    template = "LLM did not finish" in planner
    first_pass = bool(verifs and verifs[0]["passed"])
    return {
        "planner": planner, "fallback": fallback, "template_narrative": template,
        "llm_finished_note": planner.startswith("llm:") and not template,
        "first_verification_passed": first_pass,
        "first_attempt_success": planner.startswith("llm:") and not template and not fallback and first_pass,
        "revision_attempted": bool(case.get("revisions")),
        "revision_success": bool(revised) and not first_pass and bool(revised[-1]["passed"]),
        "final_pass": bool(ver.get("passed")),
        "claims_total": ver.get("claims_total"), "claims_verified": ver.get("claims_verified"),
        "narrative_flags_first": verifs[0].get("flags", []) if verifs else [],
        "narrative_flags_final": [f["issue"] for f in ver.get("narrative_flags", [])],
        "unsupported_claims_in_final_note": sum(1 for c in note.get("claims", []) if c.get("id") in bad),
        "llm_claims_written": own[-1]["claims_total"] if own else None,
        "llm_claims_verified": own[-1]["claims_verified"] if own else None,
        "llm_calls": case.get("llm_calls", 0), "llm_replies": len(llm),
        "llm_latency_s": round(sum(e.get("latency_ms") or 0 for e in llm) / 1000, 2),
        "prompt_tokens": sum(e.get("prompt_tokens") or 0 for e in llm),
        "completion_tokens": sum(e.get("completion_tokens") or 0 for e in llm),
        "fallback_reason": next((e.get("reason") for e in log if e["kind"] == "fallback"), None),
        "abstained": bool(note.get("insufficient_evidence")) or note.get("recommended_action") == "insufficient_evidence",
        "tool_calls": row.get("tool_calls"),
    }


def aggregate(rows: list[dict]) -> dict:
    def stats(rs):
        done = [r for r in rs if "error" not in r and "skipped" not in r]
        n = len(done)
        def count(k):
            return sum(1 for r in done if r.get(k))
        lat = sorted(r["wall_s"] for r in done)
        flags = Counter(f for r in done for f in r["narrative_flags_first"])
        out = {"attempted": len(rs), "completed": n, "errors": sum(1 for r in rs if "error" in r),
               "skipped": sum(1 for r in rs if "skipped" in r),
               "final_pass": count("final_pass"), "fallback": count("fallback"),
               "template_narrative": count("template_narrative"), "llm_finished_note": count("llm_finished_note"),
               "first_attempt_success": count("first_attempt_success"), "revision_success": count("revision_success"),
               "unsupported_claims_in_final_notes": sum(r["unsupported_claims_in_final_note"] for r in done),
               "llm_claims_written": sum(r["llm_claims_written"] or 0 for r in done),
               "llm_claims_verified": sum(r["llm_claims_verified"] or 0 for r in done),
               "narrative_flags_first": dict(flags),
               "abstained": count("abstained"),
               "wall_s_median": lat[n // 2] if n else None, "wall_s_max": lat[-1] if n else None,
               "llm_calls": sum(r["llm_calls"] for r in done), "evidence_requests": sum(r["evidence_requests"] for r in done)}
        return out
    by = defaultdict(list)
    for r in rows:
        by[(r["arm"], r["category"])].append(r)
    return {"by_arm": {arm: stats([r for r in rows if r["arm"] == arm]) for arm in ("deterministic", "llm")},
            "by_arm_and_category": {f"{a}/{c}": stats(rs) for (a, c), rs in sorted(by.items())}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="check the protocol, keys and budget; send nothing")
    a = ap.parse_args()
    protocol = load_protocol()
    budget = protocol["budget"]
    plan = schedule(protocol)
    settings = load_settings()
    provider_name = settings.resolved_provider()
    print(f"protocol {protocol['sha256'][:12]}…  investigations planned: {len(plan)} "
          f"({sum(p[0] == 'llm' for p in plan)} LLM)  LLM budget {budget['llm_calls_total']}  "
          f"evidence budget {budget['evidence_requests_total']}")
    if provider_name != "nvidia" or provider_name not in FREE_TIER_PROVIDERS or settings.allow_paid_inference:
        raise SystemExit(f"Refusing: provider {provider_name!r}; the protocol requires the NVIDIA free tier with "
                         "ALLOW_PAID_INFERENCE=false.")
    if settings.llm_max_calls != budget["llm_calls_per_investigation"]:
        raise SystemExit(f"LLM_MAX_CALLS is {settings.llm_max_calls}; the protocol fixes "
                         f"{budget['llm_calls_per_investigation']}. Nothing was sent.")
    get_provider(settings)   # preflight: raises before anything is copied if the free tier is not confirmed
    if a.dry_run:
        print("dry run: protocol, source databases, provider settings and budget checked; nothing sent")
        return

    run_id, started = make_run_id("E015"), utc_now_iso()
    out_dir = REPO_ROOT / "results" / "raw" / "e015_live_reliability" / run_id
    sanctions = load_sanctions()
    dbs: dict[tuple[str, str], StateDB] = {}
    rows, files = [], []
    llm_used = evidence_used = 0
    for arm, target, repeat in plan:
        base = {"arm": arm, "category": target["category"], "signal_id": target["signal_id"],
                "height": target["height"], "signal": target["name"], "repeat": repeat}
        if llm_used > budget["llm_calls_total"] - budget["llm_calls_per_investigation"] or \
                evidence_used > budget["evidence_requests_total"] - budget["evidence_requests_per_investigation"]:
            rows.append(base | {"skipped": "budget stop rule"})
            continue
        key = (arm, target["source_db"])
        if key not in dbs:
            path = STATE / f"{run_id}-{arm}-{target['source_db']}"
            with sqlite3.connect(STATE / target["source_db"]) as s, sqlite3.connect(path) as d:
                s.backup(d)
            dbs[key] = StateDB(path)
        db = dbs[key]
        clients: list = []
        provider = get_provider(settings) if arm == "llm" else None   # fresh provider: per-investigation call cap
        inv = investigator(db, provider, sanctions, clients, budget["evidence_requests_per_investigation"])
        signal = db.signal(target["signal_id"])
        t0 = time.monotonic()
        try:
            row, fs = investigate_and_open(db, inv, signal, Tracer(), out_dir / arm)
            wall = round(time.monotonic() - t0, 2)
            case = json.loads(fs[0].read_text(encoding="utf-8"))
            m = measure(case, row, target)
            files += fs
            rows.append(base | {"case_id": row["case_id"], "wall_s": wall,
                                "evidence_requests": sum(c.requests_made for c in clients)} | m)
        except Exception as exc:   # noqa: BLE001 - an infrastructure failure is a result, not a reason to stop
            rows.append(base | {"error": f"{type(exc).__name__}: {str(exc)[:200]}",
                                "wall_s": round(time.monotonic() - t0, 2)})
        llm_used += rows[-1].get("llm_calls", 0) or (getattr(provider, "calls", 0) if provider else 0)
        evidence_used += sum(c.requests_made for c in clients)
        r = rows[-1]
        print(f"{arm:13s} {target['category']:30s} h={target['height']} rep={repeat} "
              f"pass={r.get('final_pass')} first={r.get('first_attempt_success')} fb={r.get('fallback')} "
              f"tmpl={r.get('template_narrative')} wall={r.get('wall_s')}s llm={llm_used} ev={evidence_used} "
              f"{r.get('error', '')}", flush=True)
    for db in dbs.values():
        db.close()
    summary = {"run_id": run_id, "protocol_sha256": protocol["sha256"], "settings": settings.public_summary(),
               "llm_calls_used": llm_used, "evidence_requests_used": evidence_used,
               "aggregate": aggregate(rows), "rows": rows}
    files.append(write_json(out_dir / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E015_live_reliability", started_at=started,
                         config={"protocol": "evals/e015/protocol.json", "protocol_sha256": protocol["sha256"],
                                 "source_databases": protocol["source_databases"]},
                         files=files + [E015 / "protocol.json"], extra={"summary": {k: v for k, v in summary.items() if k != "rows"}})
    mp = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps(summary["aggregate"]["by_arm"], indent=1))
    print("manifest:", mp.relative_to(REPO_ROOT).as_posix())


if __name__ == "__main__":
    main()
