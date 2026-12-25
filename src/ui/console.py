"""Original, dependency-free visual shell for the local intelligence console."""
from __future__ import annotations

import csv
import hashlib
import json

from src.provenance import REPO_ROOT

BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{% block title %}{{ title or 'Workspace' }}{% endblock %} · DOOMSDAY AI</title>
<link rel="icon" type="image/svg+xml" href="/static/brand/favicon.svg">
<style>
:root{color-scheme:light;--obsidian:#10251F;--forest:#164E3D;--emerald:#4DAE88;--ivory:#F7F6F0;
--bg:#F7F6F0;--surface:#fff;--sand:#f1efe7;--sand2:#e9e6dc;--line:#e4e1d6;--line2:#d5d1c4;--ink:#14201c;--ink2:#34403b;--muted:#66706b;--faint:#98a09b;
--clay:#164E3D;--clay2:#10251F;--ok:#1f7a55;--okbg:#e3f1ea;--warn:#93600f;--warnbg:#fbf1dd;--bad:#a8321f;--badbg:#f9e8e4;
--rose:linear-gradient(135deg,#f7e9e5 0%,#fbf3ef 100%);--peach:linear-gradient(135deg,#f1eee4 0%,#f8f6ef 100%);--mint:linear-gradient(135deg,#e1f0e8 0%,#eef6f1 100%);--lilac:linear-gradient(135deg,#eaece8 0%,#f5f5f1 100%);--sky:linear-gradient(135deg,#e5efec 0%,#f2f6f4 100%);
--serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;--sans:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Arial,sans-serif;--mono:"Cascadia Mono",Consolas,"SFMono-Regular",monospace;
--r:14px;--shadow:0 1px 2px rgba(16,37,31,.04),0 6px 20px rgba(16,37,31,.05);--side:252px}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased;overflow-x:hidden}
a{color:var(--ink);text-decoration:none}a:hover{color:var(--forest)}a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible,label:focus-visible{outline:2px solid var(--emerald);outline-offset:3px;border-radius:6px}
.skip{position:absolute;left:-999px;top:8px;z-index:100;background:var(--surface);padding:8px 14px;border-radius:8px}.skip:focus{left:12px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
/* shell */
.sidebar{position:fixed;inset:0 auto 0 0;width:var(--side);background:var(--obsidian);color:#dfe7e2;display:flex;flex-direction:column;z-index:40;transition:width .18s ease,transform .2s ease}
.brand{display:flex;align-items:center;gap:13px;padding:20px 18px 18px;color:var(--ivory);border-bottom:1px solid rgba(247,246,240,.08);min-width:0}.brand:hover{color:var(--ivory)}
.brand svg{flex:none;display:block;width:52px;height:52px;filter:drop-shadow(0 2px 6px rgba(0,0,0,.25))}.brand span{display:flex;flex-direction:column;justify-content:center;min-width:0}.brand b{display:block;font:700 18px/1.15 var(--serif);letter-spacing:.035em;white-space:nowrap}.brand small{display:block;font:600 10px/1.35 var(--sans);letter-spacing:.14em;text-transform:uppercase;color:#8fb3a3;margin-top:5px;white-space:normal;overflow-wrap:normal}
.navscroll{flex:1;overflow-y:auto;padding:10px 12px 16px;scrollbar-width:thin}
.navgroup{margin-top:14px}.navcap{display:block;padding:0 10px 6px;color:#7f998e;font-size:10.5px}
.navlink{position:relative;display:flex;align-items:center;gap:12px;padding:9px 10px;margin:1px 0;border-radius:9px;color:#cdd8d3;font-size:14.5px;white-space:nowrap}
.navlink svg{flex:none;width:19px;height:19px;stroke:currentColor;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.navlink:hover{background:rgba(247,246,240,.06);color:var(--ivory)}.navlink.active{background:rgba(77,174,136,.16);color:var(--ivory);font-weight:600}.navlink.active:before{content:'';position:absolute;left:-12px;top:8px;bottom:8px;width:3px;border-radius:0 3px 3px 0;background:var(--emerald)}
.navlink .count{margin-left:auto;font:600 11px/1.6 var(--sans);padding:0 7px;border-radius:999px;background:rgba(77,174,136,.22);color:#bfe3d3}
.sidefoot{padding:14px 18px 18px;border-top:1px solid rgba(247,246,240,.08);font-size:11.5px;line-height:1.5;color:#7f998e}.sidefoot b{color:#bfe3d3;font-weight:600}
.workspace{margin-left:var(--side);min-width:0;transition:margin .18s ease}
.appbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:14px;height:62px;padding:0 28px;background:rgba(247,246,240,.94);backdrop-filter:saturate(1.3) blur(10px);border-bottom:1px solid var(--line)}
.iconbtn{display:inline-grid;place-items:center;width:36px;height:36px;border-radius:9px;border:1px solid var(--line2);background:var(--surface);color:var(--ink2);cursor:pointer;flex:none}.iconbtn:hover{border-color:var(--forest);color:var(--forest)}.iconbtn svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round}
.menubtn{display:none}
.crumbs{min-width:0;display:flex;flex-direction:column;line-height:1.2}.crumbs span{font:600 10.5px/1.2 var(--sans);letter-spacing:.14em;text-transform:uppercase;color:var(--muted)}.crumbs b{font:600 16px/1.3 var(--sans);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.search{margin-left:auto;position:relative;flex:0 1 340px;min-width:0}.search input{height:38px;padding:8px 12px 8px 36px;border-radius:10px;font-size:14px;background:var(--surface)}.search svg{position:absolute;left:11px;top:11px;width:16px;height:16px;stroke:var(--muted);fill:none;stroke-width:1.8;stroke-linecap:round}
.mode{display:inline-flex;gap:7px;align-items:center;padding:7px 12px;border:1px solid var(--line2);border-radius:999px;font-size:12.5px;color:var(--ink2);background:var(--surface);white-space:nowrap}.dot{width:7px;height:7px;border-radius:50%;background:var(--ok)}.mode.demo .dot{background:var(--warn)}
main{max-width:1360px;margin:0 auto;padding:34px 32px 64px}
.pagehead{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:18px;margin-bottom:26px}.pagehead p{margin:8px 0 0;color:var(--muted);max-width:760px;font-size:15.5px}
h1{font:600 38px/1.12 var(--serif);letter-spacing:-.015em;margin:0}h2{font:600 21px/1.25 var(--serif);letter-spacing:-.005em;margin:0 0 12px}h3{font:600 17px/1.3 var(--serif);margin:0 0 8px}p{margin:8px 0 14px}
.eyebrow,.kindtag,th,.gcol,.navcap{font:600 11px/1.2 var(--sans);letter-spacing:.14em;text-transform:uppercase}.eyebrow{color:var(--forest);margin:0 0 10px}
.muted,.meta{color:var(--muted)}.meta{font-size:13px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:24px 26px;margin:0 0 20px;min-width:0;overflow-wrap:anywhere;box-shadow:var(--shadow)}
.sectionhead{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px;flex-wrap:wrap}.sectionhead h2{margin:0}.sectionhead>a,.textlink{font-size:14px;font-weight:600;border-bottom:1px solid var(--line2)}.sectionhead>a:hover,.textlink:hover{border-color:var(--clay)}
.split{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:20px}.split>.card{margin:0}.split+section.card,.split+.split{margin-top:20px}.stack{display:grid;gap:20px;margin-bottom:20px}
.badge{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;font:600 11.5px/1.5 var(--sans);letter-spacing:.02em;white-space:nowrap;background:var(--sand);color:var(--ink2)}
.VERIFIED,.approved,.passed{background:var(--okbg);color:var(--ok)}.CONTRADICTED,.UNSUPPORTED,.failed{background:var(--badbg);color:var(--bad)}.UNVERIFIABLE,.pending{background:var(--warnbg);color:var(--warn)}.dismissed{background:var(--sand);color:var(--muted)}
.tabs{display:flex;gap:6px;flex-wrap:wrap}.tabs a{padding:8px 15px;border:1px solid var(--line2);border-radius:999px;font-size:14px;text-transform:capitalize;background:var(--surface)}.tabs a b{margin-left:5px;font-weight:600;color:var(--muted)}.tabs a.on{background:var(--ink);border-color:var(--ink);color:#fff}.tabs a.on b{color:#d8d3c8}
.tablewrap{overflow-x:auto;max-width:100%}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:12px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);background:transparent;font-size:10.5px}tr:last-child td{border-bottom:0}tbody tr:hover td,tr:hover td{background:#f9f8f3}
code,.mono{font-family:var(--mono);font-size:12.5px;overflow-wrap:anywhere;word-break:break-word}code{background:var(--sand);padding:1px 5px;border-radius:5px}
.banner,.err{padding:13px 16px;border-radius:12px;margin-bottom:18px;background:var(--warnbg);color:#6d470d;border:1px solid #efdcb5}.err{background:var(--badbg);color:var(--bad);border-color:#f1c9c2}
button,.action{display:inline-flex;align-items:center;gap:8px;padding:10px 18px;font:600 14px/1.2 var(--sans);border-radius:999px;border:1px solid var(--ink);background:var(--ink);color:#fff;cursor:pointer}button:hover,.action:hover{background:#000;color:#fff}
.action.ghost,button.ghost{background:var(--surface);color:var(--ink);border-color:var(--line2)}.action.ghost:hover{border-color:var(--ink);color:var(--ink)}button.dismiss{background:var(--surface);color:var(--bad);border-color:#e7b5ad}button.dismiss:hover{background:var(--badbg)}
input,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line2);border-radius:12px;padding:10px 12px;width:100%}form.decide{display:flex;align-items:end;gap:10px;flex-wrap:wrap}form.decide label{flex:1;min-width:240px;font-size:13px;color:var(--muted)}
details{border-top:1px solid var(--line);padding:14px 0}summary{cursor:pointer;font-weight:600}
.proof{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.proof span{padding:6px 12px;background:var(--sand);border-radius:999px;color:var(--ink2);font-size:13px}.proof b{color:var(--ink)}
.chip{display:inline-flex;align-items:center;font:600 11.5px/1.4 var(--sans);padding:3px 10px;border-radius:999px;background:var(--surface);border:1px solid var(--line2);color:var(--ink2)}.chip.llm{background:#e8f1ec;border-color:#c7ded1;color:#164E3D}.chip.warnchip{background:var(--warnbg);border-color:#efdcb5;color:var(--warn)}
/* overview */
.funnel{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:12px}.fstep{position:relative;border-radius:16px;padding:18px 18px 16px;background:var(--sand);min-height:112px;display:flex;flex-direction:column;justify-content:space-between}.fstep:nth-child(1){background:var(--sky)}.fstep:nth-child(2){background:var(--lilac)}.fstep:nth-child(3){background:var(--rose)}.fstep:nth-child(4){background:var(--peach)}.fstep:nth-child(5){background:var(--peach)}.fstep:nth-child(6){background:var(--mint)}
.fstep b{font:600 38px/1 var(--serif);letter-spacing:-.02em;font-variant-numeric:tabular-nums}.fstep span{font-size:13px;color:var(--ink2)}.fstep:not(:last-child):after{content:'→';position:absolute;right:-11px;top:50%;transform:translateY(-50%);font-size:13px;color:var(--faint);z-index:1}
.chart{display:flex;gap:6px;align-items:flex-end;height:170px;padding-top:8px;border-bottom:1px solid var(--line)}.column{flex:1;min-width:0;height:100%;display:flex;align-items:flex-end;justify-content:center}.column i{display:block;width:78%;background:linear-gradient(to top,#164E3D,#4DAE88);border-radius:6px 6px 2px 2px;min-height:3px;opacity:.9}.column:hover i{opacity:1;background:var(--ink)}.chartlabels{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;margin-top:8px}
.signalrow{display:grid;grid-template-columns:minmax(0,1fr) 40px;gap:6px 10px;align-items:center;margin:14px 0;font-size:14px;text-transform:capitalize}.track{grid-column:1/-1;height:8px;background:var(--sand);overflow:hidden;border-radius:999px}.track i{display:block;height:100%;background:var(--ink);border-radius:999px}.track i.badbar{background:var(--bad)}.signalrow b{text-align:right;font-variant-numeric:tabular-nums}
.shield{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:4px 0 12px}.shield div{border-radius:16px;padding:16px;background:var(--sand)}.shield div:nth-child(1){background:var(--lilac)}.shield .blocked{background:var(--rose)}.shield .zero{background:var(--mint)}.shield b{display:block;font:600 34px/1.05 var(--serif);font-variant-numeric:tabular-nums}.shield .zero b{color:var(--ok)}.shield .blocked b{color:var(--bad)}.shield span{font-size:12.5px;color:var(--ink2)}
.researchrow{display:grid;grid-template-columns:60px 1fr 1fr 80px;gap:12px;align-items:center;margin:12px 0;font-size:13px}.researchrow .track{grid-column:auto;height:9px;margin-top:4px}.researchrow .baseline{background:var(--faint)}.researchrow .negative{color:var(--bad)}.researchrow .positive{color:var(--ok)}
/* queue */
.caselist{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,380px),1fr));gap:20px}.casecard{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:22px;overflow:hidden;box-shadow:var(--shadow);transition:transform .18s,box-shadow .18s}.casecard:hover{transform:translateY(-2px);box-shadow:0 2px 4px rgba(29,28,26,.05),0 18px 40px rgba(29,28,26,.09);color:var(--ink)}
.cc-head{display:flex;justify-content:space-between;gap:16px;padding:22px 24px 20px;background:var(--peach)}.k-sanctions .cc-head{background:var(--rose)}.k-alert .cc-head{background:var(--peach)}.k-demo .cc-head{background:var(--lilac)}
.cc-head .kindtag{display:inline-block;padding:5px 11px;border-radius:999px;background:rgba(255,255,255,.7);color:var(--ink2);font-size:10.5px;margin-bottom:12px}.cc-head .who{font:600 21px/1.2 var(--serif)}.cc-head .meta{color:var(--ink2);margin-top:4px}
.scorebox{flex:none;width:104px;height:104px;border-radius:18px;background:var(--surface);box-shadow:0 4px 14px rgba(29,28,26,.09);display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}.scorebox b{font:600 30px/1 var(--serif);font-variant-numeric:tabular-nums}.scorebox span{font-size:10.5px;color:var(--muted);margin-top:6px;line-height:1.2}.scorebox.okc b{color:var(--ok)}.scorebox.badc b{color:var(--bad)}
.cc-body{padding:20px 24px 22px;background:#fbfaf6;flex:1;display:flex;flex-direction:column;gap:14px}.cc-body h2{font-size:20px;margin:0}.cc-stats{display:flex;gap:8px;flex-wrap:wrap}.cc-foot{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:auto;flex-wrap:wrap}.cc-foot .open{font-weight:600}.casecard:hover .open{color:var(--clay)}
/* case */
.hero{padding:0;overflow:hidden}.herohead{display:flex;justify-content:space-between;gap:24px;align-items:flex-start;padding:30px 32px 26px;background:var(--rose)}.hero.k-alert .herohead{background:var(--peach)}.hero.k-demo .herohead{background:var(--lilac)}.herohead h1{font-size:36px;max-width:980px}.herobody{padding:22px 32px 24px}
.badge.big{font-size:12.5px;padding:7px 14px;background:var(--surface)}.badge.big.pending{color:var(--warn)}
.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.kpi{border-radius:16px;padding:16px 18px;background:var(--sand)}.kpi b{display:block;font:600 32px/1.05 var(--serif);font-variant-numeric:tabular-nums}.kpi span{color:var(--ink2);font-size:12.5px}.kpi.good b{color:var(--ok)}.kpi.bad b{color:var(--bad)}.kpi.alert{background:var(--rose)}.kpi.alert b{color:var(--bad)}
.trace{list-style:none;display:flex;margin:6px 0 0;padding:0;overflow-x:auto}.tstep{position:relative;flex:1 0 112px;display:flex;flex-direction:column;align-items:center;text-align:center;gap:3px;padding:34px 8px 4px;font-size:12.5px;min-width:112px}.tstep:before{content:'';position:absolute;top:15px;left:0;right:0;height:2px;background:var(--line2)}.tstep:first-child:before{left:50%}.tstep:last-child:before{right:50%}
.tdot{position:absolute;top:2px;left:50%;transform:translateX(-50%);width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font:600 12px var(--sans);background:var(--ink);color:#fff;box-shadow:0 0 0 4px var(--surface)}.tstep b{text-transform:capitalize;font-weight:600}.tstep .mono{color:var(--muted);font-size:11px}
.tstep.fail .tdot{background:var(--bad)}.tstep.pending .tdot{background:var(--surface);color:var(--warn);border:2px dashed var(--warn)}.tstep.verify .tdot{border-radius:9px;background:var(--ok)}.tev{font:600 10.5px var(--mono);color:var(--clay2);background:#e3f1ea;border-radius:999px;padding:1px 7px}@keyframes pulse{50%{box-shadow:0 0 0 4px var(--surface),0 0 0 9px rgba(154,100,20,.15)}}.tstep.pending .tdot{animation:pulse 2.2s infinite}
.graphwrap{position:relative;background:radial-gradient(circle at 1px 1px,#e4e2d8 1px,transparent 0) 0 0/22px 22px,#fbfaf6;border:1px solid var(--line);border-radius:16px;padding:10px;overflow-x:auto}#evidence-graph{display:block;width:100%;min-width:760px;height:auto}
.gcol{fill:var(--muted)}.gedge path{fill:none;stroke-width:1.9;transition:opacity .2s,stroke-width .2s}.gedge text{fill:var(--ink2);font:11px var(--mono);paint-order:stroke;stroke:#fbfaf6;stroke-width:5px}
.gedge.contains path{stroke:#b9b2a5}.gedge.output path{stroke:#2d7a57}.gedge.input path{stroke:#164E3D;stroke-dasharray:6 4}.gedge.listed path{stroke:#b0301f;stroke-width:2.4}.gedge:not(.s-VERIFIED) path{stroke:#b0301f;stroke-dasharray:2 4}.m-contains{fill:#b9b2a5}.m-output{fill:#2d7a57}.m-input{fill:#164E3D}.m-listed,.m-bad{fill:#b0301f}
.gnode{cursor:pointer;outline:none}.gnode rect{fill:#fff;stroke:var(--line2);stroke-width:1.3;filter:drop-shadow(0 2px 4px rgba(29,28,26,.06));transition:stroke .2s}.gnode:hover rect,.gnode:focus-visible rect{stroke:var(--ink);stroke-width:2}.gnode .glabel{fill:var(--ink);font:600 13px var(--mono)}.gnode .gsub{fill:var(--muted);font:11.5px var(--sans)}
.gnode.block rect{fill:#f1efe7}.gnode.address.s-VERIFIED rect{stroke:#bfe0cf}.gnode.entity rect{fill:#fbe1ea;stroke:#b0301f;stroke-width:1.8}.gnode.entity .glabel{fill:#7c1d12;font:700 14px var(--serif)}.gnode:not(.s-VERIFIED) rect{stroke:#b0301f;stroke-dasharray:4 3;fill:#fff7f5}.gwarn{fill:var(--bad);font-weight:800}
#evidence-graph.focus .gnode:not(.on):not(.near),#evidence-graph.focus .gedge:not(.on){opacity:.14}#evidence-graph.focus .gedge.on path{stroke-width:3.2}.gnode.on rect{stroke:var(--clay);stroke-width:2.6}#evidence-graph.hide-input .gedge.input,#evidence-graph.hide-output .gedge.output,#evidence-graph.hide-listed .gedge.listed{display:none}
.gpanel{position:absolute;top:14px;right:14px;width:310px;max-height:calc(100% - 28px);overflow:auto;background:var(--surface);border:1px solid var(--line2);border-radius:16px;padding:16px;box-shadow:0 18px 44px rgba(29,28,26,.16)}.gpanel b[data-f=kind]{text-transform:capitalize;font:600 17px var(--serif)}.gpanel dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:12px;margin:10px 0}.gpanel dt{color:var(--muted)}.gpanel dd{margin:0}button.ghost{padding:2px 8px;font-size:18px;border:0}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}.chips .chip{font-family:var(--mono)}
.legend{display:flex;flex-wrap:wrap;gap:18px;margin-top:12px;font-size:12.5px;color:var(--muted)}.legend span{display:inline-flex;align-items:center;gap:7px}.lg{width:13px;height:13px;border-radius:4px;border:2px solid}.lg.VERIFIED{border-color:#bfe0cf;background:#fff}.lg.UNVERIFIABLE{border-color:var(--warn)}.lg.CONTRADICTED{border-color:var(--bad);border-style:dashed}.ln{width:24px;height:0;border-top:2px solid}.ln.output{border-color:#2d7a57}.ln.input{border-color:#164E3D;border-top-style:dashed}.ln.listed{border-color:#b0301f}
.filters{display:flex;gap:14px;font-size:13px;color:var(--ink2)}.filters label{display:inline-flex;gap:6px;align-items:center}.filters input{width:auto;accent-color:var(--ink)}
tr.hl td{background:#eef6f1!important;box-shadow:inset 3px 0 0 var(--clay)}tr:target td{background:#eef6f1}.nowrap{white-space:nowrap}
.narrative.unverified>div{background:repeating-linear-gradient(135deg,#f6f1e7 0 10px,#f1ebdf 10px 20px);color:var(--muted)}
.flaglist{margin:8px 0 0;padding-left:18px}.flaglist li{margin:4px 0}.warnbanner{background:#fbefd9;border:1px solid #ecd3a4;color:#6b4a0e;border-radius:12px;padding:12px 16px;margin:0 0 14px}
.narrative{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}.narrative>div{background:var(--sand);border-radius:16px;padding:18px}.narrative h3{font-size:15px;font-family:var(--sans);letter-spacing:.1em;text-transform:uppercase;font-weight:600;color:var(--muted)}.narrative p{margin:0;font-size:15px}
/* overview */
.hero-o{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:28px;align-items:center;background:var(--obsidian);color:var(--ivory);border-radius:20px;padding:34px 36px;margin-bottom:22px;overflow:hidden;position:relative}
.hero-o:after{content:'';position:absolute;right:-60px;top:-60px;width:320px;height:320px;border-radius:50%;background:radial-gradient(circle,rgba(77,174,136,.22),transparent 70%)}
.hero-o h1{color:var(--ivory);font-size:40px}.hero-o .tag{font:600 12px/1.2 var(--sans);letter-spacing:.18em;text-transform:uppercase;color:var(--emerald)}.hero-o p{color:#c8d6d0;font-size:16px;max-width:620px}
.hero-o .modeline{display:inline-flex;gap:8px;align-items:center;font-size:12.5px;color:#c8d6d0;border:1px solid rgba(247,246,240,.18);border-radius:999px;padding:6px 12px}
.steps{position:relative;z-index:1;display:grid;gap:10px}.steps a{display:flex;align-items:center;gap:14px;padding:12px 14px;border-radius:12px;background:rgba(247,246,240,.06);color:var(--ivory)}.steps a:hover{background:rgba(247,246,240,.11);color:var(--ivory)}.steps i{font:600 11px/1 var(--mono);color:var(--emerald);font-style:normal}.steps b{font-weight:600}.steps span{margin-left:auto;font-size:12.5px;color:#a9bdb4;white-space:nowrap}
.answers{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:22px}
.answer{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:var(--r);padding:20px 20px 18px;box-shadow:var(--shadow);min-width:0}
.answer .q{font:600 11px/1.3 var(--sans);letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}.answer .n{font:600 40px/1.05 var(--serif);margin:12px 0 4px;font-variant-numeric:tabular-nums}.answer .d{font-size:13.5px;color:var(--ink2)}.answer ul{list-style:none;margin:12px 0 0;padding:12px 0 0;border-top:1px solid var(--line);font-size:13px;display:grid;gap:6px}.answer li{display:flex;justify-content:space-between;gap:8px}.answer li span{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.answer .go{margin-top:auto;padding-top:14px;font-size:13.5px;font-weight:600;color:var(--forest)}
.answer.review{border-color:#e7cf9f;background:linear-gradient(180deg,#fffaf0,#fff)}.answer.review .n{color:var(--warn)}.answer.verified .n{color:var(--ok)}
.pill{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:12px;background:var(--sand);color:var(--ink2)}
.results li{padding:12px 0;border-bottom:1px solid var(--line)}.results{list-style:none;margin:0;padding:0}.results li:last-child{border:0}
/* start investigation + replay */
.ctas{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:6px}.action.cta{background:var(--emerald);border-color:var(--emerald);color:#0c1f19;font-size:15px;padding:12px 22px}.action.cta:hover{background:#6cc6a1;border-color:#6cc6a1;color:#0c1f19}
.hero-o.start{grid-template-columns:minmax(0,1.3fr) minmax(0,1fr)}.howto{position:relative;z-index:1;list-style:none;margin:0;padding:0;display:grid;gap:10px;counter-reset:h}.howto li{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;padding:12px 14px;border-radius:12px;background:rgba(247,246,240,.06);counter-increment:h}.howto li:before{content:"0" counter(h);font:600 11px var(--mono);color:var(--emerald)}.howto b{color:var(--ivory)}.howto span{color:#a9bdb4;font-size:13px}
.pickgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,440px),1fr));gap:18px;margin-bottom:22px}.pick{display:flex;flex-direction:column;gap:10px;background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:22px;box-shadow:var(--shadow);transition:transform .18s,box-shadow .18s;min-width:0}.pick:hover{transform:translateY(-2px);box-shadow:0 18px 40px rgba(29,28,26,.09);color:var(--ink)}.pick h2{margin:0;font-size:20px}.pick p{margin:0;color:var(--ink2);font-size:14px}.pick .kindtag{align-self:flex-start;padding:5px 11px;border-radius:999px;background:var(--sand);color:var(--ink2);font-size:10.5px}.pick .go{margin-top:auto;font-weight:600;color:var(--forest)}.chip.okc{background:var(--okbg);border-color:#c7ded1;color:var(--ok)}
.replaymode{border-left:4px solid var(--warn)}.rcontrols{position:sticky;top:70px;z-index:20;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:12px 14px;margin:0 0 18px;background:rgba(255,255,255,.96);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow)}.rcontrols[hidden]{display:none}.rcontrols button{padding:8px 16px;font-size:14px}.rcontrols button.ghost{border:1px solid var(--line2);background:var(--surface);color:var(--ink)}.rcontrols button.ghost:hover{border-color:var(--ink);background:var(--surface);color:var(--ink)}.rprogress{margin-left:auto;font-size:13px;color:var(--muted)}
.rgrid{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:20px;align-items:start;margin-bottom:20px}.rside{position:sticky;top:140px}.rside .card{margin:0}.sfacts{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;font-size:13px;margin:10px 0 14px}.sfacts dt{color:var(--muted)}.sfacts dd{margin:0}
.rsteps{list-style:none;margin:0;padding:0;position:relative;min-width:0}.rsteps:before{content:"";position:absolute;left:15px;top:6px;bottom:6px;width:2px;background:var(--line2)}
.rstep{position:relative;display:flex;gap:14px;padding:0 0 14px}.rdot{position:relative;z-index:1;flex:none;width:32px;height:32px;border-radius:50%;display:grid;place-items:center;font:600 12px var(--sans);background:var(--ink);color:#fff;box-shadow:0 0 0 4px var(--bg)}
.rbody{flex:1;min-width:0;background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:var(--shadow);overflow-wrap:anywhere}.rbody p{margin:6px 0 0;font-size:14px}.rhead{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.rhead b{font-weight:600}.rtime{font:12px var(--mono);color:var(--muted)}.rhead .badge{margin-left:auto}
.rstep.k-think .rdot,.rstep.k-draft .rdot{background:var(--forest)}.rstep.k-tool .rdot{background:#2d5f9a}.rstep.k-check.ok .rdot,.rstep.k-dual.ok .rdot{background:var(--ok)}.rstep.fail .rdot{background:var(--bad)}.rstep.k-hosted .rdot{background:#6b4fa0}.rstep.k-guard.ok .rdot{background:#8a6d1f}.action:disabled,.action[disabled]{opacity:.45;cursor:not-allowed;filter:grayscale(.6)}.rstep.k-human .rdot{background:var(--surface);color:var(--warn);border:2px dashed var(--warn)}
.thought{font-style:italic;color:var(--ink2)}.rargs{color:var(--muted)}.rfacts{margin-top:8px;padding:10px 12px;background:var(--sand);border-radius:10px}.rfacts dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:3px 12px;margin:8px 0 0;font-size:12px}.rfacts dt{color:var(--muted)}.rfacts dd{margin:0}.rproblem{margin-top:8px;padding:10px 12px;background:var(--badbg);border-radius:10px}.rproblem s{color:var(--bad)}
.rstep.rcurrent .rbody{border-color:var(--forest);box-shadow:0 0 0 3px rgba(77,174,136,.18),var(--shadow)}.rhidden{display:none!important}.review-why{border-color:#e7cf9f;background:linear-gradient(180deg,#fffaf0,#fff)}
@media(max-width:1180px){.rgrid,.hero-o.start{grid-template-columns:1fr}.rside{position:static}}
@media(max-width:680px){.rcontrols{position:static}.rprogress{margin-left:0;width:100%}.rbody{padding:12px}.rstep{gap:10px}.rhead .badge{margin-left:0}}
.tone{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font:600 11.5px/1.5 var(--sans);letter-spacing:.01em;border:1px solid transparent;white-space:normal}.tone::before{content:'';width:7px;height:7px;border-radius:50%;background:currentColor;flex:none}.tone-ok{background:var(--okbg);color:var(--ok);border-color:#c7ded1}.tone-warn{background:var(--warnbg);color:var(--warn);border-color:#efdcb5}.tone-bad{background:var(--badbg);color:var(--bad);border-color:#efcdc5}.tone-neutral{background:var(--sand);color:var(--ink2);border-color:var(--line)}.icard{display:flex;flex-direction:column;gap:12px;background:var(--surface);border:1px solid var(--line);border-radius:20px;padding:22px 24px;box-shadow:var(--shadow);min-width:0}.icard.s-alert{border-top:4px solid #d9a441}.icard.s-normal{border-top:4px solid #8fc1a6}.icard.s-insufficient{border-top:4px solid var(--line2)}.ic-top{display:flex;gap:8px;flex-wrap:wrap}.icard h2{margin:0;font-size:21px}.ic-angle{margin:-4px 0 0;font-weight:600;color:var(--forest)}.ic-desc{margin:0;color:var(--ink2);line-height:1.55}.ic-status{display:flex;flex-direction:column;margin:2px 0 0;border:1px solid var(--line);border-radius:12px;background:#fbfaf6;overflow:hidden}.ic-status div{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 12px;min-width:0}.ic-status div+div{border-top:1px solid var(--line)}.ic-status dt{font:600 10.5px/1.2 var(--sans);letter-spacing:.12em;text-transform:uppercase;color:var(--muted);flex:none}.ic-status dd{margin:0;text-align:right;min-width:0}.ic-status .tone{background:none;border:0;padding:0;font-size:13px}.ic-meta{margin:0;color:var(--muted);font-size:13px}.ic-ids summary{cursor:pointer;font-weight:600;font-size:13px;color:var(--forest)}.ic-ids dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 12px;margin:10px 0 0;font-size:12.5px}.ic-ids dt{color:var(--muted)}.ic-ids dd{margin:0;overflow-wrap:anywhere}.ic-ids dd span{display:block}.ic-go{align-self:flex-start;margin-top:auto}.kpi.warnk b{color:var(--warn)}.latest{margin-top:22px}.latest .caselist{margin-top:12px}.footer{max-width:1360px;margin:0 auto;padding:22px 32px 34px;color:var(--muted);font-size:12.5px;display:grid;gap:6px;border-top:1px solid var(--line)}.footer b{color:var(--ink2)}
/* collapsed rail (desktop) */
#rail:checked~.sidebar{width:72px}#rail:checked~.sidebar .brand{justify-content:center;padding:16px 0 14px}#rail:checked~.sidebar .brand svg{width:44px;height:44px}#rail:checked~.sidebar .brand span,#rail:checked~.sidebar .navcap,#rail:checked~.sidebar .navlink em,#rail:checked~.sidebar .navlink .count,#rail:checked~.sidebar .sidefoot{display:none}
#rail:checked~.sidebar .navlink{justify-content:center;padding:10px 0}#rail:checked~.workspace{margin-left:72px}
section.card,div.card,[id]{scroll-margin-top:78px}
.appbar>.mode{margin-left:auto}.appbar>.search~.mode{margin-left:0}
.toggle{position:absolute;top:0;left:0;width:1px;height:1px;margin:0;opacity:0;pointer-events:none}
.scrim{display:none}
@media(max-width:1180px){.split,.narrative{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(3,minmax(0,1fr))}.funnel{grid-template-columns:repeat(3,minmax(0,1fr))}.fstep:after{display:none}.answers{grid-template-columns:repeat(2,minmax(0,1fr))}.hero-o{grid-template-columns:1fr}}
@media(max-width:1023px){.sidebar{transform:translateX(-100%);width:280px;box-shadow:none}#rail:checked~.sidebar{width:280px}#rail:checked~.sidebar .brand span,#rail:checked~.sidebar .navcap,#rail:checked~.sidebar .navlink em,#rail:checked~.sidebar .sidefoot{display:revert}#rail:checked~.sidebar .navlink{justify-content:flex-start;padding:9px 10px}
#drawer:checked~.sidebar{transform:none;box-shadow:0 0 0 100vmax rgba(16,37,31,.45)}#drawer:checked~.scrim{display:block;position:fixed;inset:0;z-index:35}
.workspace,#rail:checked~.workspace{margin-left:0}.menubtn{display:inline-grid}.railbtn{display:none}.appbar{padding:0 16px;gap:10px}main{padding:24px 16px 48px}.footer{padding:20px 16px 30px}}
@media(max-width:680px){h1,.hero-o h1{font-size:29px}.hero-o{padding:24px 20px}.answers{grid-template-columns:1fr}.search{flex:1}.mode{display:none}.crumbs span{display:none}.herohead{flex-direction:column;padding:22px}.herohead h1{font-size:26px}.herobody{padding:18px 20px}.kpis,.funnel,.shield{grid-template-columns:repeat(2,minmax(0,1fr))}.card{padding:18px}.card.hero{padding:0}.caselist{grid-template-columns:1fr}.cc-head{flex-direction:column-reverse}.scorebox{width:auto;height:auto;flex-direction:row;gap:10px;padding:12px 16px}.scorebox span{margin:0}.gpanel{position:static;width:auto;margin-top:10px}.tablewrap table{min-width:560px}.researchrow{grid-template-columns:44px 1fr 1fr 60px}.steps span{display:none}}
@media(max-width:420px){.crumbs{display:none}}
</style></head><body>
<a class="skip" href="#content">Skip to content</a>
<input type="checkbox" id="rail" class="toggle" aria-hidden="true" tabindex="-1"><input type="checkbox" id="drawer" class="toggle" aria-hidden="true" tabindex="-1">
<aside class="sidebar" aria-label="Workspace navigation">
<a class="brand" href="/workspace/overview" aria-label="DOOMSDAY AI overview">""" + "{{ brand_mark|safe }}" + """<span><b>DOOMSDAY AI</b><small>Financial Crime Intelligence</small></span></a>
<nav class="navscroll" aria-label="Main navigation">{% for group, items in nav_groups %}<div class="navgroup"><span class="navcap">{{ group }}</span>
{% for key, label, href, icon in items %}<a class="navlink {{ 'active' if active==key else '' }}" href="{{ href }}" title="{{ label }}"{% if active==key %} aria-current="page"{% endif %}><svg viewBox="0 0 24 24" aria-hidden="true">{{ icons[icon]|safe }}</svg><em style="font-style:normal">{{ label }}</em></a>{% endfor %}</div>{% endfor %}</nav>
<div class="sidefoot"><b>{{ 'Read-only demo' if demo_mode else 'Analyst workspace' }}</b><br>Recorded activity from stored runs, not a live feed. Decisions are made by a named analyst.</div></aside>
<label for="drawer" class="scrim" aria-label="Close navigation"></label>
<div class="workspace">
<header class="appbar"><label for="drawer" class="iconbtn menubtn" title="Open navigation" role="button" tabindex="0" data-toggle="drawer"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg><span class="sr">Open navigation</span></label>
<label for="rail" class="iconbtn railbtn" title="Collapse or expand navigation" role="button" tabindex="0" data-toggle="rail"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/></svg><span class="sr">Collapse navigation</span></label>
<div class="crumbs"><span>{{ nav_group_of.get(active, 'Workspace') }}</span><b>{{ title or 'Workspace' }}</b></div>
<form class="search" role="search" method="get" action="/search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg><label class="sr" for="q">Search cases, blocks, transactions and addresses</label><input id="q" name="q" type="search" maxlength="120" placeholder="Search case, block, txid or address" value="{{ query or '' }}"></form>
<span class="mode {{ 'demo' if demo_mode else '' }}" title="All figures come from stored, checksummed results"><span class="dot"></span>{{ 'Local demo · read-only' if demo_mode else 'Analyst workspace' }}</span></header>
<main id="content">{% block body %}{% endblock %}</main>
<footer class="footer"><span><b>DOOMSDAY AI</b> · Detect. Investigate. Verify. Evidence-verified investigations for compliance analysts.</span>
<span>The system never accuses anyone, freezes funds, files reports or claims legal compliance. Sanctions matches require qualified interpretation and a named analyst's review.</span>
<span>Built for Future AGI Hacks · Geek Room × Future AGI</span></footer>
</div><script src="/static/shell.js" defer></script></body></html>"""

# ------------------------------------------------------------------ shell globals
# Navigation: (group, [(key, label, href, icon)]). Legacy section URLs redirect to these (dashboard.LEGACY).
NAV_GROUPS = [
    ("Operations", [("investigate", "Start investigation", "/investigate", "play"),
                    ("overview", "Overview", "/workspace/overview", "grid"),
                    ("monitoring", "Monitoring", "/workspace/monitoring", "pulse"),
                    ("investigations", "Investigations", "/", "case"),
                    ("screening", "Screening", "/workspace/screening", "shield")]),
    ("Intelligence", [("analytics", "Analytics", "/workspace/analytics", "chart"),
                      ("evaluations", "AI Evaluations", "/workspace/evaluations", "check")]),
    ("Administration", [("audit", "Audit", "/workspace/audit", "list"),
                        ("settings", "Settings", "/workspace/settings", "gear")]),
]
NAV_GROUP_OF = {key: group for group, items in NAV_GROUPS for key, *_ in items}
ICONS = {
    "play": '<circle cx="12" cy="12" r="8.5"/><path d="M10.2 8.6v6.8l5.4-3.4z"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "pulse": '<path d="M3 12h4l2.5-6 5 12 2.5-6h4"/>',
    "case": '<rect x="4" y="6" width="16" height="13" rx="2"/><path d="M9 6V4.5h6V6M4 11h16"/>',
    "shield": '<path d="M12 3.5 19 6v6c0 4.2-3 7.2-7 8.5C8 19.2 5 16.2 5 12V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
    "chart": '<path d="M4 20V4M4 20h16"/><path d="M8 16v-4M12 16V8M16 16v-6"/>',
    "check": '<circle cx="12" cy="12" r="8"/><path d="m8.5 12 2.4 2.4 4.6-4.8"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="18" r="1"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
}
STATIC_DIR = REPO_ROOT / "src" / "ui" / "static"
BRAND_MARK = (STATIC_DIR / "brand" / "mark.svg").read_text(encoding="utf-8").replace(
    'role="img" aria-label="DOOMSDAY AI"', 'aria-hidden="true"')
STATIC_FILES = {"brand/mark.svg": "image/svg+xml", "brand/favicon.svg": "image/svg+xml",
                "shell.js": "application/javascript", "replay.js": "application/javascript"}


def install_shell_globals(env) -> None:
    env.globals.update(nav_groups=NAV_GROUPS, nav_group_of=NAV_GROUP_OF, icons=ICONS, brand_mark=BRAND_MARK)


OVERVIEW = """
<section class="hero-o"><div style="position:relative;z-index:1"><span class="tag">Financial Crime Intelligence</span>
<h1 style="margin:12px 0 8px">Detect. Investigate. Verify.</h1>
<p>An AI investigation platform that monitors blockchain activity, investigates suspicious signals and verifies its findings before presenting them to compliance analysts.</p>
<div class="ctas"><a class="action cta" href="/investigate">▶ Start investigation</a><span class="modeline"><span class="dot"></span>Recorded activity from {{ overview.sources }} stored runs{% if overview.height_lo %} · blocks {{ overview.height_lo }}–{{ overview.height_hi }}{% endif %} · not a live feed</span></div></div>
<div class="steps" aria-label="Investigation pipeline">
<a href="/workspace/monitoring"><i>01</i><b>Detect</b><span>{{ overview.alert_count }} alerts from {{ overview.signal_count }} signals</span></a>
<a href="/?status=all"><i>02</i><b>Investigate</b><span>{{ overview.case_count }} cases · {{ overview.tool_calls }} evidence lookups</span></a>
<a href="/workspace/evaluations"><i>03</i><b>Verify</b><span>{{ overview.verified }}/{{ overview.claims }} claims verified</span></a>
<a href="/?status=pending"><i>04</i><b>Decide</b><span>{{ overview.pending_count }} awaiting an analyst</span></a></div></section>
<div class="answers">
<section class="answer"><span class="q">What is being monitored</span><span class="n">{{ overview.block_count }}</span><span class="d">Bitcoin blocks, each verified by hash, Merkle root and proof of work</span>
<ul>{% if overview.height_lo %}<li><span>Height range</span><b>{{ overview.height_lo }}–{{ overview.height_hi }}</b></li>{% endif %}<li><span>Signals computed</span><b>{{ overview.signal_count }}</b></li><li><span>Stored runs</span><b>{{ overview.sources }}</b></li></ul>
<a class="go" href="/workspace/monitoring">Monitoring →</a></section>
<section class="answer"><span class="q">What needs investigation</span><span class="n">{{ overview.alert_count }}</span><span class="d">statistical alerts and sanctions screening hits</span>
<ul>{% for s in overview.signals[:3] %}<li><span>{{ s.name }}</span><b>{{ s.count }}</b></li>{% else %}<li><span>No alerts recorded</span></li>{% endfor %}</ul>
<a class="go" href="/workspace/monitoring#alerts">Review alerts →</a></section>
<section class="answer verified"><span class="q">What has been verified</span><span class="n">{{ overview.verified }}<small style="font-size:20px;color:var(--muted)">/{{ overview.claims }}</small></span><span class="d">case claims re-checked against the blockchain and the OFAC list</span>
<ul><li><span>Cases passing verification</span><b>{{ overview.passed_cases }}/{{ overview.case_count }}</b></li><li><span>Model claims rejected</span><b>{{ overview.llm_blocked }}</b></li><li><span>Unverified claims in a case</span><b>{{ overview.unverified_in_notes }}</b></li></ul>
<a class="go" href="/workspace/evaluations">AI evaluations →</a></section>
<section class="answer review"><span class="q">What needs a human decision</span><span class="n">{{ overview.pending_count }}</span><span class="d">cases awaiting a named analyst · {{ overview.decided }} decided</span>
<ul>{% for c in overview.pending[:3] %}<li><a href="/cases/{{ c.id }}">{{ c.title }} · block {{ c.height }}</a><b>{{ c.verified }}/{{ c.total }}</b></li>{% else %}<li><span>Nothing awaiting review</span></li>{% endfor %}</ul>
<a class="go" href="/?status=pending">Investigation queue →</a></section></div>
{% from "casecard" import case_card %}<section class="latest"><div class="sectionhead"><h2>Latest investigations</h2><a href="/?status=all">All cases</a></div>
<div class="caselist">{% for c in overview.cases[:4] %}{{ case_card(c.card) }}{% else %}<div class="card"><p class="muted">No cases yet.</p></div>{% endfor %}</div></section>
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
