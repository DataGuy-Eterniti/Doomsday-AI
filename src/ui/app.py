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

from src.ui.console import BASE

QUEUE = """{% extends "base" %}{% block body %}
<div class="pagehead"><div><h1>Investigations</h1><p>Every case waits for a named analyst. The agent never approves, blocks or files.</p></div>
<div class="tabs">{% for s in ["pending","approved","dismissed","all"] %}<a class="{{ 'on' if s==status }}" href="/?status={{ s }}">{{ s }} <b>{{ counts.get(s, 0) }}</b></a>{% endfor %}</div></div>
<div class="caselist">{% for c in cases %}<a class="casecard k-{{ c.kind }}" href="/cases/{{ c.case_id }}">
<div class="cc-top"><span class="kindtag">{{ c.kind_label }}</span><span class="meta">block {{ c.height }} · {{ c.signal_status }} · opened {{ c.opened }}</span><span class="badge {{ c.status }}">{{ 'awaiting analyst' if c.status == 'pending' else c.status }}</span></div>
<h2>{{ c.headline }}</h2>
<div class="cc-row"><div class="cc-claims"><span class="meta">claims verified</span><b class="{{ 'okc' if c.passed else 'badc' }}">{{ c.verified }}/{{ c.total }}</b><span class="track"><i class="{{ '' if c.passed else 'badbar' }}" style="width:{{ c.pct }}%"></i></span></div>
{% if c.graph %}<div class="cc-stat"><b>{{ c.graph.sdn_matches }}</b><span class="meta">SDN-listed addresses</span></div><div class="cc-stat"><b>{{ c.graph.transactions }}</b><span class="meta">transactions</span></div>{% endif %}
<div class="cc-stat"><b>{{ c.tools }}</b><span class="meta">tool calls</span></div>
<div class="cc-planner"><span class="chip {{ 'llm' if c.llm else '' }}">{{ c.planner_label }}</span>{% if c.demo %}<span class="chip warnchip">demonstration</span>{% endif %}<span class="mono meta">{{ c.case_id }}</span></div></div></a>
{% else %}<div class="card"><p class="muted">No cases with this status.</p></div>{% endfor %}</div>{% endblock %}"""

DETAIL = """{% extends "base" %}{% block title %}{{ case.case_id }}{% endblock %}{% block body %}
{% if error %}<div class="err">Refused: {{ error }}</div>{% endif %}
<section class="card hero"><div class="herohead"><div>
<p class="eyebrow">{{ signal_label }} · block {{ note.height }}</p><h1>{{ note.headline }}</h1>
<p class="mono meta">{{ case.case_id }} · opened {{ case.created_at }} · updated {{ case.updated_at }}</p></div>
<span class="badge big {{ case.status }}">{{ 'awaiting analyst' if case.status == 'pending' else case.status }}</span></div>
{% if note.demonstration %}<div class="banner">{{ note.demonstration }}</div>{% endif %}
<div class="kpis">
<div class="kpi {{ 'good' if ver.passed else 'bad' }}"><b>{{ ver.claims_verified }}/{{ ver.claims_total }}</b><span>claims verified against source</span></div>
{% if graph %}<div class="kpi {{ 'alert' if graph.counts.sdn_matches else '' }}"><b>{{ graph.counts.sdn_matches }}</b><span>unique SDN-listed addresses</span></div>
<div class="kpi"><b>{{ graph.counts.transactions }}</b><span>transactions examined</span></div>{% endif %}
<div class="kpi"><b>{{ (memory.steps or [])|length }}</b><span>agent tool calls</span></div>
<div class="kpi {{ 'bad' if ver.narrative_flags else 'good' }}"><b>{{ (ver.narrative_flags or [])|length }}</b><span>narrative flags</span></div></div>
<p class="meta">Planner: {{ case.planner }} · Block <a class="mono" href="{{ explorer }}/block/{{ note.block_hash }}" rel="noopener" target="_blank">{{ note.block_hash }}</a></p></section>

<section class="card"><div class="sectionhead"><h2>Investigation trace</h2><span class="meta">signal → agent tool calls → deterministic verifier → human decision</span></div>
<ol class="trace">{% for t in trace %}<li class="tstep {{ t.kind }} {{ 'pending' if t.pending else ('ok' if t.ok else 'fail') }}"{% if t.thought %} title="{{ t.thought }}"{% endif %}>
<span class="tdot" aria-hidden="true">{{ loop.index }}</span><b>{{ t.title }}</b><span class="mono">{{ t.detail }}</span>{% if t.evidence %}<span class="tev">{{ t.evidence }}</span>{% endif %}</li>{% endfor %}</ol></section>

{% if graph %}<section class="card"><div class="sectionhead"><h2>Evidence graph</h2>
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
<script src="/static/graph.js" defer></script></section>{% endif %}

<div class="card"><h2>Claims and their cited evidence <span class="badge {{ 'passed' if ver.passed else 'failed' }}">{{ ver.claims_verified }}/{{ ver.claims_total }} verified</span></h2>
<p class="muted">Each cited item was checked against the available source evidence. Claims that failed were removed from the note and are shown here struck through.</p>
<div class="tablewrap"><table><tr><th>Claim</th><th>Outcome</th><th>Cited evidence (type · id · field: claimed → source)</th></tr>
{% for r in ver.results %}<tr id="claim-{{ r.claim_id }}" data-claim="{{ r.claim_id }}"><td>{% if r.outcome != "VERIFIED" %}<s>{{ r.text }}</s>{% else %}{{ r.text }}{% endif %}<br><span class="muted">{{ r.claim_id }}</span>
{% if r.reasons %}<br><span class="muted">{{ r.reasons|join("; ") }}</span>{% endif %}</td>
<td class="nowrap"><span class="badge {{ r.outcome }}">{{ r.outcome }}</span></td><td>{% for ref in r.refs %}<div>
<span class="badge {{ ref.outcome }}" title="{{ ref.outcome }}">{{ "✓" if ref.outcome == "VERIFIED" else ref.outcome[:4] }}</span> {{ ref.type }} ·
{% set rid = ref.id|string %}{% set shown = rid[:10] ~ '…' ~ rid[-22:] if rid|length > 70 else rid %}{% if ref.link %}<a class="mono" href="{{ ref.link }}" rel="noopener" target="_blank" title="{{ rid }}">{{ shown }}</a>{% else %}<span class="mono" title="{{ rid }}">{{ shown }}</span>{% endif %}
· <code>{{ ref.field }}</code>: <code>{{ ref.claimed }}</code> → <code>{{ ref.actual }}</code>{% if ref.reason %} <span class="muted">({{ ref.reason }})</span>{% endif %}</div>{% endfor %}</td></tr>{% endfor %}</table></div>
{% if ver.narrative_flags %}<h2 style="margin-top:14px">Narrative flags</h2><ul>{% for f in ver.narrative_flags %}<li><b>{{ f.issue }}</b> in {{ f.field }}: {{ f.text }}</li>{% endfor %}</ul>{% endif %}</div>

<div class="card"><h2>Assessment</h2><p>{{ note.assessment }}</p><h2>Uncertainty</h2><p>{{ note.uncertainty }}</p>
<p><b>Recommended action:</b> {{ note.recommended_action }} <span class="muted">(no automated blocking, freezing or filing)</span></p>
<p class="muted">{{ note.disclaimer }}</p></div>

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

ENV = Environment(loader=DictLoader({"base": BASE, "queue": QUEUE, "detail": DETAIL}),
                  autoescape=select_autoescape(default=True, default_for_string=True))


def planner_label(planner: str) -> str:
    """Readable planner name: which model wrote the note, and whether the claims were compiled from evidence."""
    if not planner.startswith("llm:"):
        return "Deterministic template · fallback after LLM failure" if "fallback" in planner else "Deterministic template (no LLM)"
    model = planner.split("[")[0].strip().split(":")[-1]
    if "narrative from template" in planner:
        return f"LLM {model} did not finish · template note"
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


def create_app(db_paths: list[str] | str, *, access: AccessConfig | None = None, demo_mode: bool = False) -> FastAPI:
    paths = [str(Path(p)) for p in ([db_paths] if isinstance(db_paths, str) else db_paths)]
    app = FastAPI(title="DOOMSDAYAI analyst UI", docs_url=None, redoc_url=None, openapi_url=None)
    install_security(app, AccessConfig() if demo_mode else (access or AccessConfig.from_env()), demo_mode=demo_mode)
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
                note, ver = c["note"], c["verification"]
                sig_name = c["signal_id"].split(":", 1)[-1]
                sig = st.db.signal(c["signal_id"]) or {}
                planner = c["planner"] or ""
                llm = planner.startswith("llm:")
                kind = "demo" if note.get("demonstration") else ("sanctions" if sig.get("status") == "SCREENING_HIT" else "alert")
                total = ver.get("claims_total") or 0
                graph = build_graph(ver.get("results", []))
                rows.append({"kind": kind, "kind_label": {"demo": "Demonstration", "sanctions": "Sanctions screening match",
                                                          "alert": "Statistical alert"}[kind] + ("" if kind == "sanctions" else " · " + sig_name.replace("_", " ")),
                             "pct": round(100 * (ver.get("claims_verified") or 0) / total, 1) if total else 0,
                             "graph": graph["counts"] if graph else None, "tools": len((c["memory"] or {}).get("steps") or []),
                             "llm": llm, "opened": str(c["created_at"])[:16].replace("T", " ") + " UTC",
                             "planner_label": planner_label(planner),
                             "case_id": c["case_id"], "status": c["status"], "headline": note.get("headline"),
                             "signal_name": sig_name, "signal_status": sig.get("status", ""),
                             "height": note.get("height"), "passed": ver.get("passed"),
                             "verified": ver.get("claims_verified"), "total": ver.get("claims_total"),
                             "planner": c["planner"], "created_at": c["created_at"],
                             "demo": bool(note.get("demonstration"))})
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        return ENV.get_template("queue").render(cases=rows, counts=counts, status=status, active="/", demo_mode=demo_mode, title="Investigations")

    def render_detail(case_id: str, error: str | None = None, code: int = 200):
        _, st, c = find(case_id)
        ver = dict(c["verification"])
        results = []
        for r in ver.get("results", []):
            r = dict(r)
            r["refs"] = [dict(ref, link=_link(ref)) for ref in r.get("refs", [])]
            results.append(r)
        ver["results"] = results
        graph = build_graph(results)
        kinds = {"tx": "tx", "block": "block", "address": "address"}
        for n in (graph or {}).get("nodes", []):
            n["link"] = _link({"type": kinds.get(n["kind"]), "id": n["full"]}) if n["kind"] in kinds else None
        memory = c["memory"] or {}
        html = ENV.get_template("detail").render(case=c, note=c["note"], ver=ver, memory=memory, graph=graph,
                                                 trace=trace_steps(memory, ver, c["status"]),
                                                 signal_label=c["signal_id"].split(":", 1)[-1].replace("_", " "),
                                                 audit=st.audit(case_id), explorer=EXPLORER, error=error,
                                                 csrf_token=app.state.csrf_token, demo_mode=demo_mode, active="/", title="Case details")
        st.db.close()
        return HTMLResponse(html, status_code=code)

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
