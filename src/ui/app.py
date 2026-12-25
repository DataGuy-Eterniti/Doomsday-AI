"""Minimal analyst UI: case queue, case detail (claims with cited evidence and verification status), and
approve / dismiss decisions that write the append-only audit log.

Run locally:  .venv\\Scripts\\python.exe -m src.cli ui --db data/state/<run>.sqlite [--db ...]

Lightweight by design (FastAPI + Jinja2 templates, no build step; one small same-origin script
enhances the evidence graph, and the page works without it) so it can later run on a free
tier. Access requires configured analyst credentials. Keep it on localhost; remote TLS deployment is not authorized.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import DictLoader, Environment, select_autoescape

from src.compliance.cases import CaseError, CaseStore
from src.state import StateDB
from src.ui.graph import build_graph, trace_steps
from src.ui.security import AccessConfig, install_security, require_csrf

GRAPH_JS = (Path(__file__).parent / "static" / "graph.js").read_bytes()
HEX64 = re.compile(r"^[0-9a-f]{64}$")
EXPLORER = "https://blockstream.info"

from src.ui.console import BASE, STATIC_DIR, STATIC_FILES, install_shell_globals

QUEUE = """{% extends "base" %}{% block body %}
<div class="pagehead"><div><p class="eyebrow">Operations · Investigations</p><h1>Investigation queue</h1><p>Each case was investigated by the agent and checked claim by claim against the blockchain and the OFAC list. A named analyst makes every decision. Alerts not yet investigated are listed under <a class="textlink" href="/workspace/monitoring#alerts">Monitoring</a>.</p></div>
<div class="tabs">{% for s in ["pending","approved","dismissed","all"] %}<a class="{{ 'on' if s==status }}" href="/?status={{ s }}">{{ s }} <b>{{ counts.get(s, 0) }}</b></a>{% endfor %}</div></div>
{% from "casecard" import case_card %}<div class="caselist">{% for c in cases %}{{ case_card(c, "Explore investigation") }}
{% else %}<div class="card"><p class="muted">No cases with this status.</p></div>{% endfor %}</div>{% endblock %}"""

GRAPH = """{% if graph %}<section class="card"><div class="sectionhead"><h2>Evidence graph</h2>
<div class="filters" role="group" aria-label="Show edges"><label><input type="checkbox" data-filter="input" checked> inputs</label><label><input type="checkbox" data-filter="output" checked> outputs</label><label><input type="checkbox" data-filter="listed" checked> sanctions</label></div></div>
<p class="meta">Drawn only from claim references the verifier re-fetched: nothing is inferred. Red dashed items failed that check. Select a node to trace its claims. An SDN match is for analyst review and is not a finding of wrongdoing.</p>
<div class="graphwrap"><svg id="evidence-graph" viewBox="0 0 {{ graph.width }} {{ graph.height }}" role="img" aria-label="Evidence graph of the case: block, transactions, addresses and sanctioned entity">
<defs>{% for k in ["contains","input","output","listed","bad"] %}<marker id="arr-{{ k }}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="m-{{ k }}"/></marker>{% endfor %}</defs>
{% for c in graph.columns %}<text class="gcol" x="{{ c.x }}" y="18" text-anchor="middle">{{ c.title }}</text>{% endfor %}
{% for e in graph.edges %}<g class="gedge {{ e.kind }} s-{{ e.status }}" data-src="{{ e.src }}" data-dst="{{ e.dst }}" data-claims="{{ e.claims }}"><title>{{ e.kind }} {{ e.label }} · {{ e.status }} · claims {{ e.claims }}</title>
<path d="{{ e.path }}" marker-end="url(#arr-{{ e.kind if e.status == 'VERIFIED' else 'bad' }})"/>{% if e.kind in ("input","output") %}<text x="{{ e.lx }}" y="{{ e.ly }}" text-anchor="middle">{{ e.label }}</text>{% endif %}</g>{% endfor %}
{% for n in graph.nodes %}<a class="gnode {{ n.kind }} s-{{ n.status }}" href="#claim-{{ n.first_claim }}" tabindex="0" data-idx="{{ loop.index }}" data-key="{{ n.key }}" data-kind="{{ n.kind }}" data-status="{{ n.status }}" data-full="{{ n.full }}" data-claims="{{ n.claims }}" data-link="{{ n.link or '' }}">
<title>{{ n.full }} · {{ n.status }}</title><rect x="{{ n.x }}" y="{{ n.y }}" width="{{ graph.node_w }}" height="{{ graph.node_h }}" rx="9"/>
<text class="glabel" x="{{ n.x + 12 }}" y="{{ n.y + 19 }}">{{ n.label }}</text><text class="gsub" x="{{ n.x + 12 }}" y="{{ n.y + 36 }}">{{ n.sub }}</text>
{% if n.status != "VERIFIED" %}<text class="gwarn" x="{{ n.x + graph.node_w - 12 }}" y="{{ n.y + 19 }}" text-anchor="end">!</text>{% endif %}</a>{% endfor %}
</svg>
<aside id="graph-panel" class="gpanel" hidden aria-live="polite"><div class="sectionhead"><b data-f="kind"></b><button type="button" id="graph-close" class="ghost" aria-label="Close details">×</button></div>
<span data-f="status" class="badge"></span><p class="mono" data-f="full"></p><dl data-f="facts"></dl><p class="meta">Cited by</p><div data-f="claims" class="chips"></div>
<a data-f="link" class="action" rel="noopener" target="_blank" hidden>Open in block explorer ↗</a></aside></div>
{% for n in graph.nodes %}<template id="facts-{{ loop.index }}">{% for k, v in n.facts %}<dt>{{ k }}</dt><dd class="mono">{{ v }}</dd>{% endfor %}</template>{% endfor %}
<div class="legend"><span><i class="lg VERIFIED"></i>verified against source</span><span><i class="lg UNVERIFIABLE"></i>unverifiable</span><span><i class="lg CONTRADICTED"></i>contradicted / unsupported</span><span><i class="ln output"></i>pays to</span><span><i class="ln input"></i>funds from</span><span><i class="ln listed"></i>listed on OFAC SDN</span></div>
<script src="/static/graph.js" defer></script></section>{% endif %}"""

CLAIMS = """<div class="card">{% set ev = evidence_tone(ver) %}<h2>Claims and their cited evidence <span class="tone tone-{{ ev.tone }}">{{ ver.claims_verified }}/{{ ver.claims_total }} verified</span></h2>
<p class="muted">Each cited item was checked against the available source evidence. Claims that failed were removed from the note and are shown here struck through.</p>
<div class="tablewrap"><table><tr><th>Claim</th><th>Outcome</th><th>Cited evidence (type · id · field: claimed → source)</th></tr>
{% for r in ver.results %}<tr id="claim-{{ r.claim_id }}" data-claim="{{ r.claim_id }}"><td>{% if r.outcome != "VERIFIED" %}<s>{{ r.text }}</s>{% else %}{{ r.text }}{% endif %}<br><span class="muted">{{ r.claim_id }}</span>
{% if r.reasons %}<br><span class="muted">{{ r.reasons|join("; ") }}</span>{% endif %}</td>
<td class="nowrap"><span class="badge {{ r.outcome }}">{{ r.outcome }}</span></td><td>{% for ref in r.refs %}<div>
<span class="badge {{ ref.outcome }}" title="{{ ref.outcome }}">{{ "✓" if ref.outcome == "VERIFIED" else "✕" }}</span> {{ ref.type }} ·
{% set rid = ref.id|string %}{% set shown = rid[:10] ~ '…' ~ rid[-22:] if rid|length > 70 else rid %}{% if ref.link %}<a class="mono" href="{{ ref.link }}" rel="noopener" target="_blank" title="{{ rid }}">{{ shown }}</a>{% else %}<span class="mono" title="{{ rid }}">{{ shown }}</span>{% endif %}
· <code>{{ ref.field }}</code>: <code>{{ ref.claimed }}</code> → <code>{{ ref.actual }}</code>{% if ref.reason %} <span class="muted">({{ ref.reason }})</span>{% endif %}</div>{% endfor %}</td></tr>{% endfor %}</table></div>
{% if ver.narrative_flags %}<h2 style="margin-top:14px">Narrative flags</h2><ul>{% for f in ver.narrative_flags %}<li><b>{{ f.issue }}</b> in {{ f.field }}: {{ f.text }}</li>{% endfor %}</ul>{% endif %}</div>"""

DETAIL = """{% extends "base" %}{% block title %}{{ case.case_id }}{% endblock %}{% block body %}
{% if error %}<div class="err">Refused: {{ error }}</div>{% endif %}
<section class="card hero k-{{ kind }}"><div class="herohead"><div>
<p class="eyebrow"><span class="tone tone-{{ cardv.screening.tone }}">{{ cardv.screening.label }}</span></p><h1>{{ cardv.title }}</h1>
<p class="ic-desc" style="margin-top:8px">{{ cardv.description }}</p>
<p class="meta" style="margin-top:10px">Opened {{ case.created_at[:16].replace("T", " ") }} UTC · Bitcoin · block {{ note.height }} · <span class="tone tone-{{ cardv.narrative.tone }}">{{ cardv.narrative.label }}</span></p>
<details class="ic-ids"><summary>Evidence details</summary><dl><dt>Case ID</dt><dd class="mono">{{ case.case_id }}</dd><dt>Signal</dt><dd class="mono">{{ cardv.ids.signal }} · {{ cardv.ids.signal_status }}</dd><dt>Signal ID</dt><dd class="mono">{{ case.signal_id }}</dd><dt>Block hash</dt><dd class="mono">{{ case.block_hash }}</dd><dt>Note headline</dt><dd>{{ note.headline }}</dd></dl></details></div>
<span class="badge big {{ case.status }}">{{ 'awaiting analyst' if case.status == 'pending' else case.status }}</span></div>
<div class="herobody">{% if note.demonstration %}<div class="banner">{{ note.demonstration }}</div>{% endif %}
<div class="kpis">
<div class="kpi {{ {'ok': 'good', 'bad': 'bad', 'warn': 'warnk'}.get(cardv.evidence.tone, '') }}"><b>{{ ver.claims_verified }}/{{ ver.claims_total }}</b><span>claims verified against source</span></div>
{% if graph %}<div class="kpi {{ 'alert' if graph.counts.sdn_matches else '' }}"><b>{{ graph.counts.sdn_matches }}</b><span>unique SDN-listed addresses</span></div>
<div class="kpi"><b>{{ graph.counts.transactions }}</b><span>transactions examined</span></div>{% endif %}
<div class="kpi"><b>{{ (memory.steps or [])|length }}</b><span>agent tool calls</span></div>
<div class="kpi {{ 'bad' if ver.narrative_flags else 'good' }}"><b>{{ (ver.narrative_flags or [])|length }}</b><span>narrative statements removed</span></div></div>
<p class="meta" style="margin:14px 0 0"><span class="chip {{ 'llm' if planner_is_llm else '' }}">{{ planner_text }}</span> · Block <a class="mono textlink" href="{{ explorer }}/block/{{ note.block_hash }}" rel="noopener" target="_blank">{{ note.block_hash[:12] }}…{{ note.block_hash[-8:] }} ↗</a></p>
{% set dv = note.dual_verification %}{% if dv %}<p class="banner {{ 'warnbanner' if dv.status in ('disputed', 'agreed_fail') else '' }}" style="margin:12px 0 0"><b>Dual verification: {{ dv.status|replace('_', ' ') }}</b> · action: {{ dv.action }}. {{ dv.label }}.{% if dv.hosted_eval_id %} Future AGI eval <span class="mono">{{ dv.hosted_eval_id }}</span>{% endif %}{% if dv.trace_id %} · trace <span class="mono">{{ dv.trace_id }}</span>{% endif %}. Neither verifier is treated as ground truth; a named analyst decides.</p>
{% else %}<p class="meta" style="margin:10px 0 0">Offline mode: deterministic verification only. No hosted evaluation was run for this case.</p>{% endif %}</div></section>

<section class="card"><div class="sectionhead"><h2>Investigator's note</h2><span class="meta">{{ ('Claims checked; some narrative statements flagged' if recheck else 'Checked against source evidence') if ver.passed else 'Failed verification: shown for audit, not as findings' }}</span></div>
{% if recheck %}<div class="banner warnbanner"><b>Flagged by the current assertion checker.</b> Its stored verification predates the ownership, intent and speculation checks added in E014. The statements below are not supported by the cited evidence:<ul class="flaglist">{% for f in recheck %}<li><span class="chip">{{ f.issue|replace('_', ' ') }}</span> “{{ f.text }}” <span class="meta">({{ f.field }})</span></li>{% endfor %}</ul></div>{% endif %}
{% if not ver.passed %}<div class="banner warnbanner">The verifier could not confirm this draft. Treat the text below as the agent's unverified working, not evidence. The claims table shows each item that failed.</div>{% endif %}
<div class="narrative {{ 'unverified' if not ver.passed else '' }}"><div><h3>Assessment</h3><p>{{ note.assessment }}</p></div><div><h3>Uncertainty</h3><p>{{ note.uncertainty }}</p></div>
<div><h3>Recommended action</h3><p>{{ (note.recommended_action or '')|replace('_', ' ')|capitalize }}</p><p class="meta" style="margin-top:8px">No automated blocking, freezing or filing.</p></div></div>
<p class="meta" style="margin:14px 0 0">{{ note.disclaimer }}</p></section>

{% if corrections %}<section class="card" id="corrections"><div class="sectionhead"><h2>Verifier corrections</h2><span class="meta">AI statements the deterministic verifier rejected before this note reached an analyst</span></div>
<div class="tablewrap"><table><tr><th>Rejected statement</th><th>Field</th><th>Reason</th><th>What happened next</th></tr>
{% for x in corrections %}<tr><td><s>{{ x.text }}</s></td><td class="nowrap">{{ x.field }}</td><td><span class="badge CONTRADICTED">{{ x.issue|replace("_", " ") }}</span></td><td>{{ x.next }}</td></tr>{% endfor %}</table></div>
<p class="meta" style="margin:10px 0 0">The verifier is deterministic and was not relaxed: a statement is accepted only when it is backed by re-checked evidence. Rejected text never appears in the final note.</p></section>{% endif %}

<section class="card"><div class="sectionhead"><h2>Investigation trace</h2><span class="meta">signal → agent tool calls → deterministic verifier → human decision</span></div>
<ol class="trace">{% for t in trace %}<li class="tstep {{ t.kind }} {{ 'pending' if t.pending else ('ok' if t.ok else 'fail') }}"{% if t.thought %} title="{{ t.thought }}"{% endif %}>
<span class="tdot" aria-hidden="true">{{ loop.index }}</span><b>{{ t.title }}</b><span class="mono">{{ t.detail }}</span>{% if t.evidence %}<span class="tev">{{ t.evidence }}</span>{% endif %}</li>{% endfor %}</ol></section>

{% include "graph" %}

{% include "claims" %}



<div class="card"><h2>Analyst decision</h2>
<p><a href="/cases/{{ case.case_id }}/export.json">Export case and audit evidence</a></p>
{% if case.status == "pending" and demo_mode %}<p class="banner">Read-only local demo. Analyst decisions require authenticated mode.</p>{% elif case.status == "pending" %}<form class="decide" method="post" action="/cases/{{ case.case_id }}/decision">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><label>Reason (required)<input name="reason" required minlength="5" maxlength="500"></label>
<button class="approve" name="decision" value="approve">Approve escalation</button><button class="dismiss" name="decision" value="dismiss">Dismiss</button></form>
{% else %}<p>Decision recorded: <span class="badge {{ case.status }}">{{ case.status }}</span>. Decisions are final.</p>{% endif %}</div>

{% if note.evaluations %}<div class="card"><h2>Future AGI local evaluations</h2>
<p>Status: {{ note.evaluations.status }}. Hosted receipt: not verified.</p>
<p>Abstention consistency: {{ note.evaluations.abstention_consistency }}. Unsupported claims: {{ note.evaluations.unsupported_claims }}.</p>
<div class="tablewrap"><table><tr><th>Claim</th><th>Field</th><th>Local equality score</th><th>Source verification</th></tr>
{% for check in note.evaluations.reference_value_checks or [] %}<tr><td>{{ check.claim_id }}</td><td>{{ check.field }}</td><td>{{ check.score }}</td><td>{{ check.source_outcome }}</td></tr>{% endfor %}</table></div>
<p class="muted">{{ note.evaluations.limitations }}</p></div>{% endif %}

<div class="card"><h2>Agent memory and planning</h2>
<p><b>Plan:</b></p><ol>{% for p in memory.plan or [] %}<li class="mono">{{ p }}</li>{% endfor %}</ol>
<details open><summary>Planner log ({{ (memory.planner_log or [])|length }} entries)</summary><div class="tablewrap"><table><tr><th>#</th><th>Kind</th><th>Detail</th></tr>
{% for e in memory.planner_log or [] %}<tr><td>{{ e.seq }}</td><td>{{ e.kind }}</td><td>{% if e.thought %}<i>{{ e.thought }}</i><br>{% endif %}{% if e.tool %}tool: <code>{{ e.tool }}</code> {{ e.args }}{% endif %}{% if e.reason %}{{ e.reason }}{% endif %}{% if e.rationale %}{{ e.rationale }}{% endif %}{% if e.kind == "verification" %}passed={{ e.passed }} · {{ e.claims_verified }}/{{ e.claims_total }}{% endif %}</td></tr>{% endfor %}</table></div></details>
<details><summary>Tool calls ({{ (memory.steps or [])|length }})</summary><div class="tablewrap"><table><tr><th>Step</th><th>Tool</th><th>Args</th><th>Result</th><th>Reason</th></tr>
{% for s in memory.steps or [] %}<tr><td>{{ s.step }}</td><td><code>{{ s.tool }}</code></td><td class="mono">{{ s.args }}</td><td>{% if s.ok %}{{ s.evidence_id or "ok" }}{% else %}<span class="badge failed">error</span> {{ s.error }}{% endif %}</td><td class="muted">{{ s.thought }}</td></tr>{% endfor %}</table></div></details>
<details><summary>Evidence index</summary><div class="tablewrap"><table><tr><th>Id</th><th>Tool</th><th>Fetched</th><th>Source</th><th>SHA-256</th></tr>
{% for k, e in (note.evidence_index or {}).items() %}<tr><td>{{ k }}</td><td>{{ e.tool }}</td><td>{{ e.fetched_at }}</td><td>{{ e.source }}</td><td class="mono">{{ e.sha256 }}</td></tr>{% endfor %}</table></div></details></div>

<div class="card"><h2>Audit log</h2><div class="tablewrap"><table><tr><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>From → to</th><th>Reason</th></tr>
{% for a in audit %}<tr><td>{{ a.ts }}</td><td>{{ a.actor }}</td><td>{{ a.action }}</td><td>{{ a.from_status }} → {{ a.to_status }}</td><td>{{ a.reason }}</td></tr>{% endfor %}</table></div></div>
{% endblock %}"""

from src.ui.replay_templates import CASECARD, INVESTIGATE, LIVE, REPLAY  # noqa: E402
from src.ui.terminology import (card_view, case_description, case_title, evidence_status,  # noqa: E402
                                screening_status)

ENV = Environment(loader=DictLoader({"base": BASE, "queue": QUEUE, "detail": DETAIL, "graph": GRAPH,
                                     "claims": CLAIMS, "investigate": INVESTIGATE, "replay": REPLAY,
                                     "live": LIVE, "casecard": CASECARD}),
                  autoescape=select_autoescape(default=True, default_for_string=True))
install_shell_globals(ENV)
ENV.globals["evidence_tone"] = evidence_status
ENV.globals["screening_status"] = screening_status


def current_assertion_flags(note: dict, results: list, stored: list) -> list[dict]:
    """Re-run today's assertion checker on the displayed narrative. Cases opened before the
    checker existed (E014) can contain statements it now flags; show them instead of hiding them."""
    from src.agents.assertions import EvidenceContext, assess_assertions
    ctx = EvidenceContext.from_refs([ref for r in results if r.get("outcome") == "VERIFIED" for ref in r.get("refs", [])])
    seen = {f.get("text") for f in stored}
    flags = []
    for field in ("assessment", "uncertainty"):
        for f in assess_assertions(str(note.get(field) or ""), ctx):
            if f["text"] not in seen:
                flags.append(dict(f, field=field))
    return flags


def case_kind(note: dict, signal: dict) -> str:
    if note.get("demonstration"):
        return "demo"
    return "sanctions" if signal.get("status") == "SCREENING_HIT" else "alert"


def planner_label(planner: str) -> str:
    """Readable planner name: which model wrote the note, and whether the claims were compiled from evidence."""
    if not planner.startswith("llm:"):
        return "Deterministic template · fallback after LLM failure" if "fallback" in planner else "Deterministic template (no LLM)"
    model = planner.split("[")[0].strip().split(":")[-1]
    if "narrative from template" in planner:
        return f"LLM {model} did not finish · template note"
    if "narrative compiled from verified claims" in planner:  # evidence-bound fallback (E025): not a model success
        return f"Live LLM {model} planned the tools · narrative compiled from verified claims (fallback)"
    return f"Live LLM · {model}" + (" · claims compiled from evidence" if "compiled" in planner else "")


def _link(ref: dict) -> str | None:
    t, i = ref.get("type"), str(ref.get("id", ""))
    if t == "tx" and HEX64.match(i):
        return f"{EXPLORER}/tx/{i}"
    if t == "block" and HEX64.match(i):
        return f"{EXPLORER}/block/{i}"
    if t in ("address", "sanctions"):
        try:
            from src.connectors.bitcoin import validate_address
            return f"{EXPLORER}/address/{validate_address(i)}"
        except ValueError:
            return None
    return None


def verifier_corrections(memory: dict) -> list[dict]:
    """Statements the verifier rejected during the investigation, with what the revision did, from the planner log."""
    log = (memory or {}).get("planner_log") or []
    out = []
    for i, e in enumerate(log):
        if e.get("kind") != "verifier_feedback":
            continue
        after = next((x for x in log[i + 1:] if x.get("kind") in ("revision_verified", "revision_outcome",
                                                                     "revision_unusable", "revision_failed")), None)
        if after is None:
            nxt = "No revision was requested; the statement was redacted from the note."
        elif after.get("kind") in ("revision_unusable", "revision_failed"):
            nxt = "The model's revision was unusable; the statement was redacted from the note."
        elif after.get("passed"):
            nxt = (f"The model revised the note; the revision passed verification"
                   + (f" with {after['claims_verified']} claims verified." if after.get("claims_verified") is not None else "."))
        else:
            nxt = "The revision was also rejected; the statement was redacted from the note."
        for p in e.get("problems") or []:
            out.append({"text": p.get("text") or "(missing statement)", "field": p.get("field", ""),
                        "issue": p.get("issue", ""), "next": nxt})
    return out


def create_app(db_paths: list[str] | str, *, access: AccessConfig | None = None, demo_mode: bool = False,
               live=None, public: bool = False) -> FastAPI:
    """``live``: optional LiveService (bounded live runs). ``public``: read-only demo without the loopback rule,
    for an approved hosted deployment of curated databases only."""
    paths = [str(Path(p)) for p in ([db_paths] if isinstance(db_paths, str) else db_paths)]
    if public and not demo_mode:
        raise ValueError("public mode is read-only and requires demo_mode")
    app = FastAPI(title="DOOMSDAYAI analyst UI", docs_url=None, redoc_url=None, openapi_url=None)
    install_security(app, AccessConfig() if demo_mode else (access or AccessConfig.from_env()), demo_mode=demo_mode,
                     public=public, live_post=live is not None)
    from src.ui.dashboard import register_dashboard
    register_dashboard(app, paths, ENV)

    def stores():
        for p in paths:  # a fresh connection per request: sqlite connections are not shared across threads
            db = StateDB(p)
            try:
                yield p, CaseStore(db)
            finally:
                db.close()

    def find(case_id: str):
        for p in paths:
            st = CaseStore(StateDB(p))
            c = st.get(case_id)
            if c:
                return p, st, c
            st.db.close()
        raise HTTPException(404, "case not found")

    @app.get("/static/graph.js")
    def graph_js():
        return Response(GRAPH_JS, media_type="application/javascript")

    @app.get("/static/{name:path}")
    def static_file(name: str):
        # Allow-listed files only: no directory listing and no path traversal.
        if name not in STATIC_FILES:
            raise HTTPException(404)
        return Response((STATIC_DIR / name).read_bytes(), media_type=STATIC_FILES[name])

    @app.get("/favicon.ico")
    def favicon():
        return RedirectResponse("/static/brand/favicon.svg", status_code=308)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "databases": len(paths)}

    @app.get("/", response_class=HTMLResponse)
    def queue(status: str = "pending"):
        rows, counts, seen = [], {"all": 0}, set()
        for _, st in stores():
            for r in st.list():
                if r["case_id"] in seen:   # the same case copied into several run databases is listed once
                    continue
                seen.add(r["case_id"])
                c = st.get(r["case_id"])
                counts[c["status"]] = counts.get(c["status"], 0) + 1
                counts["all"] += 1
                if status != "all" and c["status"] != status:
                    continue
                sig = st.db.signal(c["signal_id"]) or {}
                graph = build_graph(c["verification"].get("results", []))
                card = card_view(c, sig, f"/cases/{c['case_id']}", graph)
                card["chips"] = [planner_label(c["planner"] or ""),
                                 f"{len((c['memory'] or {}).get('steps') or [])} tool calls"]
                card["created_at"] = c["created_at"]
                rows.append(card)
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        return ENV.get_template("queue").render(cases=rows, counts=counts, status=status, active="investigations", demo_mode=demo_mode, title="Investigations")

    def render_detail(case_id: str, error: str | None = None, code: int = 200):
        _, st, c = find(case_id)
        ver = dict(c["verification"])
        results = []
        for r in ver.get("results", []):
            r = dict(r)
            r["refs"] = [dict(ref, link=_link(ref)) for ref in r.get("refs", [])]
            results.append(r)
        ver["results"] = results
        recheck = current_assertion_flags(c["note"], results, ver.get("narrative_flags") or [])
        graph = build_graph(results)
        kinds = {"tx": "tx", "block": "block", "address": "address"}
        for n in (graph or {}).get("nodes", []):
            n["link"] = _link({"type": kinds.get(n["kind"]), "id": n["full"]}) if n["kind"] in kinds else None
        memory = c["memory"] or {}
        sig = st.db.signal(c["signal_id"]) or {}
        html = ENV.get_template("detail").render(case=c, note=c["note"], ver=ver, memory=memory, graph=graph,
                                                 cardv=card_view(c, sig, "", graph),
                                                 trace=trace_steps(memory, ver, c["status"]),
                                                 recheck=recheck,
                                                 corrections=verifier_corrections(memory),
                                                 kind=case_kind(c["note"], st.db.signal(c["signal_id"]) or {}),
                                                 planner_text=planner_label(c["planner"] or ""),
                                                 planner_is_llm=str(c["planner"] or "").startswith("llm:"),
                                                 signal_label=c["signal_id"].split(":", 1)[-1].replace("_", " "),
                                                 audit=st.audit(case_id), explorer=EXPLORER, error=error,
                                                 csrf_token=app.state.csrf_token, demo_mode=demo_mode, active="investigations", title="Case details")
        st.db.close()
        return HTMLResponse(html, status_code=code)

    def _case_view(case_id: str):
        path, st, c = find(case_id)
        ver = dict(c["verification"])
        ver["results"] = [dict(r, refs=[dict(ref, link=_link(ref)) for ref in r.get("refs", [])])
                          for r in ver.get("results", [])]
        graph = build_graph(ver["results"])
        kinds = {"tx": "tx", "block": "block", "address": "address"}
        for n in (graph or {}).get("nodes", []):
            n["link"] = _link({"type": kinds.get(n["kind"]), "id": n["full"]}) if n["kind"] in kinds else None
        signal = st.db.signal(c["signal_id"]) or {}
        return path, st, c, ver, graph, signal

    @app.get("/investigate", response_class=HTMLResponse)
    def investigate():
        from src.ui.replay import CURATED, replay_events
        cards = []
        for cur in CURATED:
            try:
                _, st, c, ver, _, signal = _case_view(cur["case_id"])
            except HTTPException:
                continue
            st.db.close()
            card = card_view(c, signal, f"/investigate/{c['case_id']}", description=cur["focus"])
            card["angle"] = cur["title"]
            card["chips"] = [f"{len(replay_events(c))} replay steps", planner_label(c["planner"] or "")] + \
                (["Future AGI evaluation"] if c["note"].get("dual_verification") else [])
            cards.append(card)
        return ENV.get_template("investigate").render(cases=cards, active="investigate", demo_mode=demo_mode,
                                                      live_enabled=live is not None, title="Start investigation")

    @app.get("/investigate/{case_id}", response_class=HTMLResponse)
    def replay(case_id: str):
        from src.ui.replay import CURATED, replay_events, review_reasons
        path, st, c, ver, graph, signal = _case_view(case_id)
        st.db.close()
        stem = Path(path).stem
        html = ENV.get_template("replay").render(
            case=c, note=c["note"], ver=ver, graph=graph, signal=signal, events=replay_events(c),
            reasons=review_reasons(c, signal), curated=next((x for x in CURATED if x["case_id"] == case_id), None),
            case_title=case_title(signal), case_desc=case_description(signal, c["note"].get("height")),
            source=(re.match(r"E\d{3}-\d{8}T\d{6}Z", stem) or re.match(r".*", stem)).group(0),
            planner_text=planner_label(c["planner"] or ""),
            signal_label=c["signal_id"].split(":", 1)[-1].replace("_", " "),
            demo_mode=demo_mode, active="investigate", title="Investigation replay")
        return HTMLResponse(html)

    if live is not None:
        from src.live_mode import LIVE_TARGETS, LiveRefused

        def _peer(request: Request) -> str:
            return request.client.host if request.client else "unknown"

        def live_page(request: Request, error: str | None = None, code: int = 200):
            return HTMLResponse(ENV.get_template("live").render(
                targets=LIVE_TARGETS, status=live.status(_peer(request)), error=error,
                csrf_token=app.state.csrf_token, demo_mode=demo_mode, active="investigate",
                title="Live investigation"), status_code=code)

        @app.get("/live", response_class=HTMLResponse)
        def live_index(request: Request):
            return live_page(request)

        @app.post("/live/run")
        def live_run(request: Request, target: str = Form(..., max_length=64), csrf_token: str = Form("")):
            require_csrf(request, csrf_token)
            try:
                token = live.run(target, _peer(request))
            except LiveRefused as exc:
                return live_page(request, str(exc), 429)
            return RedirectResponse(f"/live/result/{token}", status_code=303)

        @app.get("/live/result/{token}", response_class=HTMLResponse)
        def live_result(request: Request, token: str):
            from src.ui.replay import replay_events, review_reasons
            r = live.results.get(token)
            if r is None:
                raise HTTPException(404, "live result not found (results are kept in memory only)")
            if not r["ok"]:
                return live_page(request, f"The live run stopped with {r['error']} after {r['llm_attempts']} model "
                                          "requests. Nothing was decided. Recorded replays remain available.", 502)
            c, signal = r["case"], r["signal"]
            ver = dict(c["verification"])
            ver["results"] = [dict(x, refs=[dict(ref, link=_link(ref)) for ref in x.get("refs", [])])
                              for x in ver.get("results", [])]
            graph = build_graph(ver["results"])
            for n in (graph or {}).get("nodes", []):
                n["link"] = _link({"type": n["kind"], "id": n["full"]}) if n["kind"] in ("tx", "block", "address") \
                    else None
            t = LIVE_TARGETS[r["target"]]
            return HTMLResponse(ENV.get_template("replay").render(
                case=c, note=c["note"], ver=ver, graph=graph, signal=signal, events=replay_events(c),
                reasons=review_reasons(c, signal), curated={"title": "", "focus": t["about"]},
                case_title=case_title(signal), case_desc=case_description(signal, c["note"].get("height")),
                source=t["db"].split("-E")[0], live=r, planner_text=planner_label(c["planner"] or ""),
                signal_label=c["signal_id"].split(":", 1)[-1].replace("_", " "),
                demo_mode=demo_mode, active="investigate", title="Live investigation"))

    @app.get("/cases/{case_id}", response_class=HTMLResponse)
    def detail(case_id: str):
        if case_id.endswith(".json"):
            return detail_json(case_id[:-5])
        return render_detail(case_id)

    @app.post("/cases/{case_id}/decision")
    def decide(request: Request, case_id: str, decision: str = Form(...), reason: str = Form("", max_length=500),
               csrf_token: str = Form("")):
        require_csrf(request, csrf_token)
        _, st, _ = find(case_id)
        mapping = {"approve": "approved", "dismiss": "dismissed"}
        if decision not in mapping:
            st.db.close()
            return render_detail(case_id, f"unknown decision {decision!r}", 400)
        try:
            st.decide(case_id, mapping[decision], request.state.actor, reason)
        except CaseError as exc:
            st.db.close()
            return render_detail(case_id, str(exc), 400)
        st.db.close()
        return RedirectResponse(f"/cases/{case_id}", status_code=303)

    @app.get("/cases/{case_id}/export.json")
    def detail_json(case_id: str):
        _, st, c = find(case_id)
        from fastapi.responses import JSONResponse
        result = json.loads(json.dumps({"case": c, "audit": st.audit(case_id)}, default=str))
        st.db.close()
        return JSONResponse(result, headers={"Content-Disposition": 'attachment; filename="case-evidence.json"'})

    return app
