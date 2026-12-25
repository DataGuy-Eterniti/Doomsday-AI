"""Workspace sections over recorded execution data, search, and a bounded offline investigation action.

Every figure on these pages is read from a stored state database or a checksummed result; nothing is computed
from live network data, and recorded activity is always labelled as recorded.
"""
from __future__ import annotations

import json
import re
import threading
from collections import Counter
from contextlib import closing
from pathlib import Path

from fastapi import Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from src.agents.investigator import Investigator
from src.agents.recorded import RecordedClient, RecordedEvidenceStore
from src.agents.tools import ToolRegistry
from src.compliance.cases import CaseStore
from src.forensics.benford import CAVEAT
from src.observability.tracing import Tracer
from src.pipeline import load_sanctions
from src.provenance import REPO_ROOT, verify_manifest
from src.state import StateDB
from src.ui.console import OVERVIEW, RESEARCH, verified_research
from src.ui.security import require_csrf

SECTIONS = {
    "overview": ("Overview", "What is being monitored, what needs investigation, what has been verified and what "
                             "needs a human decision."),
    "monitoring": ("Monitoring", "Recorded Bitcoin blocks and the signals computed on them. Alerts and sanctions "
                                 "screening hits are the starting points for investigations."),
    "screening": ("Sanctions screening", "Exact matches between addresses in a block and addresses published on the "
                                         "OFAC SDN list. A match is for qualified analyst review, never a finding."),
    "analytics": ("Analytics", "Statistical signals, Benford and digit-profile analysis, and the research evidence "
                               "behind them."),
    "evaluations": ("AI Evaluations", "How the agent's work is checked: claim verification, hallucination control and "
                                      "every recorded evaluation run, including failures and superseded runs."),
    "audit": ("Audit", "Append-only record of case creation and named analyst decisions."),
    "settings": ("Settings", "Access, budgets and deployment state of this workspace."),
}
# Earlier section URLs stay valid: they redirect to the section that now holds their content.
LEGACY = {"monitor": "/workspace/monitoring", "alerts": "/workspace/monitoring#alerts",
          "sanctions": "/workspace/screening", "statistics": "/workspace/analytics"}
from src.ui.terminology import card_view, case_title
ALERT_STATUSES = ("ALERT", "SCREENING_HIT")

PAGE = """{% extends 'base' %}{% block body %}
{% if active != "overview" %}<div class="pagehead"><div><p class="eyebrow">{{ nav_group_of.get(active, '') }}</p><h1>{{ title }}</h1><p>{{ description }}</p></div>
{% if active=="monitoring" %}<a class="action" href="/">Open investigations →</a>{% endif %}</div>{% endif %}
{% if active=="overview" %}""" + OVERVIEW + """{% endif %}
{% if active=="monitoring" %}
<div class="banner">Recorded activity from stored runs. This page is not a live feed; live polling runs only through the bounded command-line monitor.</div>
<div class="split"><section class="card"><div class="sectionhead"><h2>Recorded blockchain activity</h2><span class="meta">Transactions per verified block</span></div>
{% if overview.blocks %}<div class="chart" role="img" aria-label="Recorded transaction count by block">{% for b in overview.blocks %}<div class="column" title="Block {{ b.height }}: {{ b.tx_count }} transactions"><i style="height:{{ b.pct }}%"></i></div>{% endfor %}</div><div class="chartlabels"><span>Block {{ overview.blocks[0].height }}</span><span>Peak {{ overview.max_tx }} transactions</span><span>Block {{ overview.blocks[-1].height }}</span></div>{% else %}<p class="muted">No recorded blocks.</p>{% endif %}</section>
<section class="card"><div class="sectionhead"><h2>Signals for review</h2><span class="meta">Alerts and screening hits</span></div>
{% for s in overview.signals %}<div class="signalrow"><span>{{ s.name }}</span><b>{{ s.count }}</b><span class="track"><i style="width:{{ s.pct }}%"></i></span></div>{% else %}<p class="muted">No alerts recorded.</p>{% endfor %}</section></div>
<section class="card" id="alerts" style="margin-top:20px"><div class="sectionhead"><h2>Alerts and screening hits</h2><span class="meta">{{ alert_rows|length }} distinct signals · each is a starting point for review, not a finding</span></div>
<div class="tablewrap"><table><tr><th>Block</th><th>Signal</th><th>Status</th><th>Score</th><th>Case</th></tr>
{% for a in alert_rows %}<tr><td>{{ a.height }}</td><td>{{ a.title }}<br><span class="meta mono">{{ a.name }}</span></td><td><span class="tone tone-warn">{{ 'screening match · review' if a.status=='SCREENING_HIT' else 'alert · review' }}</span></td><td>{{ a.score if a.score is not none else '–' }}</td>
<td>{% if a.case %}<a class="textlink" href="/cases/{{ a.case }}">Open case</a>{% else %}<span class="muted">Not investigated</span>{% endif %}</td></tr>{% else %}<tr><td colspan="5">No alerts recorded.</td></tr>{% endfor %}</table></div></section>
{% endif %}
{% if active=="analytics" %}<section class="card"><div class="sectionhead"><h2>Signal distribution</h2><span class="meta">Alerts and screening hits by signal type, distinct signals across stored runs</span></div>
{% for s in overview.signals %}<div class="signalrow"><span>{{ s.name }}</span><b>{{ s.count }}</b><span class="track"><i style="width:{{ s.pct }}%"></i></span></div>{% else %}<p class="muted">No alerts recorded.</p>{% endfor %}</section>""" + RESEARCH + """{% endif %}
{% if active=="evaluations" %}<section class="card"><div class="sectionhead"><h2>Hallucination control</h2><span class="meta">Across stored cases</span></div>
<div class="shield"><div><b>{{ overview.llm_checked }}</b><span>claims written by a live model, re-checked against source</span></div>
<div class="blocked"><b>{{ overview.llm_blocked }}</b><span>rejected by the verifier</span></div>
<div class="{{ 'zero' if overview.unverified_in_notes == 0 else 'blocked' }}"><b>{{ overview.unverified_in_notes }}</b><span>unverified claims in a final case</span></div></div>
<div class="proof"><span><b>{{ overview.verified }}/{{ overview.claims }}</b> case claims verified</span><span><b>{{ overview.evaluated }}</b> cases with local Future AGI SDK checks</span></div></section>
<section class="card"><div class="sectionhead"><h2>Future AGI hosted tracing and evaluation</h2><span class="badge {{ 'passed' if hosted.verified else 'pending' }}">{{ hosted.status }}</span></div><p>{{ hosted.detail }}</p>
{% if hosted.rows %}<div class="tablewrap"><table><tr><th>Item</th><th>Value</th></tr>{% for k, v in hosted.rows %}<tr><td>{{ k }}</td><td class="mono">{{ v }}</td></tr>{% endfor %}</table></div>{% endif %}
{% if hosted.evals %}<h3 style="margin-top:16px">Hosted evaluation vs deterministic verifier</h3><div class="tablewrap"><table><tr><th>Assessment</th><th>Deterministic verifier</th><th>Hosted {{ hosted.eval_name }}</th><th>Evaluator's reason</th></tr>
{% for e in hosted.evals %}<tr><td>{{ e.label }}</td><td><span class="badge {{ 'passed' if e.deterministic_passed else 'failed' }}">{{ 'passed' if e.deterministic_passed else 'rejected' }}</span></td>
<td>{% if e.ok %}<span class="badge {{ 'passed' if e.passed else 'failed' }}">{{ 'pass' if e.passed else 'fail' }}</span><br><span class="mono meta">{{ e.eval_id }}</span>{% else %}<span class="badge failed">error</span> {{ e.error }}{% endif %}</td><td>{{ e.reason }}</td></tr>{% endfor %}</table></div>
{% if hosted.finding %}<p class="banner warnbanner" style="margin-top:12px">{{ hosted.finding }}</p>{% endif %}{% endif %}
{% if e021 %}<h3 style="margin-top:22px">E021: verifier fix and complete evidence context, measured separately</h3>
<p class="meta">Same two notes as above. Deterministic cells are offline ({{ e021.analysis_run }}); hosted cells are {{ e021.hosted_run or 'not run' }} with the verified screening result added to the context.</p>
<div class="tablewrap"><table><tr><th>Assessment</th><th>Old verifier</th><th>New verifier, claims only</th><th>New verifier, with verified screening claim</th><th>Hosted, claims-only context (E020)</th><th>Hosted, complete context (E021)</th></tr>
{% for r in e021.rows %}<tr><td>{{ r.label }}</td>{% for c in r.cells %}<td>{% if c is none %}<span class="meta">not run</span>{% else %}<span class="badge {{ 'passed' if c else 'failed' }}">{{ 'pass' if c else 'fail' }}</span>{% endif %}</td>{% endfor %}</tr>{% endfor %}</table></div>
<ul class="meta">{% for line in e021.notes %}<li>{{ line }}</li>{% endfor %}</ul>{% endif %}</section>{% endif %}
{% for card in cards %}<section class="card"{% if loop.first and active not in ('monitoring','evaluations') %}{% else %} style="margin-top:20px"{% endif %}><h2>{{ card.title }}</h2>{% if card.note %}<p class="meta">{{ card.note }}</p>{% endif %}
<div class="tablewrap"><table><tr>{% for col in card.columns %}<th>{{ col }}</th>{% endfor %}</tr>
{% for row in card.rows %}<tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
{% else %}<tr><td>No recorded results available.</td></tr>{% endfor %}</table></div></section>{% endfor %}
{% if active=="monitoring" %}{% if alerts and demo_mode %}<div class="banner" style="margin-top:20px">Opening a new investigation requires authenticated analyst mode; this demo is read-only.</div>{% elif alerts %}<div class="card" style="margin-top:20px"><h2>Open an investigation from recorded evidence</h2>
<p>Uses the deterministic planner and locally recorded evidence. Missing evidence causes abstention. No model or network use.</p>
{% for a in alerts %}<form method="post" action="/alerts/investigate">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="database" value="{{ a.database }}">
<input type="hidden" name="signal_id" value="{{ a.signal_id }}"><button>{{ a.height }} · {{ a.title }} · Investigate historical record</button></form>{% endfor %}</div>{% endif %}{% endif %}
{% if active=="screening" %}<div class="banner" style="margin-top:20px">An exact address match with the OFAC SDN list requires qualified interpretation. The listing may postdate the transaction, addresses can be shared, and a match is never a determination that anyone acted unlawfully.</div>{% endif %}
{% if caveat %}<div class="banner" style="margin-top:20px">{{ caveat }}</div>{% endif %}
{% endblock %}"""

SEARCH = """{% extends 'base' %}{% block body %}
<div class="pagehead"><div><p class="eyebrow">Search</p><h1>{% if query %}Results for “{{ query }}”{% else %}Search{% endif %}</h1>
<p>Searches stored cases, blocks, signals and every transaction or address cited by a verified claim. Recorded data only.</p></div></div>
{% if note %}<div class="banner">{{ note }}</div>{% endif %}
<section class="card"><ul class="results">{% for r in results %}<li><span class="pill">{{ r.kind }}</span> <a class="textlink" href="{{ r.href }}">{{ r.label }}</a><div class="meta">{{ r.detail }}</div></li>
{% else %}<li class="muted">{{ 'No matches in the stored data.' if query else 'Enter a case id, block height, block hash, txid, address or signal name.' }}</li>{% endfor %}</ul></section>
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


def _e018(s):
    a = s["acceptance"]
    return (f"LLM success {a['A3_llm_success']['value']} as frozen (11/18 when verification is also required, "
            f"E019 analysis) · fallbacks {a['A4_fallbacks']['value']} · controls abstaining "
            f"{a['A2_control_abstention']['insufficient']} and {a['A2_control_abstention']['normal']} · "
            f"unsupported claims in final notes {a['A1_unsupported_claims']['value']}")


def _e019(s):
    r = s["revision"]
    return (f"Offline only: {r['first_verification_reproduced_offline']}/{r['failed_first_verification']} E018 failures "
            f"reproduced; recorded revision fixed {r['recorded_revision_fixed']}/{r['failed_first_verification']}; "
            f"guided revision passes the unchanged verifier in {r['simulated_guided_narrative_passes']}/"
            f"{r['failed_first_verification']} simulated cases (no inference). Live E019 not run.")


EVAL_SUITES = [
    ("E019", "Revision and outcome corrections (offline analysis)",
     "Re-verification of every recorded E018 revision failure; simulated compliance is not model behaviour.", _e019),
    ("E018", "Corrected agent, live reliability (frozen protocol)",
     "Live free-tier LLM against the deterministic planner on 16 targets, 6 never seen before. Failures are kept.", _e018),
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


def hosted_status() -> dict:
    """State of the hosted Future AGI integration, read from the newest verified E020 manifest only."""
    for p in sorted((REPO_ROOT / "data/manifests").glob("E020-*.json"), reverse=True):
        m = json.loads(p.read_text(encoding="utf-8"))
        if verify_manifest(m):
            continue
        s = m.get("summary", {})
        if not s.get("hosted"):
            continue
        run = s.get("confirms_run") or m["run_id"]
        rows = [("Run", run), ("Project", s.get("project", "-")), ("Session id", s.get("session_id", "-")),
                ("Trace id", s.get("trace_id", "-")), ("Spans sent", s.get("spans_sent", "-")),
                ("Hosted evaluations", s.get("hosted_evaluations", "-"))]
        if s.get("ui_confirmed"):
            rows.append(("Confirmed in Future AGI UI by", f"{s.get('ui_confirmed_by')} at {s.get('ui_confirmed_at_utc')}"))
        if s.get("credits_used") is not None:
            rows.append(("AI credits used (read from the account)", s["credits_used"]))
        evals, details = [], {}
        raw = REPO_ROOT / "results/e020_futureagi_integration" / run / "hosted_evaluations.json"
        if raw.exists():
            details = json.loads(raw.read_text(encoding="utf-8"))
        deterministic = {"rejected": False, "corrected": True}   # re-checked by E020 before sending
        for label in ("rejected", "corrected"):
            e = (s.get("evaluations") or {}).get(label)
            if e is None:
                continue
            evals.append({"label": {"rejected": "Original (rejected by verifier)",
                                    "corrected": "Revised (accepted by verifier)"}[label],
                          "deterministic_passed": deterministic[label], "ok": e.get("ok"), "passed": e.get("passed"),
                          "eval_id": e.get("eval_id") or "-", "error": e.get("error"),
                          "reason": (details.get(label) or {}).get("reason", "")})
        finding = ""
        disagree = [e for e in evals if e["ok"] and bool(e["passed"]) != e["deterministic_passed"]]
        if disagree:
            finding = ("The hosted evaluator disagreed with the deterministic verifier on: "
                       + ", ".join(e["label"].lower() for e in disagree)
                       + ". Recorded as found; see the E020 entry in research/experiment_log.md.")
        confirmed = bool(s.get("ui_confirmed"))
        return {"verified": confirmed, "status": "Received in Future AGI" if confirmed else "Sent; awaiting UI check",
                "detail": s.get("detail", ""), "rows": rows, "evals": evals, "finding": finding,
                "eval_name": "detect_hallucination"}
    return {"verified": False, "status": "Not yet run",
            "detail": "Hosted tracing and hosted evaluation are prepared (experiments.e020_futureagi_integration) and "
                      "run only after explicit authorization. Until a run is recorded and confirmed in the Future AGI "
                      "UI, every evaluation shown here is local.", "rows": [], "evals": []}


def e021_status() -> dict:
    """E021 attribution table, read only from verified E021 manifests."""
    analysis = hosted = None
    for p in sorted((REPO_ROOT / "data/manifests").glob("E021-*.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        if verify_manifest(m):
            continue
        if m.get("experiment") == "E021_offline_analysis":
            analysis = m
        elif m.get("experiment") == "E021_hosted_context":
            hosted = m
    if analysis is None:
        return {}
    att = json.loads((REPO_ROOT / "results/e021_screening_verification" / analysis["run_id"] / "attribution.json")
                     .read_text(encoding="utf-8"))
    hres = (hosted or {}).get("summary", {}).get("evaluations", {})
    rows = []
    for key, label in (("original", "Original (with \"No sanctions violation indicated.\")"),
                       ("revised", "Revised (accepted by the old verifier)")):
        c = att["cells"][key]
        h = hres.get(key) or {}
        rows.append({"label": label, "cells": [
            c["old_verifier"]["passed"], c["new_verifier_claims_only"]["passed"],
            c["new_verifier_complete_evidence"]["passed"], c["hosted_claims_only_context_E020"]["passed"],
            h.get("passed") if h.get("ok") else None]})
    sweep = analysis["summary"]["sweep"]
    notes = [f"Sweep of {sweep.get('notes', 0)} stored notes: {sweep.get('notes_flagged', 0)} contain screening "
             f"statements without verified screening evidence (candidates; a manual pass found a few false positives).",
             "The new verifier rejects compliance language ('No sanctions violation indicated.') even with a verified "
             "no-match; the hosted evaluator passed that note once the no-match was in its context.",
             "Pre-registered hosted criteria H2a and H2b were both not met; results are shown as returned."]
    return {"analysis_run": analysis["run_id"], "hosted_run": (hosted or {}).get("run_id"), "rows": rows,
            "notes": notes}


def register_dashboard(app, paths, env):
    env.loader.mapping["dashboard"] = PAGE
    env.loader.mapping["search"] = SEARCH
    investigation_lock = threading.Lock()

    def source_label(path, index: int) -> str:
        stem = Path(str(path)).stem
        kinds = {"E004": "Live end-to-end run", "E008": "Sanctions screening case", "E009": "Block backfill",
                 "E010": "Live LLM investigation", "E015": "Reliability study", "E018": "Reliability study"}
        run = stem.split("-E0")[0] if stem[:4] in kinds else ""
        return f"{kinds[stem[:4]]} · {run}" if run else f"Source {index + 1}"

    def collect() -> dict:
        """Distinct blocks, signals and cases across every stored database (copies are counted once)."""
        blocks, signals, cases, sources = {}, {}, {}, []
        for index, path in enumerate(paths):
            with closing(StateDB(path)) as db:
                for block in db.query("SELECT hash,height,tx_count FROM blocks WHERE verified=1"):
                    blocks[block["hash"]] = dict(block)
                for row in db.query("SELECT payload FROM signals"):
                    s = json.loads(row["payload"])
                    signals.setdefault(s["signal_id"], dict(s, database=index))
                store = CaseStore(db)
                for row in store.list():
                    if row["case_id"] in cases:
                        continue
                    c = store.get(row["case_id"])
                    note, ver = c["note"], c["verification"]
                    sig = db.signal(c["signal_id"]) or {}
                    cases[c["case_id"]] = dict(
                        id=c["case_id"], signal_id=c["signal_id"], signal=str(sig.get("name", "Signal")).replace("_", " "),
                        height=note.get("height"), status=c["status"], verified=ver.get("claims_verified", 0),
                        total=ver.get("claims_total", 0), passed=bool(ver.get("passed")),
                        headline=note.get("headline", ""),
                        tools=len((c["memory"] or {}).get("steps") or []),
                        evaluated=(note.get("evaluations") or {}).get("status") == "completed",
                        created=c["created_at"], title=case_title(sig),
                        card=card_view(c, sig, f"/cases/{c['case_id']}"), **_llm_claim_stats(c))
                sources.append([source_label(path, index), len(db.heights()), len(store.list("pending")),
                                db.one("SELECT COUNT(*) AS n FROM signals WHERE status='ALERT'")["n"],
                                db.one("SELECT COUNT(*) AS n FROM signals WHERE status='SCREENING_HIT'")["n"]])
        return {"blocks": blocks, "signals": signals, "cases": cases, "sources": sources}

    def summarise(data: dict) -> dict:
        blocks, signals = data["blocks"], data["signals"]
        cases = sorted(data["cases"].values(), key=lambda c: c["created"], reverse=True)
        alerts = {k: s for k, s in signals.items() if s["status"] in ALERT_STATUSES}
        series = sorted(blocks.values(), key=lambda b: b["height"])[-24:]
        max_tx = max((b["tx_count"] for b in series), default=0)
        for b in series:
            b["pct"] = round(b["tx_count"] / max(max_tx, 1) * 100, 2)
        counts = Counter(case_title(s) for s in alerts.values())
        heights = [b["height"] for b in blocks.values()]
        pending = [c for c in cases if c["status"] == "pending"]
        return dict(
            blocks=series, max_tx=max_tx, block_count=len(blocks),
            height_lo=min(heights, default=None), height_hi=max(heights, default=None),
            signal_count=len(signals), alert_count=len(alerts),
            hit_count=sum(s["status"] == "SCREENING_HIT" for s in alerts.values()),
            signals=[dict(name=n, count=v, pct=round(v / max(counts.values()) * 100, 2)) for n, v in counts.most_common()],
            cases=cases[:6], case_count=len(cases), pending=pending, pending_count=len(pending),
            decided=sum(c["status"] in ("approved", "dismissed") for c in cases),
            passed_cases=sum(c["passed"] for c in cases), tool_calls=sum(c["tools"] for c in cases),
            evaluated=sum(c["evaluated"] for c in cases),
            verified=sum(c["verified"] for c in cases), claims=sum(c["total"] for c in cases),
            sources=len(paths),
            llm_checked=sum(c["llm_checked"] or 0 for c in cases),
            llm_blocked=sum((c["llm_checked"] or 0) - (c["llm_verified"] or 0) for c in cases),
            unverified_in_notes=sum(c["unverified_in_note"] for c in cases))

    @app.get("/workspace/{section}", response_class=HTMLResponse)
    def workspace(section: str):
        if section in LEGACY:
            return RedirectResponse(LEGACY[section], status_code=307)
        if section not in SECTIONS:
            raise HTTPException(404)
        cards, alerts, alert_rows = [], [], []

        def card(title, columns, rows, note=""):
            cards.append(dict(title=title, columns=columns, rows=rows, note=note))
        data = collect()
        overview = summarise(data)
        if section == "monitoring":
            case_of = {c["signal_id"]: c["id"] for c in data["cases"].values()}
            alert_rows = sorted(({**s, "case": case_of.get(s["signal_id"]), "title": case_title(s)}
                                 for s in data["signals"].values()
                                 if s["status"] in ALERT_STATUSES), key=lambda s: (-s["height"], s["name"]))
            alerts = [s for s in alert_rows if not s["case"]][:50]
        for index, path in enumerate(paths):
            with closing(StateDB(path)) as db:
                name = source_label(path, index)
                if section == "monitoring":
                    card(f"Recorded blocks · {name}", ["Height", "Source at ingestion", "Ingested UTC", "Transactions", "Verified"],
                         [[r[k] for k in ("height", "source", "ingested_at", "tx_count", "verified")]
                          for r in db.query("SELECT * FROM blocks ORDER BY height DESC LIMIT 50")],
                         "Stored results from this run, not a current feed.")
                elif section in ("screening", "analytics"):
                    signals = [json.loads(r["payload"]) for r in db.query("SELECT payload FROM signals ORDER BY height DESC LIMIT 500")]
                    signals = [s for s in signals if (s["name"] == "sanctions_screening") == (section == "screening")]
                    if not signals:
                        continue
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
                        rows.append([m["run_id"], "Integrity check failed", "Unavailable", "-"])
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
                    rows.append([m["run_id"], summary.get("label", m.get("experiment", "-")), value, status])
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
            card("Data sources", ["Source", "Recorded blocks", "Pending cases", "Alert signals", "Screening hits"],
                 data["sources"], "Counts are per source; overlapping sources are not summed.")
        title, description = SECTIONS[section]
        return env.get_template("dashboard").render(
            title=title, description=description, active=section, demo_mode=app.state.demo_mode, overview=overview,
            research=verified_research() if section == "analytics" else [], alert_rows=alert_rows,
            hosted=hosted_status() if section == "evaluations" else {},
            e021=e021_status() if section == "evaluations" else {},
            cards=cards, alerts=alerts, csrf_token=app.state.csrf_token,
            caveat=CAVEAT if section == "analytics" else "")

    @app.get("/search", response_class=HTMLResponse)
    def search(q: str = ""):
        query = q.strip()[:120]
        results, note = [], ""
        if query and len(query) < 2:
            note, query = "Enter at least two characters.", ""
        if query:
            needle = query.lower()
            digits = query.isdigit()
            data = collect()
            seen = set()

            def add(kind, label, href, detail):
                key = (kind, href, label)
                if key not in seen and len(results) < 60:
                    seen.add(key)
                    results.append(dict(kind=kind, label=label, href=href, detail=detail))
            for c in data["cases"].values():
                if needle in c["id"].lower() or (digits and str(c["height"]) == query) or needle in c["headline"].lower() \
                        or needle in c["signal"].lower():
                    add("Case", f"{c['signal'].capitalize()} · block {c['height']}", f"/cases/{c['id']}",
                        f"{c['id']} · {c['status']} · {c['verified']}/{c['total']} claims verified")
            for b in data["blocks"].values():
                if (digits and str(b["height"]) == query) or (len(needle) >= 6 and b["hash"].startswith(needle)):
                    add("Block", f"Block {b['height']}", "/workspace/monitoring",
                        f"{b['hash'][:16]}… · {b['tx_count']} transactions · recorded")
            for s in data["signals"].values():
                if (digits and str(s["height"]) == query) or needle in s["name"].replace("_", " ") or needle == s["name"]:
                    if s["status"] in ALERT_STATUSES or digits:
                        add("Signal", f"{s['name'].replace('_', ' ').capitalize()} · block {s['height']}",
                            "/workspace/screening" if s["name"] == "sanctions_screening" else "/workspace/monitoring#alerts",
                            f"status {s['status'].lower().replace('_', ' ')}")
            if len(needle) >= 8 and re.fullmatch(r"[0-9a-zA-Z]+", query):
                for path in paths:
                    with closing(StateDB(path)) as db:
                        store = CaseStore(db)
                        for row in store.list():
                            c = store.get(row["case_id"])
                            for r in (c["verification"] or {}).get("results", []):
                                for ref in r.get("refs", []):
                                    if needle in str(ref.get("id", "")).lower():
                                        add(ref.get("type", "item").capitalize(), str(ref["id"]), f"/cases/{c['case_id']}#claim-{r['claim_id']}",
                                            f"cited by claim {r['claim_id']} in {c['case_id']} · {r.get('outcome', '').lower()}")
        return env.get_template("search").render(results=results, query=query, note=note, active="search",
                                                 title="Search", demo_mode=app.state.demo_mode)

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
                if not signal or signal["status"] not in ALERT_STATUSES:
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
