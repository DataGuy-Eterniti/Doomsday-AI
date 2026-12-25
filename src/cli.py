"""DOOMSDAYAI command line: monitor, signals, investigate, analyst case review and the end-to-end run.

Usage (from the repo root):
  .venv\\Scripts\\python.exe -m src.cli run-e2e                 # live block -> signals -> agent -> verify -> pending case
  .venv\\Scripts\\python.exe -m src.cli monitor poll|health   [--db PATH]
  .venv\\Scripts\\python.exe -m src.cli signals [--height H]  [--db PATH]
  .venv\\Scripts\\python.exe -m src.cli investigate SIGNAL_ID [--db PATH]
  .venv\\Scripts\\python.exe -m src.cli cases list|show|audit [CASE_ID] [--db PATH]
  .venv\\Scripts\\python.exe -m src.cli cases approve|dismiss CASE_ID --analyst NAME --reason TEXT [--db PATH]

Policy: the agent never blocks, freezes, accuses or files. It opens a *pending* case; only a named human analyst
can approve or dismiss escalation, and every transition is written to an append-only audit log.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.agents.investigator import render_text
from src.compliance.cases import CaseError, CaseStore
from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.detection.screening import SCREENING_HIT, sanctions_screening
from src.detection.signals import ALERT, compute_signals
from src.monitoring.monitor import BlockMonitor, MonitorConfig
from src.pipeline import CASE_STATUSES, investigate_and_open, load_sanctions, make_investigator
from src.monitoring.sources import LiveEsploraSource
from src.observability.tracing import init_tracing, verify_tracing
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, write_json
from src.state import StateDB

DEFAULT_DB = REPO_ROOT / "data" / "state" / "doomsday.sqlite"


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=1, default=str))


def _monitor(db: StateDB, raw_dir: Path | None, backfill: int, budget: int, clients: list) -> BlockMonitor:
    def source_factory():
        c = EsploraClient(EsploraConfig(max_requests=budget, min_interval_s=0.5))
        clients.append(c)
        return LiveEsploraSource(client=c)
    return BlockMonitor(db, source_factory, MonitorConfig(backfill_blocks=backfill, save_raw_dir=raw_dir))


# ------------------------------------------------------------------ end-to-end
def run_e2e(a: argparse.Namespace) -> int:
    run_id = make_run_id("E004")
    started = utc_now_iso()
    out_dir = REPO_ROOT / "results" / "raw" / "e004_end_to_end" / run_id
    raw_dir = REPO_ROOT / "data" / "raw" / "monitor" / run_id
    db_path = Path(a.db).resolve() if a.db else REPO_ROOT / "data" / "state" / f"{run_id}.sqlite"
    db = StateDB(db_path)
    mon_clients: list = []
    ev_clients: list = []
    sanctions = load_sanctions()
    settings, inv = make_investigator(db, a.evidence_budget, ev_clients, sanctions)
    tracer = init_tracing(settings)
    files: list[Path] = []

    with tracer.span("pipeline.e2e", kind="CHAIN", input={"run_id": run_id}):
        # 1. monitor: live poll of final (6+ confirmation) blocks
        mon = _monitor(db, raw_dir, a.backfill, a.poll_budget, mon_clients)
        with tracer.span("monitor.poll", kind="CHAIN") as sp:
            poll = mon.poll()
            sp.set_output(poll.to_dict())
        print(f"[monitor] ok={poll.ok} tip={poll.tip_height} final={poll.final_height} "
              f"ingested={poll.ingested} requests={poll.requests} error={poll.error}")
        # 2. signals for every ingested block (earliest ones lack a reference window -> INSUFFICIENT_EVIDENCE)
        signals: list[dict] = []
        with tracer.span("signals.compute", kind="CHAIN") as sp:
            # nothing new (re-used state DB): evaluate the latest stored final block instead
            heights = poll.ingested or ([db.max_height()] if db.max_height() is not None else [])
            for h in heights:
                signals += [s.to_dict() for s in compute_signals(db, h)]
                scr = sanctions_screening(db, h, sanctions).to_dict()
                db.save_signal(scr, utc_now_iso())
                signals.append(scr)
            sp.set_output({"n": len(signals), "alerts": sum(s["status"] == ALERT for s in signals),
                           "screening_hits": sum(s["status"] == SCREENING_HIT for s in signals)})
        for s in signals:
            print(f"[signal] {s['height']} {s['name']:<24} {s['status']:<22} score={s['score']}")
        alerts = [s for s in signals if s["status"] in CASE_STATUSES]
        targets, demo = alerts, False
        if not alerts and a.demo_if_no_alert:
            scored = [s for s in signals if s["score"] is not None and s["name"] != "benford_theoretical"]
            if scored:
                targets, demo = [max(scored, key=lambda s: s["score"] / (s["threshold"] or 1))], True
        # 3-5. agent investigation -> verification -> pending case for analyst approval
        store, case_rows = CaseStore(db), []
        for s in targets[: a.max_cases]:
            row, fs = investigate_and_open(db, inv, s, tracer, out_dir, demo=demo)
            files += fs
            case_rows.append(row)
            print(fs[-1].read_text(encoding="utf-8"))

    flushed = tracer.flush()
    summary = {
        "run_id": run_id, "started_at_utc": started, "db_path": db_path.relative_to(REPO_ROOT).as_posix()
        if db_path.is_relative_to(REPO_ROOT) else str(db_path),
        "settings": settings.public_summary(), "tracing": {**tracer.status(), "flush_result": flushed},
        "poll": poll.to_dict(), "health": mon.health(),
        "signals": [{k: s[k] for k in ("signal_id", "height", "name", "status", "score", "threshold", "sample_size")}
                    for s in signals],
        "alerts": len(alerts), "cases": case_rows,
        "sanctions_list": None if sanctions is None else sanctions.source.get("run_id"),
        "outcome": ("cases opened on ALERT / SCREENING_HIT signals" if alerts else
                    "no ALERT signals in this run; demonstration case opened" if demo else
                    "no ALERT signals in this run; no case opened"),
        "requests": {"monitor": sum(c.requests_made for c in mon_clients),
                     "evidence": sum(c.requests_made for c in ev_clients)},
    }
    files.append(write_json(out_dir / "summary.json", summary))
    files.append(write_json(out_dir / "signals.json", signals))
    files.append(write_json(out_dir / "trace.json", tracer.export()))
    files.append(write_json(out_dir / "audit_log.json", store.audit()))
    files.append(write_json(out_dir / "request_log.json",
                            {"monitor": [r.to_dict() for c in mon_clients for r in c.request_log],
                             "evidence": [r.to_dict() for c in ev_clients for r in c.request_log]}))
    files += sorted(p for p in raw_dir.glob("*") if p.is_file()) if raw_dir.exists() else []
    man = build_manifest(run_id=run_id, experiment="E004_end_to_end", started_at=started,
                         config={"db": summary["db_path"], "backfill": a.backfill, "poll_budget": a.poll_budget,
                                 "evidence_budget": a.evidence_budget, "max_cases": a.max_cases,
                                 "demo_if_no_alert": a.demo_if_no_alert},
                         files=files, extra={"summary": {k: summary[k] for k in ("alerts", "cases", "outcome",
                                                                                   "requests", "tracing")}})
    mp = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(f"[e2e] {summary['outcome']}; planner={case_rows[0]['planner'] if case_rows else '-'}; "
          f"tracing={summary['tracing']['future_agi']}; requests={summary['requests']}")
    print(f"[e2e] state db: {summary['db_path']}   manifest: {mp.relative_to(REPO_ROOT).as_posix()}")
    return 0


# ---------------------------------------------------------------- subcommands
def cmd_monitor(a) -> int:
    db = StateDB(a.db)
    mon = _monitor(db, REPO_ROOT / "data" / "raw" / "monitor", a.backfill, a.poll_budget, [])
    if a.action == "poll":
        _print(mon.poll().to_dict())
    _print(mon.health())
    return 0


def cmd_signals(a) -> int:
    db = StateDB(a.db)
    h = a.height if a.height is not None else db.max_height()
    if h is None:
        print("no blocks ingested; run `monitor poll` first")
        return 1
    for s in compute_signals(db, h):
        print(f"{s.height} {s.name:<24} {s.status:<22} score={s.score} id={s.signal_id}")
    return 0


def cmd_investigate(a) -> int:
    db = StateDB(a.db)
    sig = db.signal(a.signal_id)
    if sig is None:
        print(f"signal {a.signal_id} not found; run `signals` first")
        return 1
    settings, inv = make_investigator(db, a.evidence_budget, [], load_sanctions())
    tracer = init_tracing(settings)
    row, files = investigate_and_open(db, inv, sig, tracer, REPO_ROOT / "results" / "raw" / "cli_investigations")
    tracer.flush()
    print(files[-1].read_text(encoding="utf-8"))
    return 0


def cmd_cases(a) -> int:
    store = CaseStore(StateDB(a.db))
    try:
        if a.action == "list":
            _print(store.list(a.status))
        elif a.action == "show":
            case = store.get(a.case_id)
            if case is None:
                raise CaseError(f"case {a.case_id} not found")
            print(f"status: {case['status']}")
            print(render_text(case["note"], case["verification"]))
        elif a.action == "audit":
            _print(store.audit(a.case_id))
        else:
            if not a.case_id:
                raise CaseError("CASE_ID is required")
            case = store.decide(a.case_id, {"approve": "approved", "dismiss": "dismissed"}[a.action],
                                a.analyst or "", a.reason or "")
            print(f"{case['case_id']} -> {case['status']} by {a.analyst}")
    except CaseError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_verify_tracing(a) -> int:
    from src.llm import load_settings

    report = verify_tracing(load_settings(), a.project)
    out = REPO_ROOT / "results" / "raw" / "tracing_checks" / f"{report['checked_at_utc'].replace(':', '')}.json"
    write_json(out, report)  # contains no secrets: key presence only
    _print(report)
    print(f"saved: {out.relative_to(REPO_ROOT).as_posix()}")
    return {"flushed": 0, "no_keys": 2, "disabled": 2}.get(report["result"], 1)


def cmd_verify_manifests(a) -> int:
    from src.provenance import audit_manifests

    r = audit_manifests()
    print(f"verified: {len(r['verified'])}")
    for s in r["superseded"]:
        print(f"superseded (documented, kept as recorded): {s['run_id']} -> {s['superseded_by']}: "
              f"{s['problems']} artefact(s) differ")
    for u in r["unexpected"]:
        print(f"UNEXPECTED: {u['run_id']}: {u['problems'][:3]}")
    return 1 if r["unexpected"] else 0


def cmd_ui(a) -> int:
    import uvicorn

    from src.ui.app import create_app

    if a.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("UI binding is restricted to loopback; remote deployment requires a reviewed TLS setup")
    live = None
    if a.live:
        if not a.demo:
            raise ValueError("--live runs only with --demo (read-only, no decisions)")
        live = _live_service()
    print(f"DOOMSDAYAI analyst UI on http://{a.host}:{a.port} ({'local read-only demo' if a.demo else 'authenticated analyst access'}"
          f"{'; bounded live runs at /live' if live else ''})")
    uvicorn.run(create_app(a.db, demo_mode=a.demo, live=live), host=a.host, port=a.port, log_level="warning",
                proxy_headers=False)
    return 0


LIVE_LEDGER = "data/state/live/ledger.jsonl"
LIVE_MAX_AUTH = 36  # three full runs per authorization; a person re-authorizes for more


def _live_service():
    from src.budget_ledger import BudgetLedger
    from src.live_mode import LiveLimits, LiveService
    from src.provenance import REPO_ROOT
    return LiveService(BudgetLedger(REPO_ROOT / LIVE_LEDGER), limits=LiveLimits.from_env())


def cmd_live_authorize(a) -> int:
    from src.budget_ledger import BudgetLedger
    from src.provenance import REPO_ROOT
    if not a.by or not 1 <= a.nvidia <= LIVE_MAX_AUTH:
        raise SystemExit(f"live-authorize needs --by NAME and 1 <= --nvidia <= {LIVE_MAX_AUTH}")
    print(json.dumps(BudgetLedger(REPO_ROOT / LIVE_LEDGER).authorize(
        a.by, {"nvidia_http_attempts": a.nvidia}, note=a.note or "bounded live mode"), indent=1))
    return 0


def cmd_serve_public(a) -> int:
    """Read-only curated demo for an approved hosted deployment (container). Refuses without explicit approval."""
    import os

    import uvicorn

    from src.ui.app import create_app
    if os.environ.get("DOOMSDAY_PUBLIC_DEPLOY_APPROVED") != "yes":
        raise SystemExit("serve-public refused: set DOOMSDAY_PUBLIC_DEPLOY_APPROVED=yes only after a person approves "
                         "the deployment. Nothing was started.")
    from src.ui.replay import CURATED_DBS
    dbs = a.db or [f"data/state/{d}" for d in CURATED_DBS]
    live = _live_service() if a.live else None
    uvicorn.run(create_app(dbs, demo_mode=True, public=True, live=live), host=a.host, port=a.port,
                log_level="warning", proxy_headers=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="doomsdayai", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)

    e = sub.add_parser("run-e2e", help="live end-to-end run with evidence manifest (E004)")
    e.add_argument("--db", default=None, help="state DB (default: a fresh data/state/<run>.sqlite)")
    e.add_argument("--backfill", type=int, default=8)
    e.add_argument("--poll-budget", type=int, default=40)
    e.add_argument("--evidence-budget", type=int, default=30)
    e.add_argument("--max-cases", type=int, default=3)
    e.add_argument("--demo-if-no-alert", action="store_true",
                   help="if no ALERT, open one clearly labelled demonstration case on the top non-alert signal")
    e.set_defaults(fn=run_e2e)

    m = sub.add_parser("monitor")
    m.add_argument("action", choices=["poll", "health"])
    m.add_argument("--db", default=str(DEFAULT_DB))
    m.add_argument("--backfill", type=int, default=8)
    m.add_argument("--poll-budget", type=int, default=40)
    m.set_defaults(fn=cmd_monitor)

    s = sub.add_parser("signals")
    s.add_argument("--db", default=str(DEFAULT_DB))
    s.add_argument("--height", type=int)
    s.set_defaults(fn=cmd_signals)

    i = sub.add_parser("investigate")
    i.add_argument("signal_id")
    i.add_argument("--db", default=str(DEFAULT_DB))
    i.add_argument("--evidence-budget", type=int, default=30)
    i.set_defaults(fn=cmd_investigate)

    c = sub.add_parser("cases")
    c.add_argument("action", choices=["list", "show", "audit", "approve", "dismiss"])
    c.add_argument("case_id", nargs="?")
    c.add_argument("--db", default=str(DEFAULT_DB))
    c.add_argument("--status")
    c.add_argument("--analyst")
    c.add_argument("--reason")
    c.set_defaults(fn=cmd_cases)

    t = sub.add_parser("verify-tracing", help="one-shot Future AGI tracing check (needs FI keys)")
    t.add_argument("--project", default=None)
    t.set_defaults(fn=cmd_verify_tracing)

    v = sub.add_parser("verify-manifests", help="re-hash every run manifest; documented superseded runs are listed")
    v.set_defaults(fn=cmd_verify_manifests)

    u = sub.add_parser("ui", help="analyst case queue and review UI (local)")
    u.add_argument("--db", action="append", required=True, help="state DB; repeat to show several")
    u.add_argument("--host", default="127.0.0.1")
    u.add_argument("--port", type=int, default=8000)
    u.add_argument("--demo", action="store_true", help="password-free loopback read-only demonstration")
    u.add_argument("--live", action="store_true", help="with --demo: bounded live runs of curated cases at /live")
    u.set_defaults(fn=cmd_ui)

    la = sub.add_parser("live-authorize", help="named-person budget for bounded live mode (LLM HTTP attempts)")
    la.add_argument("--by", required=True)
    la.add_argument("--nvidia", type=int, required=True)
    la.add_argument("--note", default="")
    la.set_defaults(fn=cmd_live_authorize)

    sp = sub.add_parser("serve-public", help="read-only curated demo for an APPROVED hosted deployment")
    sp.add_argument("--db", action="append", default=None)
    sp.add_argument("--host", default="0.0.0.0")
    sp.add_argument("--port", type=int, default=7860)
    sp.add_argument("--live", action="store_true")
    sp.set_defaults(fn=cmd_serve_public)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
