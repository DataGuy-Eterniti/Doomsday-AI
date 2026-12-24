"""Operational views over recorded execution data and a bounded, offline investigation action."""
from __future__ import annotations

import json
import threading
from contextlib import closing
from pathlib import Path

from fastapi import Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.investigator import Investigator
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.forensics.benford import CAVEAT
from src.observability.tracing import Tracer
from src.pipeline import load_sanctions
from src.provenance import REPO_ROOT, verify_manifest
from src.state import StateDB
from src.ui.security import require_csrf
from src.ui.console import OVERVIEW, RESEARCH, verified_research
from collections import Counter

NAV = [("overview", "Intelligence Overview"), ("monitor", "Blockchain Monitor"),
       ("alerts", "Risk Alerts"), ("/", "Investigations"), ("sanctions", "Sanctions Screening"),
       ("statistics", "Statistical Intelligence"), ("evaluations", "Future AGI Evaluations"),
       ("audit", "Audit and Evidence"), ("settings", "Settings")]

PAGE = """{% extends 'base' %}{% block body %}
<div class="pagehead"><div><h1>{{ title }}</h1><p>{{ description }}</p></div>{% if active=="overview" %}<a class="action" href="/">Open investigations →</a>{% endif %}</div>
{% if active=="overview" %}""" + OVERVIEW + """{% endif %}
{% if active=="statistics" %}""" + RESEARCH + """{% endif %}
{% for card in cards %}<section class="card"><h2>{{ card.title }}</h2><p>{{ card.note }}</p>
<div class="tablewrap"><table><tr>{% for col in card.columns %}<th>{{ col }}</th>{% endfor %}</tr>
{% for row in card.rows %}<tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
{% else %}<tr><td>No recorded results available.</td></tr>{% endfor %}</table></div></section>{% endfor %}
{% if alerts and demo_mode %}<div class="banner">Recorded alerts are viewable in demo mode. New investigations require authenticated analyst mode.</div>{% elif alerts %}<div class="card"><h2>Open an investigation from recorded evidence</h2>
<p>Uses the deterministic planner and locally recorded evidence. Missing evidence causes abstention. No model or network expenditure.</p>
{% for a in alerts %}<form method="post" action="/alerts/investigate">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="database" value="{{ a.database }}">
<input type="hidden" name="signal_id" value="{{ a.signal_id }}"><button>{{ a.height }} · {{ a.name }} · Investigate historical record</button></form>{% endfor %}</div>{% endif %}
{% if caveat %}<div class="banner">{{ caveat }}</div>{% endif %}
{% endblock %}"""


def _llm_claim_stats(case: dict) -> dict:
    """How many claims an LLM wrote for this case, and how many the verifier let through. Read from the case record."""
    ver, memory, planner = case["verification"] or {}, case["memory"] or {}, case["planner"] or ""
    checked = verified = None
    logged = [e for e in memory.get("planner_log") or [] if e.get("kind") == "llm_claims_checked" and "claims_total" in e]
    if logged:   # compiled mode: the LLM's own claims are measured separately and never used
        checked, verified = logged[-1]["claims_total"], logged[-1]["claims_verified"]
    elif planner.startswith("llm:"):   # the LLM wrote the case claims directly
        checked, verified = ver.get("claims_total", 0), ver.get("claims_verified", 0)
    bad = {r.get("claim_id") for r in ver.get("results", []) if r.get("outcome") != "VERIFIED"}
    in_note = sum(1 for c in (case["note"] or {}).get("claims", []) if c.get("id") in bad)
    return {"llm_checked": checked, "llm_verified": verified, "unverified_in_note": in_note}


def _e005(s):
    v = s["verifier"]
    return (f"{v['reject_detected']}/{v['reject_total']} faulty notes caught · "
            f"{v['false_rejects_on_good_or_abstain']}/{v['good_or_abstain_total']} good notes rejected")


def _e006(s):
    return f"{s['correct']}/{s['scenario_count']} scenarios correct" if "correct" in s else str(s["verifier"]["accuracy"])


def _rate(x):
    return f"{x['tp']}/{x['tp'] + x['fn']} caught, {x['fp']}/{x['fp'] + x['tn']} false alarms"


def _e014(s):
    f = s["frozen_set"]
    return f"Before: {_rate(f['before'])} · after: {_rate(f['after'])}"


def _e015(s):
    arms = s["aggregate"]["by_arm"]
    d, l = arms["deterministic"], arms["llm"]
    return (f"Deterministic {d['final_pass']}/{d['attempted']} passed · live LLM {l['final_pass']}/{l['attempted']} passed, "
            f"{l['llm_claims_verified']}/{l['llm_claims_written']} own claims verified, {l['fallback']} fallbacks · "
            f"unsupported claims in final notes: {d['unsupported_claims_in_final_notes'] + l['unsupported_claims_in_final_notes']}")


EVAL_SUITES = [
    ("E015", "Live agent reliability (frozen protocol)",
     "Real signals; deterministic planner versus live free-tier LLM. Failures are kept.", _e015),
    ("E014", "Assertion checker: ownership, intent, speculation",
     "Frozen set of 57 statements written by the same AI tool that wrote the checker, so the result is author-coupled.", _e014),
    ("E005", "Hallucination evaluation set",
     "Synthetic faulty and good notes checked by the deterministic verifier; local Future AGI SDK checks recorded alongside.", _e005),
    ("E006", "Held-out scenarios",
     "AI-drafted under user authorization; independent human review is still pending, so results are provisional.", _e006),
    ("E011", "Local metric calibration",
     "Calibration of local Future AGI metrics. Hosted tracing has not been verified.", lambda s: "See recorded calibration results"),
]


def register_dashboard(app, paths, env):
    env.loader.mapping["dashboard"] = PAGE
    env.globals["navigation"] = NAV
    investigation_lock = threading.Lock()

    def source_label(path, index: int) -> str:
        stem = Path(str(path)).stem
        kinds = {"E004": "Live end-to-end run", "E008": "Sanctions screening case", "E009": "Block backfill",
                 "E010": "Live LLM investigation", "E015": "Reliability study"}
        run = stem.split("-E0")[0] if stem[:4] in kinds else ""
        return f"{kinds[stem[:4]]} · {run}" if run else f"Source {index + 1}"

    @app.get("/workspace/{section}", response_class=HTMLResponse)
    def workspace(section: str):
        titles = dict(NAV)
        if section not in titles:
            raise HTTPException(404)
        cards, alerts = [], []
        blocks, signal_index, case_index, all_signals, source_rows = {}, {}, {}, set(), []
        def card(title, columns, rows, note=""):
            cards.append(dict(title=title, columns=columns, rows=rows, note=note))
        for index, path in enumerate(paths):
            with closing(StateDB(path)) as db:
                name = source_label(path, index)
                if section == "overview":
                    for block in db.query("SELECT hash,height,tx_count FROM blocks WHERE verified=1"):
                        blocks[block["hash"]] = block
                    for signal in db.query("SELECT signal_id,name,status FROM signals"):
                        all_signals.add(signal["signal_id"])
                        if signal["status"] in ("ALERT", "SCREENING_HIT"):
                            signal_index[signal["signal_id"]] = signal
                    store = CaseStore(db)
                    for row in store.list():
                        c = store.get(row["case_id"])
                        note, ver = c["note"], c["verification"]
                        sig = db.signal(c["signal_id"]) or {}
                        case_index[c["case_id"]] = dict(id=c["case_id"], signal=str(sig.get("name", "Signal")).replace("_"," "),
                            height=note.get("height"), status=c["status"], verified=ver.get("claims_verified",0),
                            total=ver.get("claims_total",0), evaluated=(note.get("evaluations") or {}).get("status")=="completed",
                            created=c["created_at"], **_llm_claim_stats(c))
                    source_rows.append([name, len(db.heights()), len(CaseStore(db).list("pending")),
                        db.one("SELECT COUNT(*) AS n FROM signals WHERE status='ALERT'")["n"],
                        db.one("SELECT COUNT(*) AS n FROM signals WHERE status='SCREENING_HIT'")["n"]])
                elif section == "monitor":
                    card(name, ["Height", "Source at ingestion", "Ingested UTC", "Transactions", "Verified"],
                         [[r[k] for k in ("height", "source", "ingested_at", "tx_count", "verified")]
                          for r in db.query("SELECT * FROM blocks ORDER BY height DESC LIMIT 50")],
                         "Live polling runs through the bounded local CLI. These are stored results, not a current live feed.")
                elif section in ("alerts", "sanctions", "statistics"):
                    signals = [json.loads(r["payload"]) for r in db.query("SELECT payload FROM signals ORDER BY height DESC LIMIT 500")]
                    if section == "sanctions":
                        signals = [s for s in signals if s["name"] == "sanctions_screening"]
                    elif section == "statistics":
                        signals = [s for s in signals if s["name"] != "sanctions_screening"]
                    else:
                        signals = [s for s in signals if s["status"] in ("ALERT", "SCREENING_HIT")]
                        alerts.extend(dict(s, database=index) for s in signals[:50])
                    card(name, ["Height", "Signal", "Status", "Score", "Sample size", "Evidence / applicability"],
                         [[s["height"], s["name"], s["status"], s.get("score"), s.get("sample_size"),
                           s.get("explanation", "") + " Applicability: " + str(s.get("evidence", {}).get("applicability", "see cohort evidence"))]
                          for s in signals], "An alert or screening hit is for analyst review; it does not establish wrongdoing.")
                elif section == "audit":
                    card(name, ["UTC", "Case", "Actor", "Action", "Reason"],
                         [[r[k] for k in ("ts", "case_id", "actor", "action", "reason")]
                          for r in db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100")])
        if section == "evaluations":
            superseded = {e["run_id"]: e.get("reason", "") for e in json.loads(
                (REPO_ROOT / "data/manifests/SUPERSEDED.json").read_text()).get("superseded", [])}
            for prefix, title, note, outcome in EVAL_SUITES:
                rows = []
                for p in sorted((REPO_ROOT / "data/manifests").glob(prefix + "-*.json"), reverse=True)[:6]:
                    m = json.loads(p.read_text())
                    if verify_manifest(m):
                        rows.append([m["run_id"], "Integrity check failed", "Unavailable"])
                        continue
                    summary = dict(m.get("summary", {}))
                    for art in m["artefacts"]:
                        if art["path"].endswith("summary.json"):
                            summary = json.loads((REPO_ROOT / art["path"]).read_text())
                    try:
                        value = outcome(summary)
                    except (KeyError, TypeError, ZeroDivisionError):
                        value = "See recorded results"
                    status = "Superseded" if m["run_id"] in superseded else "Current"
                    rows.append([m["run_id"], summary.get("label", "-"), value, status])
                if rows:
                    card(title, ["Run", "Label", "Outcome", "Status"], rows, note)
        if section == "settings":
            card("Access and budgets", ["Setting", "Value"], [
                ["Authentication", "Password-free local read-only demo" if app.state.demo_mode else "Required for all evidence and analyst actions"],
                ["Decision identity", "Disabled in demo" if app.state.demo_mode else "Authenticated analyst; cannot be supplied by form"],
                ["UI inference", "Disabled; deterministic historical investigations only"],
                ["Public access", "Restricted landing page and health only"],
                ["Download authorization", "No new backfill authorized"],
                ["Deployment", "Local only; no deployment authorized"]])
        if source_rows:
            card("Data sources", ["Source", "Recorded blocks", "Pending cases", "Alert signals", "Screening hits"], source_rows,
                 "Counts are per source; overlapping sources are not summed.")
        series = sorted(blocks.values(), key=lambda b: b["height"])[-24:]
        max_tx = max((b["tx_count"] for b in series), default=0)
        for b in series:
            b["pct"] = round(b["tx_count"] / max(max_tx, 1) * 100, 2)
        counts = Counter(s["name"].replace("_", " ") for s in signal_index.values())
        cases = sorted(case_index.values(), key=lambda c: c["created"], reverse=True)
        overview = dict(metrics=[
            ("Verified blocks", len(blocks), "Distinct recorded block hashes"),
            ("Alert signals", len(signal_index), "Distinct alerts + screening matches"),
            ("Pending cases", sum(c["status"]=="pending" for c in cases), "Awaiting human review"),
            ("Verified claims", sum(c["verified"] for c in cases), "Across distinct recorded cases")],
            blocks=series, max_tx=max_tx,
            signals=[dict(name=n,count=v,pct=round(v/max(counts.values())*100,2)) for n,v in counts.most_common()],
            cases=cases[:6], evaluated=sum(c["evaluated"] for c in cases),
            verified=sum(c["verified"] for c in cases), claims=sum(c["total"] for c in cases),
            funnel=[("Verified blocks", len(blocks), ""), ("Signals computed", len(all_signals), ""),
                    ("Alerts and screening hits", len(signal_index), "hot"), ("Cases opened", len(cases), ""),
                    ("Awaiting analyst", sum(c["status"] == "pending" for c in cases), "hot"),
                    ("Human decisions", sum(c["status"] in ("approved", "dismissed") for c in cases), "human")],
            llm_cases=sum(c["llm_checked"] is not None for c in cases),
            llm_checked=sum(c["llm_checked"] or 0 for c in cases),
            llm_blocked=sum((c["llm_checked"] or 0) - (c["llm_verified"] or 0) for c in cases),
            unverified_in_notes=sum(c["unverified_in_note"] for c in cases))
        return env.get_template("dashboard").render(title=titles[section],
            description="Recorded activity: blockchain intelligence and evidence-backed investigations.",
            active=section, demo_mode=app.state.demo_mode, overview=overview,
            research=verified_research() if section=="statistics" else [],
            cards=cards, alerts=alerts, csrf_token=app.state.csrf_token, caveat=CAVEAT if section == "statistics" else "")

    @app.post("/alerts/investigate")
    def investigate(request: Request, database: int = Form(...), signal_id: str = Form(..., max_length=160), csrf_token: str = Form("")):
        require_csrf(request, csrf_token)
        if database < 0 or database >= len(paths):
            raise HTTPException(400, "Unknown data source")
        if not investigation_lock.acquire(blocking=False):
            raise HTTPException(429, "An investigation is already running")
        try:
            with closing(StateDB(paths[database])) as db:
                signal = db.signal(signal_id)
                if not signal or signal["status"] not in ("ALERT", "SCREENING_HIT"):
                    raise HTTPException(400, "A recorded alert or screening hit is required")
                existing = db.one("SELECT case_id FROM cases WHERE signal_id=? ORDER BY created_at LIMIT 1", (signal_id,))
                if existing:
                    return RedirectResponse(f"/cases/{existing['case_id']}", 303)
                client = RecordedClient(db)
                store = RecordedEvidenceStore(db, client_factory=lambda: client)
                # Historical replay must not pretend to refresh mutable address information from the network.
                inv = Investigator(lambda mem, tr: ToolRegistry(db, store, mem, tr, sanctions=load_sanctions()), provider=None)
                result = inv.investigate(signal, Tracer())
                result.final_note["data_mode"] = "historical_replay"
                result.final_note["demonstration"] = "Historical replay using locally recorded evidence; no live refresh or LLM execution."
                cases = CaseStore(db)
                cases.create(result.case_id, signal_id, signal["block_hash"], result.final_note, result.verification, result.memory, result.planner)
                cases._audit(result.case_id, request.state.actor, "historical_investigation_requested", None, "pending", "Authenticated local analyst request", result.final_note)
                db.commit()
                return RedirectResponse(f"/cases/{result.case_id}", 303)
        finally:
            investigation_lock.release()
