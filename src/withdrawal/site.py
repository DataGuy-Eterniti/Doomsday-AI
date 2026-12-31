"""Join the front page and the recorded-case pages into one site (``demo-site/``).

  python -m src.withdrawal.site                       front page (stolen payment) and the Bitcoin check with its samples
  python -m src.withdrawal.site --db data/state/withdrawal.sqlite     also adds your real checks (latest per address)

The result works in the app and on GitHub Pages. It changes files only; it publishes nothing. Officer names, reasons and
decisions are never copied. Safe to run again, and after ``src.ui.export_static``.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from src.provenance import REPO_ROOT, sha256_bytes, sha256_file, utc_now_iso
from src.ui.export_static import META_CSP, check_site
from src.payments.agents import Case
from src.payments.ledger import read_csv
from src.payments.messages import drafts
from src.payments.samples import samples
from src.withdrawal import futureagi, visuals
from src.withdrawal.agent import Investigation
from src.withdrawal.sources import SAMPLES, SampleSource, sample_sanctions
from src.withdrawal.store import CheckStore

STATIC = Path(__file__).parent / "static"
RUNS = REPO_ROOT / "results/payment_recorded.json"  # written by python -m src.withdrawal --record
ASSETS = ("app.js", "app.css", "scene.js", "theme.css", "geist.woff2", "geist-mono.woff2", "GEIST-LICENSE.txt", "logo.svg", "wordmark.svg", "wordmark-title.svg", "payment.js", "payment.css",
          "robot-agent.webp", "robot-gate.webp", "robot-futureagi.webp")
OLD_BANNER = re.compile(r'(<p class="banner" role="note" data-static-export>).*?(generated|exported) ([^.<]+ UTC)\..*?</p>', re.S)
BANNER = r"\g<1>Recorded investigations, exported \g<3>. Nothing on this page runs live. Each figure comes from a stored, checksummed run.</p>"
MOVED = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta http-equiv="refresh" content="0; url=index.html">
<title>DOOMSDAY AI</title>
</head>
<body><p data-static-export>The stolen-payment page is now the <a href="index.html">front page</a>.</p></body>
</html>
"""
RECORDED_JS = """"use strict";
/* Recorded checks for the public site. This file makes no requests. */
const DATA = %s;
const PAY = %s;
window.DOOMSDAY = async (path, body) => {
  if (path === "/api/payments/samples") return PAY.map(p => ({ key: p.id, title: p.title, account: "", message: "" }));
  if (path === "/api/payments/recent") return [];
  if (path === "/api/payments") return { id: body.sample };
  if (path.startsWith("/api/payments/")) {
    const [, id, rest] = path.match(/payments\\/(\\w+)(.*)/), p = PAY.find(x => x.id === id);
    if (rest === "/drafts") return p.drafts;
    return { id, state: "done", error: null, choose: null, events: p.result.events.slice(+(rest.match(/after=(\\d+)/) || [0, 0])[1]), saved: { id, at: p.at, result: p.result, decision: null } };
  }
  if (path === "/api/status") return { recorded: true, library: true, samples: DATA.map(d => ({ title: d.title, address: d.result.address, source: d.result.source })), recent: [], hosted_eval: true };
  if (path === "/api/checks") return { id: DATA.find(d => d.result.address === body.address).id };
  const [, id, after] = path.match(/checks\\/(\\w+)(?:\\?after=(\\d+))?/), d = DATA.find(x => x.id === id);
  return { id, state: "done", error: null, events: d.result.events.slice(+after || 0), saved: { ...d, decision: null } };
};
"""


def sample_checks() -> list[dict]:
    out = []
    for s in SAMPLES:
        ev: list[dict] = []
        inv = Investigation(s["address"], SampleSource(), sample_sanctions(), emit=lambda kind, ev=ev, **d: ev.append(
            {"n": len(ev), "kind": kind, **d}))
        r = inv.run()
        r["events"] = ev
        out.append({"id": f"sample{s['key']}", "title": s["title"], "at": utc_now_iso(), "result": r})
    return out


def case_sha(s: dict) -> str:
    return sha256_bytes("\n".join((s["csv"], s["account"], s["message"])).encode())


def record(make, path: Path = RUNS) -> int:
    """Run each made-up case once with the live agents and keep the result, whatever it says. Incomplete runs are not kept."""
    kept, missed = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}, 0
    for s in samples():
        ev: list[dict] = []
        parts = make()
        r = Case(read_csv(s["csv"]), s["account"], s["message"], emit=lambda who, text, ev=ev, **d: ev.append({"n": len(ev), "who": who, "text": text, **d}), **parts).run()
        if r["status"] != "done" or not r["model"] or r["ai_off"] or r["summary"].get("check") not in ("passed", "failed"):
            missed += 1
            why = r.get("question") or r.get("ai_off") or r.get("summary", {}).get("reason")
            print(f"  not kept  {s['title']}: {why}")
            continue
        if r["trace_id"]:
            r["trace_sent"] = futureagi.reachable()
            if r["trace_sent"]:
                parts["tracer"].flush()
        bad = sum(not c["ok"] for c in r["claims"])
        kept[s["key"]] = {"case_sha256": case_sha(s), "at": utc_now_iso(), "result": r | {"made_up": True, "events": ev}}
        print(f"  recorded  {s['title']}: {len(r['claims']) - bad} claims proved, {bad} blocked, summary {r['summary']['check']}, {r['seconds']} s")
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return missed


def payment_checks() -> list[dict]:
    """The made-up stolen-payment cases. Their account numbers belong to nobody.

    A live run saved by ``python -m src.withdrawal --record`` is replayed if its case has not changed. If not, code works the case."""
    out, live = [], json.loads(RUNS.read_text(encoding="utf-8")) if RUNS.is_file() else {}
    for s in samples():
        ev: list[dict] = []
        case = Case(read_csv(s["csv"]), s["account"], s["message"], emit=lambda who, text, ev=ev, **d: ev.append({"n": len(ev), "who": who, "text": text, **d}))
        r, at = case.run() | {"made_up": True, "events": ev}, utc_now_iso()
        saved = live.get(s["key"])
        if saved and saved["case_sha256"] == case_sha(s) and saved["result"]["stolen"] == r["stolen"]:
            r, at = saved["result"], saved["at"]
        said = {"who": "customer", "text": f"“{s['message']}”"}
        r["events"] = [{**e, "n": n} for n, e in enumerate([said, *r["events"]])]
        out.append({"id": s["key"], "title": s["title"], "at": at, "result": r, "drafts": drafts(case.trail, r["actions"])})
    return out


def real_checks(db: Path, limit: int = 4) -> list[dict]:
    store, seen, out = CheckStore(db), set(), []
    for row in store.recent(200):
        c = store.get(row["id"])
        r = c["result"]
        if r["source"] != "live" or r["address"] in seen or not r.get("events"):
            continue
        seen.add(r["address"])
        out.append({"id": c["id"], "title": f"{r['address'][:8]}…{r['address'][-6:]}", "at": c["at"], "result": r})
    return out[:limit]


def landing(html: str) -> str:
    html = html.replace("<head>", f"<head>{META_CSP}").replace('<meta name="token" content="__TOKEN__">\n', "")
    html = re.sub(r'(href|src)="/(static/[^"]+|investigate/[^"]+|workspace/[^"]+)"', r'\1="\2"', html)
    html = html.replace('href="/payment"', 'href="index.html"').replace('href="/address"', 'href="address.html"')
    html = html.replace('href="/"', 'href="index.html"').replace("static/favicon.svg", "static/brand/favicon.svg")
    html = html.replace("static/live.js", "static/recorded.js").replace('id="recorded" class="recorded"',
                                                                        'id="recorded" class="recorded" data-static-export')
    return html


def inner(html: str, depth: int) -> str:
    up = "../" * depth
    if "static/theme.css" not in html:
        html = html.replace("</head>", f'<link rel="stylesheet" href="{up}static/theme.css"></head>', 1)
        html = html.replace(f'href="{up}index.html"', f'href="{up}q-status-all/index.html"')  # the case queue moved
        html = re.sub(r'(<a class="brand" href=")[^"]*(" aria-label=")[^"]*', rf"\g<1>{up}index.html\g<2>DOOMSDAY AI front page",
                      html, count=1)
        html = re.sub(r'(<nav class="navscroll"[^>]*>)', rf'\1<a class="navlink new" href="{up}index.html" title="New check">'
                      r'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>'
                      r'<em style="font-style:normal">New check</em></a>', html, count=1)
        html = html.replace("Public demo · read-only", "Recorded, not live").replace("Start investigation", "Recorded cases")
    html = html.replace(f'href="{up}index.html" title="New check"', f'href="{up}address.html" title="New check"')  # the Bitcoin check moved
    if "wordmark.svg" not in html:  # the same wordmark as on the front page
        html = re.sub(r'(<a class="brand"[^>]*>.*?</svg>)\s*<span>.*?</span>(?=\s*</a>)', rf'\1<img class="wordmark" src="{up}static/wordmark.svg" alt="DOOMSDAY AI">', html, count=1, flags=re.S)
    return OLD_BANNER.sub(BANNER, html)


def build(out: Path, db: Path | None = None) -> list[str]:
    data = visuals.collect(out)
    for page in out.rglob("*.html"):
        if page not in (out / "index.html", out / "address.html", out / "payment.html"):
            t = page.read_text(encoding="utf-8")
            t = inner(t, len(page.relative_to(out).parts) - 1)
            if page.parent.parent == out / "workspace":
                t = visuals.apply(page.parent.name, t, data)
            page.write_text(visuals.shorten(t), encoding="utf-8", newline="\n")
    (out / "static").mkdir(exist_ok=True)
    for name in ASSETS:
        (out / "static" / name).write_bytes((STATIC / name).read_bytes())
    checks = (real_checks(db) if db else []) + sample_checks()
    recorded = RECORDED_JS % tuple(json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
                                   for x in (checks, payment_checks()))
    (out / "static/recorded.js").write_text(recorded, encoding="utf-8", newline="\n")
    (out / "index.html").write_text(landing((STATIC / "payment.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "address.html").write_text(landing((STATIC / "address.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "payment.html").write_text(landing(MOVED), encoding="utf-8", newline="\n")  # old links still arrive
    demo = out / "DEMO.json"
    info = json.loads(demo.read_text(encoding="utf-8"))
    files = sorted(f for f in out.rglob("*") if f.is_file() and f != demo)
    info.update(joined_at_utc=utc_now_iso(), recorded_checks=[{"id": c["id"], "source": c["result"]["source"]} for c in checks],
                files=[f.relative_to(out).as_posix() for f in files if f.name not in ("_headers", ".nojekyll")],
                sha256={f.relative_to(out).as_posix(): sha256_file(f) for f in files})
    demo.write_text(json.dumps(info, indent=1), encoding="utf-8", newline="\n")
    return check_site(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "demo-site")
    a = ap.parse_args()
    if a.db and not a.db.is_file():
        ap.error(f"{a.db} does not exist")
    problems = build(a.out, a.db)
    for p in problems:
        print("PROBLEM:", p)
    print(f"{a.out}: {'ready to publish (nothing was published)' if not problems else 'do not publish'}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
