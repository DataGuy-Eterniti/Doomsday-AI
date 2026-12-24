"""Original, dependency-free visual shell for the local intelligence console."""
from __future__ import annotations

import csv
import hashlib
import json

from src.provenance import REPO_ROOT

BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{% block title %}DOOMSDAYAI{% endblock %}</title>
<style>
:root{color-scheme:light;--bg:#faf8f3;--surface:#fff;--sand:#f3efe6;--sand2:#ece6da;--line:#e5dfd3;--line2:#d6cfc0;--ink:#1d1c1a;--ink2:#3a3833;--muted:#6f6a60;--faint:#9a948a;
--clay:#c4623f;--clay2:#a9502f;--ok:#2d7a57;--okbg:#e6f3ec;--warn:#9a6414;--warnbg:#fbf0dc;--bad:#b0301f;--badbg:#fbe9e6;
--rose:linear-gradient(135deg,#fbe1ea 0%,#fdeee6 100%);--peach:linear-gradient(135deg,#fde8cf 0%,#fbf3e7 100%);--mint:linear-gradient(135deg,#d6f3ea 0%,#ecf8f4 100%);--lilac:linear-gradient(135deg,#e7e3fb 0%,#f5effb 100%);--sky:linear-gradient(135deg,#dcecfb 0%,#eef6fb 100%);
--serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;--sans:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Arial,sans-serif;--mono:"Cascadia Mono",Consolas,"SFMono-Regular",monospace;
--r:18px;--shadow:0 1px 2px rgba(29,28,26,.04),0 8px 24px rgba(29,28,26,.05)}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
a{color:var(--ink);text-decoration:none}a:hover{color:var(--clay)}a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--clay);outline-offset:3px;border-radius:6px}
.topbar{position:sticky;top:0;z-index:10;display:flex;align-items:center;gap:22px;padding:14px 36px;background:rgba(250,248,243,.92);backdrop-filter:saturate(1.4) blur(10px);border-bottom:1px solid var(--line)}
.topbar:before{content:'';position:absolute;left:0;right:0;top:0;height:4px;background:var(--ink)}
.brand{display:flex;align-items:center;gap:10px;font:700 19px/1 var(--serif);letter-spacing:.01em;white-space:nowrap}.brand:hover{color:var(--ink)}
.mark{width:30px;height:30px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#f6d9c9 0,#e7a385 45%,#c4623f 100%);box-shadow:inset 0 0 0 1px rgba(0,0,0,.08)}
.brand small{font:600 10px/1 var(--sans);letter-spacing:.16em;text-transform:uppercase;color:var(--muted);margin-left:2px}
.mainnav{display:flex;gap:2px;margin:0 auto;overflow-x:auto;scrollbar-width:none}.mainnav a{padding:8px 13px;border-radius:999px;color:var(--ink2);font-size:14.5px;white-space:nowrap}.mainnav a:hover{background:var(--sand);color:var(--ink)}.mainnav a.active{background:var(--ink);color:#fff}
.topactions{display:flex;gap:10px;align-items:center}.mode{display:inline-flex;gap:7px;align-items:center;padding:7px 13px;border:1px solid var(--line2);border-radius:999px;font-size:12.5px;color:var(--ink2);background:var(--surface);white-space:nowrap}.dot{width:7px;height:7px;border-radius:50%;background:var(--ok)}.mode.demo .dot{background:var(--warn)}
main{max-width:1380px;margin:0 auto;padding:44px 36px 72px}
.pagehead{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:18px;margin-bottom:30px}.pagehead p{margin:8px 0 0;color:var(--muted);max-width:720px;font-size:16px}
h1{font:600 44px/1.1 var(--serif);letter-spacing:-.015em;margin:0}h2{font:600 22px/1.25 var(--serif);letter-spacing:-.005em;margin:0 0 12px}h3{font:600 17px/1.3 var(--serif);margin:0 0 8px}p{margin:8px 0 14px}
.eyebrow,.kindtag,th,.gcol,.navcap{font:600 11px/1.2 var(--sans);letter-spacing:.14em;text-transform:uppercase}.eyebrow{color:var(--clay);margin:0 0 10px}
.muted,.meta{color:var(--muted)}.meta{font-size:13px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:24px 26px;margin:0 0 20px;min-width:0;overflow-wrap:anywhere;box-shadow:var(--shadow)}
.sectionhead{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap}.sectionhead h2{margin:0}.sectionhead>a,.textlink{font-size:14px;font-weight:600;border-bottom:1px solid var(--line2)}.sectionhead>a:hover,.textlink:hover{border-color:var(--clay)}
.split{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:20px}.split>.card{margin:0}.split+section.card,.split+.split{margin-top:20px}.stack{display:grid;gap:20px;margin-bottom:20px}
.badge{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;font:600 11.5px/1.5 var(--sans);letter-spacing:.02em;white-space:nowrap;background:var(--sand);color:var(--ink2)}
.VERIFIED,.approved,.passed{background:var(--okbg);color:var(--ok)}.CONTRADICTED,.UNSUPPORTED,.failed{background:var(--badbg);color:var(--bad)}.UNVERIFIABLE,.pending{background:var(--warnbg);color:var(--warn)}.dismissed{background:var(--sand);color:var(--muted)}
.tabs{display:flex;gap:6px;flex-wrap:wrap}.tabs a{padding:8px 15px;border:1px solid var(--line2);border-radius:999px;font-size:14px;text-transform:capitalize;background:var(--surface)}.tabs a b{margin-left:5px;font-weight:600;color:var(--muted)}.tabs a.on{background:var(--ink);border-color:var(--ink);color:#fff}.tabs a.on b{color:#d8d3c8}
.tablewrap{overflow-x:auto;max-width:100%}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:12px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);background:transparent;font-size:10.5px}tr:last-child td{border-bottom:0}tbody tr:hover td,tr:hover td{background:#fcfaf6}
code,.mono{font-family:var(--mono);font-size:12.5px;overflow-wrap:anywhere;word-break:break-word}code{background:var(--sand);padding:1px 5px;border-radius:5px}
.banner,.err{padding:13px 16px;border-radius:12px;margin-bottom:18px;background:var(--warnbg);color:#6d470d;border:1px solid #efdcb5}.err{background:var(--badbg);color:var(--bad);border-color:#f1c9c2}
button,.action{display:inline-flex;align-items:center;gap:8px;padding:10px 18px;font:600 14px/1.2 var(--sans);border-radius:999px;border:1px solid var(--ink);background:var(--ink);color:#fff;cursor:pointer}button:hover,.action:hover{background:#000;color:#fff}
.action.ghost,button.ghost{background:var(--surface);color:var(--ink);border-color:var(--line2)}.action.ghost:hover{border-color:var(--ink);color:var(--ink)}button.dismiss{background:var(--surface);color:var(--bad);border-color:#e7b5ad}button.dismiss:hover{background:var(--badbg)}
input,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line2);border-radius:12px;padding:10px 12px;width:100%}form.decide{display:flex;align-items:end;gap:10px;flex-wrap:wrap}form.decide label{flex:1;min-width:240px;font-size:13px;color:var(--muted)}
details{border-top:1px solid var(--line);padding:14px 0}summary{cursor:pointer;font-weight:600}
.proof{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.proof span{padding:6px 12px;background:var(--sand);border-radius:999px;color:var(--ink2);font-size:13px}.proof b{color:var(--ink)}
.chip{display:inline-flex;align-items:center;font:600 11.5px/1.4 var(--sans);padding:3px 10px;border-radius:999px;background:var(--surface);border:1px solid var(--line2);color:var(--ink2)}.chip.llm{background:#efeafb;border-color:#d9cff3;color:#4f3d8f}.chip.warnchip{background:var(--warnbg);border-color:#efdcb5;color:var(--warn)}
/* overview */
.funnel{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:12px}.fstep{position:relative;border-radius:16px;padding:18px 18px 16px;background:var(--sand);min-height:112px;display:flex;flex-direction:column;justify-content:space-between}.fstep:nth-child(1){background:var(--sky)}.fstep:nth-child(2){background:var(--lilac)}.fstep:nth-child(3){background:var(--rose)}.fstep:nth-child(4){background:var(--peach)}.fstep:nth-child(5){background:var(--peach)}.fstep:nth-child(6){background:var(--mint)}
.fstep b{font:600 38px/1 var(--serif);letter-spacing:-.02em;font-variant-numeric:tabular-nums}.fstep span{font-size:13px;color:var(--ink2)}.fstep:not(:last-child):after{content:'→';position:absolute;right:-11px;top:50%;transform:translateY(-50%);font-size:13px;color:var(--faint);z-index:1}
.chart{display:flex;gap:6px;align-items:flex-end;height:170px;padding-top:8px;border-bottom:1px solid var(--line)}.column{flex:1;min-width:0;height:100%;display:flex;align-items:flex-end;justify-content:center}.column i{display:block;width:78%;background:linear-gradient(to top,#c4623f,#e8a987);border-radius:6px 6px 2px 2px;min-height:3px;opacity:.9}.column:hover i{opacity:1;background:var(--ink)}.chartlabels{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;margin-top:8px}
.signalrow{display:grid;grid-template-columns:minmax(0,1fr) 40px;gap:6px 10px;align-items:center;margin:14px 0;font-size:14px;text-transform:capitalize}.track{grid-column:1/-1;height:8px;background:var(--sand);overflow:hidden;border-radius:999px}.track i{display:block;height:100%;background:var(--ink);border-radius:999px}.track i.badbar{background:var(--bad)}.signalrow b{text-align:right;font-variant-numeric:tabular-nums}
.shield{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:4px 0 12px}.shield div{border-radius:16px;padding:16px;background:var(--sand)}.shield div:nth-child(1){background:var(--lilac)}.shield .blocked{background:var(--rose)}.shield .zero{background:var(--mint)}.shield b{display:block;font:600 34px/1.05 var(--serif);font-variant-numeric:tabular-nums}.shield .zero b{color:var(--ok)}.shield .blocked b{color:var(--bad)}.shield span{font-size:12.5px;color:var(--ink2)}
.researchrow{display:grid;grid-template-columns:60px 1fr 1fr 80px;gap:12px;align-items:center;margin:12px 0;font-size:13px}.researchrow .track{grid-column:auto;height:9px;margin-top:4px}.researchrow .baseline{background:var(--faint)}.researchrow .negative{color:var(--bad)}.researchrow .positive{color:var(--ok)}
/* queue */
.caselist{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:20px}.casecard{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:22px;overflow:hidden;box-shadow:var(--shadow);transition:transform .18s,box-shadow .18s}.casecard:hover{transform:translateY(-2px);box-shadow:0 2px 4px rgba(29,28,26,.05),0 18px 40px rgba(29,28,26,.09);color:var(--ink)}
.cc-head{display:flex;justify-content:space-between;gap:16px;padding:22px 24px 20px;background:var(--peach)}.k-sanctions .cc-head{background:var(--rose)}.k-alert .cc-head{background:var(--peach)}.k-demo .cc-head{background:var(--lilac)}
.cc-head .kindtag{display:inline-block;padding:5px 11px;border-radius:999px;background:rgba(255,255,255,.7);color:var(--ink2);font-size:10.5px;margin-bottom:12px}.cc-head .who{font:600 21px/1.2 var(--serif)}.cc-head .meta{color:var(--ink2);margin-top:4px}
.scorebox{flex:none;width:104px;height:104px;border-radius:18px;background:var(--surface);box-shadow:0 4px 14px rgba(29,28,26,.09);display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}.scorebox b{font:600 30px/1 var(--serif);font-variant-numeric:tabular-nums}.scorebox span{font-size:10.5px;color:var(--muted);margin-top:6px;line-height:1.2}.scorebox.okc b{color:var(--ok)}.scorebox.badc b{color:var(--bad)}
.cc-body{padding:20px 24px 22px;background:#fbf9f4;flex:1;display:flex;flex-direction:column;gap:14px}.cc-body h2{font-size:20px;margin:0}.cc-stats{display:flex;gap:8px;flex-wrap:wrap}.cc-foot{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:auto;flex-wrap:wrap}.cc-foot .open{font-weight:600}.casecard:hover .open{color:var(--clay)}
/* case */
.hero{padding:0;overflow:hidden}.herohead{display:flex;justify-content:space-between;gap:24px;align-items:flex-start;padding:30px 32px 26px;background:var(--rose)}.hero.k-alert .herohead{background:var(--peach)}.hero.k-demo .herohead{background:var(--lilac)}.herohead h1{font-size:36px;max-width:980px}.herobody{padding:22px 32px 24px}
.badge.big{font-size:12.5px;padding:7px 14px;background:var(--surface)}.badge.big.pending{color:var(--warn)}
.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.kpi{border-radius:16px;padding:16px 18px;background:var(--sand)}.kpi b{display:block;font:600 32px/1.05 var(--serif);font-variant-numeric:tabular-nums}.kpi span{color:var(--ink2);font-size:12.5px}.kpi.good b{color:var(--ok)}.kpi.bad b{color:var(--bad)}.kpi.alert{background:var(--rose)}.kpi.alert b{color:var(--bad)}
.trace{list-style:none;display:flex;margin:6px 0 0;padding:0;overflow-x:auto}.tstep{position:relative;flex:1 0 112px;display:flex;flex-direction:column;align-items:center;text-align:center;gap:3px;padding:34px 8px 4px;font-size:12.5px;min-width:112px}.tstep:before{content:'';position:absolute;top:15px;left:0;right:0;height:2px;background:var(--line2)}.tstep:first-child:before{left:50%}.tstep:last-child:before{right:50%}
.tdot{position:absolute;top:2px;left:50%;transform:translateX(-50%);width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font:600 12px var(--sans);background:var(--ink);color:#fff;box-shadow:0 0 0 4px var(--surface)}.tstep b{text-transform:capitalize;font-weight:600}.tstep .mono{color:var(--muted);font-size:11px}
.tstep.fail .tdot{background:var(--bad)}.tstep.pending .tdot{background:var(--surface);color:var(--warn);border:2px dashed var(--warn)}.tstep.verify .tdot{border-radius:9px;background:var(--ok)}.tev{font:600 10.5px var(--mono);color:var(--clay2);background:#fbeee7;border-radius:999px;padding:1px 7px}@keyframes pulse{50%{box-shadow:0 0 0 4px var(--surface),0 0 0 9px rgba(154,100,20,.15)}}.tstep.pending .tdot{animation:pulse 2.2s infinite}
.graphwrap{position:relative;background:radial-gradient(circle at 1px 1px,#e9e3d6 1px,transparent 0) 0 0/22px 22px,#fdfcf9;border:1px solid var(--line);border-radius:16px;padding:10px;overflow-x:auto}#evidence-graph{display:block;width:100%;min-width:760px;height:auto}
.gcol{fill:var(--muted)}.gedge path{fill:none;stroke-width:1.9;transition:opacity .2s,stroke-width .2s}.gedge text{fill:var(--ink2);font:11px var(--mono);paint-order:stroke;stroke:#fdfcf9;stroke-width:5px}
.gedge.contains path{stroke:#b9b2a5}.gedge.output path{stroke:#2d7a57}.gedge.input path{stroke:#c4623f;stroke-dasharray:6 4}.gedge.listed path{stroke:#b0301f;stroke-width:2.4}.gedge:not(.s-VERIFIED) path{stroke:#b0301f;stroke-dasharray:2 4}.m-contains{fill:#b9b2a5}.m-output{fill:#2d7a57}.m-input{fill:#c4623f}.m-listed,.m-bad{fill:#b0301f}
.gnode{cursor:pointer;outline:none}.gnode rect{fill:#fff;stroke:var(--line2);stroke-width:1.3;filter:drop-shadow(0 2px 4px rgba(29,28,26,.06));transition:stroke .2s}.gnode:hover rect,.gnode:focus-visible rect{stroke:var(--ink);stroke-width:2}.gnode .glabel{fill:var(--ink);font:600 13px var(--mono)}.gnode .gsub{fill:var(--muted);font:11.5px var(--sans)}
.gnode.block rect{fill:#f3efe6}.gnode.address.s-VERIFIED rect{stroke:#bfe0cf}.gnode.entity rect{fill:#fbe1ea;stroke:#b0301f;stroke-width:1.8}.gnode.entity .glabel{fill:#7c1d12;font:700 14px var(--serif)}.gnode:not(.s-VERIFIED) rect{stroke:#b0301f;stroke-dasharray:4 3;fill:#fff7f5}.gwarn{fill:var(--bad);font-weight:800}
#evidence-graph.focus .gnode:not(.on):not(.near),#evidence-graph.focus .gedge:not(.on){opacity:.14}#evidence-graph.focus .gedge.on path{stroke-width:3.2}.gnode.on rect{stroke:var(--clay);stroke-width:2.6}#evidence-graph.hide-input .gedge.input,#evidence-graph.hide-output .gedge.output,#evidence-graph.hide-listed .gedge.listed{display:none}
.gpanel{position:absolute;top:14px;right:14px;width:310px;max-height:calc(100% - 28px);overflow:auto;background:var(--surface);border:1px solid var(--line2);border-radius:16px;padding:16px;box-shadow:0 18px 44px rgba(29,28,26,.16)}.gpanel b[data-f=kind]{text-transform:capitalize;font:600 17px var(--serif)}.gpanel dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:12px;margin:10px 0}.gpanel dt{color:var(--muted)}.gpanel dd{margin:0}button.ghost{padding:2px 8px;font-size:18px;border:0}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}.chips .chip{font-family:var(--mono)}
.legend{display:flex;flex-wrap:wrap;gap:18px;margin-top:12px;font-size:12.5px;color:var(--muted)}.legend span{display:inline-flex;align-items:center;gap:7px}.lg{width:13px;height:13px;border-radius:4px;border:2px solid}.lg.VERIFIED{border-color:#bfe0cf;background:#fff}.lg.UNVERIFIABLE{border-color:var(--warn)}.lg.CONTRADICTED{border-color:var(--bad);border-style:dashed}.ln{width:24px;height:0;border-top:2px solid}.ln.output{border-color:#2d7a57}.ln.input{border-color:#c4623f;border-top-style:dashed}.ln.listed{border-color:#b0301f}
.filters{display:flex;gap:14px;font-size:13px;color:var(--ink2)}.filters label{display:inline-flex;gap:6px;align-items:center}.filters input{width:auto;accent-color:var(--ink)}
tr.hl td{background:#fdf1ea!important;box-shadow:inset 3px 0 0 var(--clay)}tr:target td{background:#fdf1ea}.nowrap{white-space:nowrap}
.narrative.unverified>div{background:repeating-linear-gradient(135deg,#f6f1e7 0 10px,#f1ebdf 10px 20px);color:var(--muted)}
.flaglist{margin:8px 0 0;padding-left:18px}.flaglist li{margin:4px 0}.warnbanner{background:#fbefd9;border:1px solid #ecd3a4;color:#6b4a0e;border-radius:12px;padding:12px 16px;margin:0 0 14px}
.narrative{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.narrative>div{background:var(--sand);border-radius:16px;padding:18px}.narrative h3{font-size:15px;font-family:var(--sans);letter-spacing:.1em;text-transform:uppercase;font-weight:600;color:var(--muted)}.narrative p{margin:0;font-size:15px}
.footer{max-width:1380px;margin:0 auto;padding:0 36px 40px;color:var(--faint);font-size:12.5px;display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap}
@media(max-width:1180px){.topbar{flex-wrap:wrap;padding:12px 20px}.mainnav{order:3;width:100%;margin:0}main{padding:30px 20px 56px}.split,.narrative{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(3,minmax(0,1fr))}.funnel{grid-template-columns:repeat(3,minmax(0,1fr))}.fstep:after{display:none}}
@media(max-width:680px){h1{font-size:32px}.herohead{flex-direction:column;padding:22px}.herohead h1{font-size:27px}.herobody{padding:18px 22px}.kpis,.funnel,.shield{grid-template-columns:repeat(2,minmax(0,1fr))}.card{padding:18px}.caselist{grid-template-columns:1fr}.cc-head{flex-direction:column-reverse}.scorebox{width:auto;height:auto;flex-direction:row;gap:10px;padding:12px 16px}.scorebox span{margin:0}.gpanel{position:static;width:auto;margin-top:10px}.tablewrap table{min-width:560px}.brand small{display:none}}
</style></head><body>
<header class="topbar"><a class="brand" href="/workspace/overview"><span class="mark" aria-hidden="true"></span>DOOMSDAY AI<small>Financial crime intelligence</small></a>
<nav class="mainnav" aria-label="Main navigation">{% set short = {"overview":"Overview","monitor":"Monitor","alerts":"Alerts","/":"Investigations","sanctions":"Sanctions","statistics":"Statistics","evaluations":"Evaluations","audit":"Audit","settings":"Settings"} %}
{% for key,label in navigation %}<a class="{{ 'active' if active==key else '' }}" href="{{ '/' if key == '/' else '/workspace/' + key }}"{% if active==key %} aria-current="page"{% endif %}>{{ short.get(key, label) }}</a>{% endfor %}</nav>
<div class="topactions"><span class="mode {{ 'demo' if demo_mode else '' }}"><span class="dot"></span>{{ 'Local demo · read-only' if demo_mode else 'Analyst workspace' }}</span></div></header>
<main>{% block body %}{% endblock %}</main>
<footer class="footer"><span>DOOMSDAY AI · evidence-verified investigations for compliance teams</span><span>Every decision is made by a named analyst. Screening matches are for review, not findings of wrongdoing.</span></footer></body></html>"""

OVERVIEW = """
<section class="card"><div class="sectionhead"><h2>Detection pipeline</h2><span class="meta">From verified blocks to a named analyst's decision</span></div>
<div class="funnel">{% for label, value, cls in overview.funnel %}<div class="fstep {{ cls }}"><b>{{ value }}</b><span>{{ label }}</span></div>{% endfor %}</div></section>
<div class="split"><section class="card"><div class="sectionhead"><h2>Recorded blockchain activity</h2><a href="/workspace/monitor">Explore blocks</a></div><p class="meta">Transactions per verified block · latest {{ overview.blocks|length }} recorded blocks</p>
{% if overview.blocks %}<div class="chart" role="img" aria-label="Recorded transaction count by block">{% for b in overview.blocks %}<div class="column" title="Block {{ b.height }}: {{ b.tx_count }} transactions"><i style="height:{{ b.pct }}%"></i></div>{% endfor %}</div><div class="chartlabels"><span>Block {{ overview.blocks[0].height }}</span><span>Peak {{ overview.max_tx }} transactions</span><span>Block {{ overview.blocks[-1].height }}</span></div>{% else %}<p class="muted">No recorded blocks yet.</p>{% endif %}</section>
<section class="card"><div class="sectionhead"><h2>Signals for review</h2><a href="/workspace/alerts">All signals</a></div><p class="meta">Alerts and sanctions screening matches</p>
{% for s in overview.signals %}<div class="signalrow"><span>{{ s.name }}</span><b>{{ s.count }}</b><span class="track"><i style="width:{{ s.pct }}%"></i></span></div>{% else %}<p class="muted">No alerts recorded.</p>{% endfor %}</section></div>
<div class="split" style="margin-top:20px"><section class="card"><div class="sectionhead"><h2>Latest investigations</h2><a href="/">Open queue</a></div><div class="tablewrap"><table><tr><th>Signal</th><th>Case</th><th>Claims verified</th><th>Status</th></tr>{% for c in overview.cases %}<tr><td style="text-transform:capitalize">{{ c.signal }}</td><td><a class="textlink" href="/cases/{{ c.id }}">Block {{ c.height }}</a></td><td>{{ c.verified }}/{{ c.total }}</td><td><span class="badge {{ c.status }}">{{ 'awaiting analyst' if c.status == 'pending' else c.status }}</span></td></tr>{% else %}<tr><td colspan="4">No cases yet.</td></tr>{% endfor %}</table></div></section>
<section class="card"><div class="sectionhead"><h2>Hallucination control</h2><a href="/workspace/evaluations">Evaluations</a></div>
<div class="shield"><div><b>{{ overview.llm_checked }}</b><span>claims written by the live model, re-checked against source</span></div>
<div class="blocked"><b>{{ overview.llm_blocked }}</b><span>rejected by the verifier</span></div>
<div class="{{ 'zero' if overview.unverified_in_notes == 0 else 'blocked' }}"><b>{{ overview.unverified_in_notes }}</b><span>unverified claims in a final case</span></div></div>
<div class="proof"><span><b>{{ overview.verified }}/{{ overview.claims }}</b> case claims verified</span><span><b>{{ overview.evaluated }}</b> cases with Future AGI local checks</span><span>Hosted tracing: <b>not yet verified</b></span></div></section></div>
"""

RESEARCH = """
{% if research %}<section class="card"><div class="sectionhead"><h2>Temporal robustness · E013</h2><span class="badge passed">Manifest verified</span></div><p class="meta">BitcoinHeist historical address-day benchmark · average precision (AP) · bars relative to largest AP shown</p><div class="researchrow"><b>Year</b><b>Baseline AP</b><b>Digit AP</b><b>Δ AP %</b></div>
{% for r in research %}<div class="researchrow"><b>{{ r.year }}</b><span>{{ r.base }}<span class="track" style="display:block"><i class="baseline" style="width:{{ r.base_pct }}%"></i></span></span><span>{{ r.digit }}<span class="track" style="display:block"><i style="width:{{ r.digit_pct }}%"></i></span></span><b class="{{ 'positive' if r.delta>0 else 'negative' }}">{{ '%+.2f'|format(r.delta) }}%</b></div>{% if r.underpowered %}<p class="meta">{{ r.year }}: only {{ r.positives }} positive; descriptive only.</p>{% endif %}{% endfor %}
<div class="banner">Digit features did not consistently improve historical ranking. Benford-inspired statistics remain supplementary screening evidence, not an independent fraud detector.</div></section>{% else %}<section class="card"><h2>E013 research evidence</h2><p class="muted">No verified E013 export available.</p></section>{% endif %}
"""

def verified_research():
    """Read a verified aggregate export only; do not trust unchecked paths."""
    for root in sorted((REPO_ROOT / "results/raw").glob("E013_*"), reverse=True):
        try:
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8-sig"))
            required = {"E013_results.json", "E013_temporal_evaluation.pdf", "E013_temporal_evaluation.png", "E013_temporal_evaluation.svg", "temporal_summary.csv"}
            for name in required:
                data = (root / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != manifest[name]["sha256"].lower() or len(data) != manifest[name]["bytes"]:
                    raise ValueError("artifact integrity failure")
            with (root / "temporal_summary.csv").open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            out = []
            for r in rows:
                base, digit = float(r["Baseline_AP"]), float(r["Benford_AP"])
                if not (0 <= base <= 1 and 0 <= digit <= 1):
                    raise ValueError("invalid AP")
                out.append(dict(year=int(r["Year"]), base=f"{base:.6f}", digit=f"{digit:.6f}",
                                base_pct=base*100, digit_pct=digit*100, delta=float(r["AP_Change_Pct"]),
                                underpowered=r["Status"] != "eligible_for_exploratory_comparison", positives=int(r["Positives"])))
            maximum = max((max(r["base_pct"], r["digit_pct"]) for r in out), default=0)
            if maximum:
                for r in out:
                    r["base_pct"] = round(r["base_pct"] / maximum * 100, 2)
                    r["digit_pct"] = round(r["digit_pct"] / maximum * 100, 2)
            return out
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            continue
    return []
