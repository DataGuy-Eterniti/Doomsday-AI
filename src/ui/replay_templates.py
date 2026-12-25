"""Templates for the investigation picker and the interactive replay (see src/ui/replay.py)."""

INVESTIGATE = """{% extends "base" %}{% block body %}
<section class="hero-o start"><div style="position:relative;z-index:1"><span class="tag">Start investigation</span>
<h1 style="margin:12px 0 8px">Watch the agent investigate a real case</h1>
<p>Pick a recorded case. The replay shows each step the agent took: what it decided, which tool it called, the
evidence that came back, what the verifier accepted or rejected, what Future AGI's evaluator said, and why a person
still makes the decision.</p>
<span class="modeline"><span class="dot"></span>Replay of recorded runs · no live inference · every step is from a stored case record</span></div>
<ol class="howto" aria-label="What the replay shows"><li><b>Detect</b><span>signal on a verified Bitcoin block</span></li>
<li><b>Investigate</b><span>agent plans and calls bounded tools</span></li><li><b>Verify</b><span>every claim re-checked against source</span></li>
<li><b>Decide</b><span>a named analyst approves or dismisses</span></li></ol></section>
{% from "casecard" import case_card %}<div class="pickgrid">{% for c in cases %}{{ case_card(c, "Explore investigation") }}{% endfor %}</div>
<section class="card"><h2>Recorded replay and live investigation</h2>
<p>This public site replays stored runs so anyone can explore them without credentials, cost or risk. A live
investigation (live model, fresh evidence, hosted evaluation) runs only in the operator's local or bounded
deployment, with server-side keys, a fixed request budget and curated cases. Results from those runs appear here only
after they are stored and checksummed.</p>{% if live_enabled %}<p><a class="action" href="/live">Run a bounded live investigation →</a></p>{% endif %}</section>
{% endblock %}"""

REPLAY = """{% extends "base" %}{% block title %}Replay · {{ case.case_id }}{% endblock %}{% block body %}
<div class="pagehead"><div><p class="eyebrow">Start investigation · {{ 'Live run' if live else 'Replay' }}</p><h1>{{ case_title }}</h1>
<p>{% if curated and curated.title %}<b>{{ curated.title }}.</b> {% endif %}{{ curated.focus if curated else case_desc }}</p></div><a class="action ghost" href="{{ '/live' if live else '/investigate' }}">← All cases</a></div>
{% if live %}<p class="banner replaymode live" role="note"><b>Live run.</b> This investigation was run just now by {{ planner_text }} on recorded, hash-verified blockchain evidence (no blockchain requests), using {{ live.llm_attempts }} model requests from a fixed budget approved by a named person, in {{ live.seconds }} s. The result is read-only and is not stored as a case: no decision can be made here. The steps below replay what happened in this run.</p>
{% else %}<p class="banner replaymode" role="note"><b>Replay mode.</b> Every step below (agent reasoning, tool calls, evidence, verifier decisions, evaluations) is taken from the stored case record{% if source %} of run <span class="mono">{{ source }}</span>{% endif %}. Nothing is re-run: no live model call, no blockchain request, no decision.</p>{% endif %}
<div class="replay" data-replay>
<div class="rcontrols" role="group" aria-label="Replay controls" hidden data-controls>
<button type="button" data-act="play">▶ Start replay</button><button type="button" class="ghost" data-act="step">Next step</button>
<button type="button" class="ghost" data-act="all">Show all</button><button type="button" class="ghost" data-act="reset">Restart</button>
<span class="rprogress" aria-live="polite" data-progress></span></div>
<div class="rgrid"><ol class="rsteps" data-steps>
{% for e in events %}<li class="rstep k-{{ e.kind }} {{ '' if e.ok is none else ('ok' if e.ok else 'fail') }}" data-offset="{{ e.offset_s if e.offset_s is not none else '' }}">
<span class="rdot" aria-hidden="true">{{ loop.index }}</span><div class="rbody">
<div class="rhead"><b>{{ e.title }}</b>{% if e.offset_s is not none %}<span class="rtime">+{{ e.offset_s }} s</span>{% endif %}{% if e.ok is not none %}<span class="badge {{ 'passed' if e.ok else 'failed' }}">{{ 'ok' if e.ok else ('failed' if e.kind != 'tool' else 'error') }}</span>{% endif %}</div>
{% if e.meta %}<p class="meta">{{ e.meta }}</p>{% endif %}
{% if e.text %}<p class="{{ 'thought' if e.kind in ('think','draft') else '' }}">{{ e.text }}</p>{% endif %}
{% if e.args %}<p class="mono rargs">{% for k, v in e.args.items() %}{{ k }} = {{ v }}{% if not loop.last %}, {% endif %}{% endfor %}</p>{% endif %}
{% if e.error %}<p class="err">{{ e.error }}</p>{% endif %}
{% if e.facts %}<div class="rfacts">{% if e.evidence_id %}<span class="tev">{{ e.evidence_id }} evidence</span>{% endif %}<dl>{% for k, v in e.facts %}<dt>{{ k }}</dt><dd class="mono">{{ v }}</dd>{% endfor %}</dl></div>{% endif %}
{% for p in e.problems or [] %}<div class="rproblem"><span class="chip">{{ p.field }} · {{ p.issue }}</span><p><s>{{ p.rejected }}</s></p>{% if p.fix %}<p class="meta">Verifier instruction: {{ p.fix }}</p>{% endif %}</div>{% endfor %}
{% if e.eval_id %}<p class="meta">Eval id <span class="mono">{{ e.eval_id }}</span>{% if e.trace_id %} · trace <span class="mono">{{ e.trace_id }}</span>{% endif %}</p>{% endif %}
{% if e.reasons %}<ul class="flaglist">{% for r in e.reasons %}<li>{{ r }}</li>{% endfor %}</ul>{% endif %}
</div></li>{% endfor %}</ol>
<aside class="rside"><div class="card"><p class="eyebrow">Case</p><h3>{{ case_title }}</h3>{% set ev = evidence_tone(ver) %}
<dl class="sfacts"><dt>Chain · block</dt><dd>Bitcoin · {{ note.height }}</dd><dt>Screening</dt><dd>{% set sc = screening_status(signal) %}<span class="tone tone-{{ sc.tone }}">{{ sc.label }}</span></dd><dt>Planner</dt><dd>{{ planner_text }}</dd><dt>Evidence</dt><dd><span class="tone tone-{{ ev.tone }}">{{ ver.claims_verified }}/{{ ver.claims_total }} claims verified</span></dd><dt>Narrative</dt><dd><span class="tone tone-{{ 'ok' if ver.passed else 'bad' }}">{{ 'verified' if ver.passed else 'not verified' }}</span></dd><dt>Analyst review</dt><dd>{{ 'awaiting analyst' if case.status == 'pending' else case.status }}</dd></dl>
<details class="ic-ids"><summary>Evidence details</summary><dl><dt>Case ID</dt><dd class="mono">{{ case.case_id }}</dd><dt>Signal</dt><dd class="mono">{{ signal.name }} · {{ signal.status }}</dd><dt>Signal ID</dt><dd class="mono">{{ case.signal_id }}</dd><dt>Block hash</dt><dd class="mono">{{ case.block_hash }}</dd></dl></details>
{% if not live %}<a class="textlink" href="/cases/{{ case.case_id }}">Open the full case record →</a>{% endif %}</div></aside></div>
<div class="rafter" data-after>
{% include "graph" %}
{% include "claims" %}
<section class="card"><h2>Future AGI evaluation</h2>{% set dv = note.dual_verification %}{% if dv %}
<p>Hosted <code>{{ dv.hosted_eval }}</code> ({{ dv.hosted_model }}) on the final note: <span class="badge {{ 'passed' if dv.hosted_passed else 'failed' }}">{{ 'pass' if dv.hosted_passed else 'fail' }}</span> · deterministic verifier: <span class="badge {{ 'passed' if dv.deterministic_passed else 'failed' }}">{{ 'pass' if dv.deterministic_passed else 'fail' }}</span></p>
<p><b>Dual verification: {{ dv.status|replace('_', ' ') }}</b> · action: {{ dv.action }}. {{ dv.label }}.</p><ul class="flaglist">{% for r in dv.reasons or [] %}<li>{{ r }}</li>{% endfor %}</ul>
<p class="meta">Eval id <span class="mono">{{ dv.hosted_eval_id }}</span>{% if dv.trace_id %} · trace <span class="mono">{{ dv.trace_id }}</span>{% endif %}. Receipt in the Future AGI dashboard is confirmed by a person, not by this page.</p>
{% else %}<p>No hosted Future AGI evaluation was stored with this case; it was checked by the deterministic verifier only. Hosted results from other runs are on <a class="textlink" href="/workspace/evaluations">AI Evaluations</a>.</p>{% endif %}</section>
<section class="card review-why"><h2>Why an analyst must review this case</h2><ul class="flaglist">{% for r in reasons %}<li>{{ r }}</li>{% endfor %}</ul>
<p class="meta">Decisions are made in the authenticated analyst workspace; this replay cannot make one.</p></section>
</div></div>
<script src="/static/replay.js" defer></script>
{% endblock %}"""


LIVE = """{% extends "base" %}{% block body %}
<div class="pagehead"><div><p class="eyebrow">Start investigation · Live</p><h1>Run a bounded live investigation</h1>
<p>The model plans and calls tools for real. Evidence comes from recorded, hash-verified blocks, so there are no
blockchain requests. Every claim is re-checked by the deterministic verifier, and the result cannot approve or
dismiss anything.</p></div><a class="action ghost" href="/investigate">← Recorded replays</a></div>
{% if error %}<p class="banner" role="alert">{{ error }}</p>{% endif %}
<section class="card"><h2>Limits for this server</h2><dl class="sfacts">
<dt>Budget approved by</dt><dd>{{ status.authorized_by or 'no authorization: live runs are off' }}</dd>
<dt>Model requests left</dt><dd>{{ status.llm_attempts_remaining }}</dd>
<dt>Per run</dt><dd>at most {{ status.limits.llm_calls_per_run }} model requests</dd>
<dt>Your runs left today</dt><dd>{{ status.runs_left_today }} of {{ status.limits.per_client_per_day }}</dd>
<dt>Spacing</dt><dd>one run at a time, {{ status.limits.min_interval_s }} s apart</dd></dl>
<p class="meta">Keys stay on the server. Prompt-injection screening: local pattern screen on untrusted tool text; the
hosted Future AGI check is not enabled on this server.</p></section>
<div class="pickgrid">{% for key, t in targets.items() %}<form class="pick" method="post" action="/live/run">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="target" value="{{ key }}">
<h2>{{ t.title }}</h2><p>{{ t.about }}</p>
<button type="submit" class="action cta"{% if status.busy or not status.authorized or status.runs_left_today < 1 %} disabled{% endif %}>▶ Run live (about 1–3 minutes)</button></form>{% endfor %}</div>
{% endblock %}"""


# Standard investigation card (queue, overview, replay picker). Identifiers live under "Evidence details".
CASECARD = """{% macro case_card(c, cta="Explore investigation") %}<article class="icard s-{{ c.screening.key }}">
<div class="ic-top"><span class="tone tone-{{ c.screening.tone }}">{{ c.screening.label }}</span>{% if c.demo %}<span class="tone tone-neutral">demonstration</span>{% endif %}</div>
<h2>{{ c.title }}</h2>{% if c.angle %}<p class="ic-angle">{{ c.angle }}</p>{% endif %}<p class="ic-desc">{{ c.description }}</p>
<dl class="ic-status"><div><dt>Evidence</dt><dd><span class="tone tone-{{ c.evidence.tone }}">{{ c.evidence.verified }}/{{ c.evidence.total }} claims verified</span></dd></div>
<div><dt>Narrative</dt><dd><span class="tone tone-{{ c.narrative.tone }}">{{ c.narrative.label }}</span></dd></div>
<div><dt>Analyst review</dt><dd><span class="tone tone-{{ c.review.tone }}">{{ c.review.label }}</span></dd></div></dl>
{% if c.chips %}<div class="cc-stats">{% for x in c.chips %}<span class="chip">{{ x }}</span>{% endfor %}</div>{% endif %}
<p class="ic-meta">{{ c.date }} · {{ c.chain }} · block {{ "{:,}".format(c.height) if c.height is number else c.height }}</p>
<details class="ic-ids"><summary>Evidence details</summary><dl>
<dt>Case ID</dt><dd class="mono">{{ c.ids.case_id }}</dd>
<dt>Signal</dt><dd class="mono">{{ c.ids.signal }} · {{ c.ids.signal_status }}</dd>
<dt>Signal ID</dt><dd class="mono">{{ c.ids.signal_id }}</dd>
<dt>Block hash</dt><dd class="mono">{{ c.ids.block_hash }}</dd>
{% if c.ids.txids %}<dt>Transactions cited</dt><dd class="mono">{% for x in c.ids.txids %}<span>{{ x }}</span>{% endfor %}{% if c.ids.txids_more %}<span>+{{ c.ids.txids_more }} more</span>{% endif %}</dd>{% endif %}
{% if c.ids.addresses %}<dt>Addresses cited</dt><dd class="mono">{% for x in c.ids.addresses %}<span>{{ x }}</span>{% endfor %}{% if c.ids.addresses_more %}<span>+{{ c.ids.addresses_more }} more</span>{% endif %}</dd>{% endif %}
</dl></details>
<a class="action ic-go" href="{{ c.href }}">{{ cta }} →</a></article>{% endmacro %}"""
