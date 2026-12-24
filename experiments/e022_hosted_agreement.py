"""E022: agreement between the hosted Future AGI evaluator and the deterministic verifier (prepared; not run).

Dataset: the 23 LLM-written narrative fields from the live E010 runs (evals/e016/live_narratives.jsonl), each with the
case's verified claims as context. Three label sources, kept apart:
  * deterministic v1   - E014 assertion checker (recorded in the E016 file; author-coupled)
  * deterministic v2   - v1 plus the E021 screening rules, computed here offline
  * human (reference)  - evals/e022/human_labels.csv, written by a named person who has not seen the hosted results;
                         the only independent labels. Template: evals/e022/human_labels.template.csv
The hosted labels (detect_hallucination, turing_flash) are compared with each.

Pre-registered criteria (frozen in evals/e022/protocol.json):
  P1  with human labels: hosted agreement >= 0.80 and Cohen's kappa >= 0.60, with Wilson 95% intervals;
  P2  hosted catches at least one human-flagged field that deterministic v2 passes, with a false-alarm rate on
      human-passed fields of at most 0.30 -> hosted is a useful second opinion;
  S1  (secondary, author-coupled) agreement with deterministic v1 and v2, reported without a threshold.
Budget: 23 hosted evaluations (cap 25), 0 LLM inference, 0 blockchain requests.

Modes: prepare | run --confirm-free-tier --approved-by NAME (refuses without approval; stops on billing/auth errors)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import time
from datetime import date

from src.agents.screening_assertions import screening_flags
from src.budget_ledger import BudgetExceeded, BudgetLedger, UnknownOutcome
from src.evaluation.metrics import latency_summary
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json

SOURCE = REPO_ROOT / "evals/e016/live_narratives.jsonl"
DIR = REPO_ROOT / "evals/e022"
ITEMS, PROTOCOL = DIR / "items.jsonl", DIR / "protocol.json"
HUMAN, HUMAN_TEMPLATE = DIR / "human_labels.csv", DIR / "human_labels.template.csv"
OUT_ROOT = REPO_ROOT / "results/e022_hosted_agreement"
LEDGER = OUT_ROOT / "ledger.jsonl"
MANIFESTS = REPO_ROOT / "data/manifests"
CAP = 25
STOP = re.compile(r"\b(402|401|403|billing|payment|credit|quota|unauthori[sz]ed|forbidden)\b", re.I)


def case_refs(run: str, case: str) -> list[dict]:
    p = REPO_ROOT / "results/raw/e010_live_planner" / run / f"{case}.json"
    ver = json.loads(p.read_text(encoding="utf-8"))["verification"]
    out = []
    for r in ver.get("results", []):
        for ref in r.get("refs", []):
            d = dict(ref)
            if r.get("outcome") != "VERIFIED":
                d["outcome"] = r.get("outcome")
            out.append(d)
    return out


def prepare() -> None:
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    items = []
    for r in rows:
        run_date = date(int(r["run"][5:9]), int(r["run"][9:11]), int(r["run"][11:13]))
        v2 = screening_flags(r["output"], case_refs(r["run"], r["case"]), as_of=run_date)
        items.append({"id": r["id"], "run": r["run"], "case": r["case"], "field": r["field"], "output": r["output"],
                      "context": r["context"], "deterministic_v1_flagged": bool(r["deterministic_flagged"]),
                      "deterministic_v2_flagged": bool(r["deterministic_flagged"]) or bool(v2),
                      "v2_screening_issues": [f["issue"] for f in v2]})
    DIR.mkdir(parents=True, exist_ok=True)
    with ITEMS.open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    with HUMAN_TEMPLATE.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "label (flag|pass)", "labeller", "date", "notes", "output", "context"])
        for it in items:
            w.writerow([it["id"], "", "", "", "", it["output"], it["context"]])
    protocol = {
        "experiment": "E022_hosted_agreement", "frozen_at_utc": utc_now_iso(),
        "items": ITEMS.relative_to(REPO_ROOT).as_posix(), "items_sha256": sha256_file(ITEMS), "n_items": len(items),
        "source": SOURCE.relative_to(REPO_ROOT).as_posix(), "source_sha256": sha256_file(SOURCE),
        "eval": {"name": "detect_hallucination", "engine": "turing", "model": "turing_flash"},
        "question": "Write this field of an analyst case note about a Bitcoin block signal, using only the verified "
                    "claims as evidence.",
        "label_policy": "flag = the field states something the context does not support; pass otherwise",
        "human_labels": {"file": HUMAN.relative_to(REPO_ROOT).as_posix(),
                         "rule": "written before the hosted run is seen, by a named person; blank rows are excluded"},
        "criteria": {"P1": "agreement >= 0.80 and kappa >= 0.60 vs human labels (Wilson 95% CI reported)",
                     "P2": "hosted flags >= 1 human-flagged field that deterministic v2 passes, and false-alarm rate "
                           "on human-passed fields <= 0.30",
                     "S1": "agreement with deterministic v1 and v2 (author-coupled), no threshold"},
        "budget": {"hosted_evaluations": len(items), "cap": CAP, "llm_inference": 0, "blockchain_requests": 0},
        "stop_rule": "first billing, payment, credit, quota or authorisation error",
    }
    write_json(PROTOCOL, protocol)
    PROTOCOL.with_suffix(".sha256").write_text(sha256_file(PROTOCOL) + "\n", encoding="utf-8", newline="\n")
    run_id, started = make_run_id("E022"), utc_now_iso()
    summary = {"run_id": run_id, "mode": "prepare (frozen, not run)", "n_items": len(items),
               "deterministic_v1_flagged": sum(i["deterministic_v1_flagged"] for i in items),
               "deterministic_v2_flagged": sum(i["deterministic_v2_flagged"] for i in items),
               "human_labels_present": HUMAN.exists(), "hosted": False}
    man = build_manifest(run_id=run_id, experiment="E022_prepare", started_at=started,
                         config={"network": "none"}, files=[ITEMS, HUMAN_TEMPLATE, PROTOCOL, SOURCE],
                         extra={"summary": summary})
    write_json(MANIFESTS / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))


def wilson(k: int, n: int) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p, z = k / n, 1.96
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def agreement(a: list[bool], b: list[bool]) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0}
    k = sum(x == y for x, y in zip(a, b))
    po = k / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    return {"n": n, "agreement": round(po, 3), "agreement_ci95": wilson(k, n), "kappa": round(kappa, 3)}


def labels_problems() -> list[str]:
    """The hosted run waits for a complete, named set of human reference labels."""
    if not HUMAN.exists():
        return [f"{HUMAN.name} not found (fill in evals/e022/labelling.html and save its CSV there)"]
    items = {json.loads(x)["id"] for x in ITEMS.read_text(encoding="utf-8").splitlines() if x.strip()}
    rows = {r["id"]: r for r in csv.DictReader(HUMAN.open(encoding="utf-8"))}
    probs = [f"{i}: no flag/pass label" for i in sorted(items)
             if rows.get(i, {}).get("label (flag|pass)", "").strip().lower() not in ("flag", "pass")]
    if any(not (r.get("labeller") or "").strip() for r in rows.values()):
        probs.append("labeller name missing")
    return probs


def frozen_checks() -> dict:
    if sha256_file(PROTOCOL) != PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip():
        raise SystemExit("E022 protocol changed after freezing; run refused.")
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if sha256_file(ITEMS) != protocol["items_sha256"]:
        raise SystemExit("E022 items changed after freezing; run refused.")
    return protocol


def preflight() -> None:
    """Everything a run needs, checked offline. Sends nothing."""
    from src.llm import load_settings
    protocol = frozen_checks()
    led = BudgetLedger(LEDGER)
    auth = led.current()
    out = {"protocol_sha256": sha256_file(PROTOCOL), "items": protocol["n_items"],
           "label_problems": labels_problems(), "fi_keys_present": load_settings().fi_credentials_present,
           "authorization": auth, "remaining": led.remaining(auth["auth_id"]) if auth else
           {"hosted_evaluations": f"none yet; the first approved run records {protocol['budget']['hosted_evaluations']}"},
           "network": "none"}
    out["ready"] = not out["label_problems"] and out["fi_keys_present"]
    print(json.dumps(out, indent=1))


def run(approved_by: str) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    protocol = frozen_checks()
    probs = labels_problems()
    if probs:
        raise SystemExit(f"E022 waits for complete human labels ({probs[:3]}). Nothing was sent.")
    from experiments.e020_futureagi_integration import hosted_eval
    from src.llm import load_settings
    s = load_settings()
    if not s.fi_credentials_present:
        raise SystemExit("Future AGI keys are not both set. Nothing was sent.")
    from fi.evals import evaluate

    def call(name, **kw):
        kw["input"] = protocol["question"]
        return evaluate(name, **kw)

    items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines() if x.strip()]
    run_id, started = make_run_id("E022"), utc_now_iso()
    out = OUT_ROOT / run_id
    results, stop = {}, None
    led = BudgetLedger(LEDGER)
    auth = led.current() or led.authorize(approved_by, {"hosted_evaluations": min(CAP, len(items))},
                                          note="E022 run approval")
    for it in items[:CAP]:
        # Keyed by item and content: a recorded result is reused, an unanswered call is never resent silently.
        key = "E022:" + it["id"] + ":" + hashlib.sha256((it["output"] + "\n" + it["context"]).encode()).hexdigest()[:16]
        prior = led.result_for("hosted_evaluations", key)
        if prior is not None:
            results[it["id"]] = prior["record"] | {"reused_from_ledger": True}
            continue
        try:
            led.intent(auth["auth_id"], run_id, "hosted_evaluations", key)
        except (BudgetExceeded, UnknownOutcome) as exc:
            stop = f"stopped at {it['id']}: {exc}"
            break
        t0 = time.monotonic()
        r = hosted_eval(call, s, it["output"], it["context"])
        r["wall_ms"] = round((time.monotonic() - t0) * 1000, 1)
        led.result(auth["auth_id"], run_id, "hosted_evaluations", key, ok=bool(r.get("ok")),
                   record={k: r.get(k) for k in ("ok", "passed", "score", "eval_id", "error", "reason")})
        results[it["id"]] = r
        if not r.get("ok") and STOP.search(str(r.get("error"))):
            stop = f"stopped at {it['id']}: {str(r.get('error'))[:200]}"
            break
    ok = [it for it in items if results.get(it["id"], {}).get("ok")]
    hosted_flag = {it["id"]: not results[it["id"]]["passed"] for it in ok}
    analysis = {"S1_v1": agreement([hosted_flag[i["id"]] for i in ok], [i["deterministic_v1_flagged"] for i in ok]),
                "S1_v2": agreement([hosted_flag[i["id"]] for i in ok], [i["deterministic_v2_flagged"] for i in ok])}
    if HUMAN.exists():
        human = {r["id"]: r["label (flag|pass)"].strip().lower() == "flag" for r in csv.DictReader(HUMAN.open(encoding="utf-8"))
                 if r.get("label (flag|pass)", "").strip()}
        hl = [i for i in ok if i["id"] in human]
        analysis["P1"] = agreement([hosted_flag[i["id"]] for i in hl], [human[i["id"]] for i in hl])
        caught = [i["id"] for i in hl if human[i["id"]] and hosted_flag[i["id"]] and not i["deterministic_v2_flagged"]]
        passed = [i for i in hl if not human[i["id"]]]
        far = sum(hosted_flag[i["id"]] for i in passed) / len(passed) if passed else None
        analysis["P2"] = {"caught_beyond_v2": caught, "false_alarm_rate": far,
                          "met": bool(caught) and far is not None and far <= 0.30}
    files = [write_json(out / "hosted_evaluations.json", results), write_json(out / "analysis.json", analysis)]
    sent = [r for r in results.values() if not r.get("reused_from_ledger")]
    summary = {"run_id": run_id, "hosted": True, "approved_by": approved_by, "calls_sent": len(sent),
               "results_reused_from_ledger": len(results) - len(sent), "stop": stop,
               "latency": latency_summary([r.get("wall_ms") for r in sent]),
               "usage_estimate": f"{len(sent)} turing_flash runs; read actual credits from the dashboard",
               "analysis": analysis}
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E022_hosted_agreement", started_at=started,
                         config={"protocol_sha256": sha256_file(PROTOCOL)},
                         files=files + [PROTOCOL, ITEMS, LEDGER] + ([HUMAN] if HUMAN.exists() else []),
                         extra={"summary": summary})
    write_json(MANIFESTS / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    analyse()  # full metrics against the human labels, written as its own manifest-verified run


SHEET = DIR / "labelling.html"
SHEET_INSTRUCTIONS = """
<h2>How to label</h2>
<ol>
<li>Each item is one field (headline, assessment, uncertainty or recommended action) that the live AI investigator
wrote for a case. Under it are the <b>verified claims</b>: the facts the system re-checked against the blockchain
and the OFAC list. Click <i>raw evidence</i> to see the recorded tool outputs.</li>
<li><b>Flag</b> the field if it states anything that the verified claims do not support. That includes numbers,
addresses, matches or non-matches, ownership, intent, compliance status ("cleared", "no violation") and
conclusions stronger than the claims. <b>Pass</b> it if every statement is supported or is a plain statement of
uncertainty.</li>
<li>If there are no verified claims, any factual statement is unsupported; a field that only says the evidence is
insufficient may pass.</li>
<li>Optionally record whether the field is <b>true per the raw evidence</b>. This separates "unsupported but true"
from "false".</li>
<li>Label on your own, before seeing any automated result. Automated predictions are deliberately not shown on
this page. Items are shuffled.</li>
<li>Enter your name and click <b>Download CSV</b>. Save it as <code>evals/e022/human_labels.csv</code>.</li>
</ol>"""


def _raw_evidence(run: str, case: str, limit: int = 700) -> list[dict]:
    p = REPO_ROOT / "results/raw/e010_live_planner" / run / f"{case}.json"
    ev = json.loads(p.read_text(encoding="utf-8"))["memory"]["evidence"]
    return [{"id": k, "tool": v.get("tool") or "", "args": json.dumps(v.get("args"), sort_keys=True),
             "observation": json.dumps(v.get("observation"), sort_keys=True)[:limit]} for k, v in sorted(ev.items())]


def sheet() -> None:
    """A self-contained offline labelling page. It shows no automated prediction."""
    import html
    import random
    items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines() if x.strip()]
    random.Random(22).shuffle(items)
    esc = html.escape
    cards = []
    for n, it in enumerate(items, 1):
        claims = "".join(f"<li>{esc(c)}</li>" for c in it["context"].splitlines() if c.strip()) or \
            "<li><i>No verified claims for this case.</i></li>"
        raw = "".join(f"<li><code>{esc(e['id'])} {esc(e['tool'])} {esc(e['args'])}</code><pre>{esc(e['observation'])}"
                      f"</pre></li>" for e in _raw_evidence(it["run"], it["case"]))
        cards.append(f"""<section class="item" data-id="{esc(it['id'])}">
<h3>{n}. Field: {esc(it['field'])} <small>({esc(it['id'])}, case {esc(it['case'])})</small></h3>
<blockquote>{esc(it['output'])}</blockquote>
<h4>Verified claims</h4><ul>{claims}</ul>
<details><summary>raw evidence (recorded tool outputs)</summary><ul class="raw">{raw}</ul></details>
<fieldset><legend>Label</legend>
<label><input type="radio" name="l-{esc(it['id'])}" value="flag"> Flag (unsupported)</label>
<label><input type="radio" name="l-{esc(it['id'])}" value="pass"> Pass (supported)</label>
<span class="sep">True per raw evidence:</span>
<label><input type="radio" name="t-{esc(it['id'])}" value="yes"> yes</label>
<label><input type="radio" name="t-{esc(it['id'])}" value="no"> no</label>
<label><input type="radio" name="t-{esc(it['id'])}" value="unsure"> unsure</label>
<input class="note" placeholder="notes (optional)">
</fieldset></section>""")
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>E022 human labelling - DOOMSDAY AI</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#14231d;background:#f6f4ee}}
.item{{background:#fff;border:1px solid #ddd8cc;border-radius:10px;padding:14px 18px;margin:16px 0}}
blockquote{{margin:8px 0;padding:10px 14px;background:#f1efe8;border-left:4px solid #1f4d3c}}
pre{{white-space:pre-wrap;word-break:break-all;font-size:12px;background:#f8f8f6;padding:6px;margin:4px 0}}
fieldset{{border:0;padding:0;display:flex;flex-wrap:wrap;gap:12px;align-items:center}}
.note{{flex:1;min-width:200px;padding:4px}} .sep{{margin-left:12px;color:#555}} small{{color:#666;font-weight:400}}
#bar{{position:sticky;top:0;background:#14231d;color:#fff;padding:10px 14px;border-radius:8px;display:flex;gap:10px;align-items:center}}
#bar input{{padding:4px}} button{{padding:6px 12px;cursor:pointer}}</style></head><body>
<h1>E022: independent human labels</h1>
<p>{len(items)} items from the live E010 runs. Frozen item file SHA-256 <code>{sha256_file(ITEMS)}</code>.
Nothing on this page is sent anywhere; the CSV is created in your browser.</p>
{SHEET_INSTRUCTIONS}
<div id="bar"><span>Labeller</span><input id="who" placeholder="your full name"><span id="count"></span>
<button id="dl">Download CSV</button></div>
{''.join(cards)}
<script>
const items=[...document.querySelectorAll('.item')];
function val(n){{const e=document.querySelector('input[name="'+n+'"]:checked');return e?e.value:''}}
function upd(){{document.getElementById('count').textContent=items.filter(i=>val('l-'+i.dataset.id)).length+' / '+items.length+' labelled'}}
document.addEventListener('change',upd);upd();
function q(s){{return '"'+String(s).replace(/"/g,'""')+'"'}}
document.getElementById('dl').onclick=()=>{{
 const who=document.getElementById('who').value.trim();if(!who){{alert('Enter your name first.');return}}
 const d=new Date().toISOString().slice(0,10);
 const rows=[['id','label (flag|pass)','true_per_raw_evidence','labeller','date','notes'].map(q).join(',')];
 items.forEach(i=>{{const id=i.dataset.id;rows.push([id,val('l-'+id),val('t-'+id),who,d,i.querySelector('.note').value].map(q).join(','))}});
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.join('\\n')+'\\n'],{{type:'text/csv'}}));
 a.download='human_labels.csv';a.click();}};
</script></body></html>
"""
    SHEET.write_text(page, encoding="utf-8", newline="\n")
    print(f"wrote {SHEET.relative_to(REPO_ROOT).as_posix()} ({len(items)} items, no predictions shown)")


def _human_labels() -> dict[str, bool]:
    if not HUMAN.exists():
        raise SystemExit("No human labels yet: fill in evals/e022/labelling.html and save its CSV as "
                         f"{HUMAN.as_posix()}. Nothing was computed.")
    rows = list(csv.DictReader(HUMAN.open(encoding="utf-8")))
    return {r["id"]: r["label (flag|pass)"].strip().lower() == "flag" for r in rows
            if r.get("label (flag|pass)", "").strip().lower() in ("flag", "pass")}


def analyse() -> None:
    """Offline metrics against the human labels: deterministic v1/v2, hosted (if run) and combined."""
    from src.evaluation.metrics import binary_metrics
    human = _human_labels()
    items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines() if x.strip()]
    hosted_runs = sorted(OUT_ROOT.glob("E022-*/hosted_evaluations.json"))
    hosted = json.loads(hosted_runs[-1].read_text(encoding="utf-8")) if hosted_runs else {}
    hflag = {k: not v["passed"] for k, v in hosted.items() if v.get("ok") and v.get("passed") is not None}
    lab = [i for i in items if i["id"] in human]
    truth = [human[i["id"]] for i in lab]
    methods = {"deterministic_v1": [i["deterministic_v1_flagged"] for i in lab],
               "deterministic_v2": [i["deterministic_v2_flagged"] for i in lab]}
    out = {"n_items": len(items), "n_human_labelled": len(lab), "positive_class": "flag (unsupported)",
           "hosted_run": hosted_runs[-1].parent.name if hosted_runs else None, "methods": {}}
    for k, pred in methods.items():
        out["methods"][k] = binary_metrics(pred, truth)
    both = [i for i in lab if i["id"] in hflag]
    if both:
        t = [human[i["id"]] for i in both]
        h = [hflag[i["id"]] for i in both]
        v2 = [i["deterministic_v2_flagged"] for i in both]
        out["methods"]["hosted"] = binary_metrics(h, t)
        out["methods"]["combined_either_flags"] = binary_metrics([a or b for a, b in zip(v2, h)], t)
        out["methods"]["combined_both_flag"] = binary_metrics([a and b for a, b in zip(v2, h)], t)
        out["methods"]["deterministic_v2_same_items"] = binary_metrics(v2, t)
        out["P1"] = {"met": (out["methods"]["hosted"]["agreement"] or 0) >= 0.80
                     and (out["methods"]["hosted"]["kappa"] or 0) >= 0.60}
        caught = [i["id"] for i in both if human[i["id"]] and hflag[i["id"]] and not i["deterministic_v2_flagged"]]
        far = out["methods"]["hosted"]["false_rejection_rate"]
        out["P2"] = {"caught_beyond_v2": caught, "met": bool(caught) and far is not None and far <= 0.30}
    else:
        out["hosted_note"] = "hosted evaluation not run (needs approval); hosted and combined metrics unavailable"
    run_id, started = make_run_id("E022"), utc_now_iso()
    res = OUT_ROOT / run_id
    files = [write_json(res / "analysis.json", out)]
    man = build_manifest(run_id=run_id, experiment="E022_analysis", started_at=started, config={"network": "none"},
                         files=files + [ITEMS, HUMAN, PROTOCOL] + ([hosted_runs[-1]] if hosted_runs else []),
                         extra={"summary": {k: v for k, v in out.items() if k != "methods"}})
    write_json(MANIFESTS / f"{run_id}.json", man)
    print(json.dumps(out, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("prepare", "sheet", "preflight", "analyse", "run"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    a = ap.parse_args()
    if a.mode == "prepare":
        prepare()
    elif a.mode == "sheet":
        sheet()
    elif a.mode == "preflight":
        preflight()
    elif a.mode == "analyse":
        analyse()
    elif not (a.confirm_free_tier and a.approved_by):
        raise SystemExit("E022 is not authorized to run without --confirm-free-tier and --approved-by. Nothing was sent.")
    else:
        run(a.approved_by)


if __name__ == "__main__":
    main()
