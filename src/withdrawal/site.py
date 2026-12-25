"""Join the front page and the recorded-case pages into one site (``demo-site/``).

  python -m src.withdrawal.site                       front page with the three sample checks
  python -m src.withdrawal.site --db data/state/withdrawal.sqlite     also adds your real checks (latest per address)

The result works in the app and on GitHub Pages. It changes files only; it publishes nothing. Officer names, reasons and
decisions are never copied. Safe to run again, and after ``src.ui.export_static``.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from src.provenance import REPO_ROOT, sha256_file, utc_now_iso
from src.ui.export_static import META_CSP, check_site
from src.withdrawal import visuals
from src.withdrawal.agent import Investigation
from src.withdrawal.sources import SAMPLES, SampleSource, sample_sanctions
from src.withdrawal.store import CheckStore

STATIC = Path(__file__).parent / "static"
ASSETS = ("app.js", "app.css", "scene.js", "theme.css", "geist.woff2", "geist-mono.woff2", "GEIST-LICENSE.txt", "logo.svg",
          "robot-agent.webp", "robot-gate.webp", "robot-futureagi.webp")
OLD_BANNER = re.compile(r'(<p class="banner" role="note" data-static-export>).*?(generated|exported) ([^.<]+ UTC)\..*?</p>', re.S)
BANNER = r"\g<1>Recorded investigations, exported \g<3>. Nothing on this page runs live. Each figure comes from a stored, checksummed run.</p>"
RECORDED_JS = """"use strict";
/* Recorded checks for the public site. This file makes no requests. */
const DATA = %s;
window.DOOMSDAY = async (path, body) => {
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
    return OLD_BANNER.sub(BANNER, html)


def build(out: Path, db: Path | None = None) -> list[str]:
    data = visuals.collect(out)
    for page in out.rglob("*.html"):
        if page != out / "index.html":
            t = page.read_text(encoding="utf-8")
            t = inner(t, len(page.relative_to(out).parts) - 1)
            if page.parent.parent == out / "workspace":
                t = visuals.apply(page.parent.name, t, data)
            page.write_text(visuals.shorten(t), encoding="utf-8", newline="\n")
    (out / "static").mkdir(exist_ok=True)
    for name in ASSETS:
        (out / "static" / name).write_bytes((STATIC / name).read_bytes())
    checks = (real_checks(db) if db else []) + sample_checks()
    (out / "static/recorded.js").write_text(RECORDED_JS % json.dumps(checks, ensure_ascii=False, separators=(",", ":"))
                                            .replace("</", "<\\/"), encoding="utf-8", newline="\n")
    (out / "index.html").write_text(landing((STATIC / "index.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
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
