"""Pictures for the recorded pages, drawn only from the values already on those pages and in the case exports.

The original tables stay on each page inside a closed "All recorded values" section. Nothing is estimated or added.
"""
from __future__ import annotations

import html as H
import json
import re
from pathlib import Path

SIGNALS = [("sanctions_screening", "Sanctions list"), ("amount_outliers", "Unusually large payments"),
           ("repeated_amounts", "Same amount repeated"), ("empirical_digit_profile", "Unusual first digits")]
NAMES = dict(SIGNALS)
STATUS = {"ALERT": ("alert", "needs review"), "SCREENING_HIT": ("hit", "matches the sanctions list"),
          "NORMAL": ("calm", "normal"), "INSUFFICIENT_EVIDENCE": ("none", "not enough data to judge")}
ROW, CELL = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S), re.compile(r"<td[^>]*>(.*?)</td>", re.S)
MARK = "<!--visuals-->"


def _text(s: str) -> str:
    return " ".join(H.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _rows(html: str, width: int) -> list[list[str]]:
    out = [[_text(c) for c in CELL.findall(r)] for r in ROW.findall(html)]
    return [r for r in out if len(r) == width]


def collect(out: Path) -> dict:
    """Read the recorded values once, from the pages and case files."""
    page = {n: (out / f"workspace/{n}/index.html").read_text(encoding="utf-8") for n in
            ("analytics", "screening", "evaluations", "audit")}
    signals, screened, matches = {}, {}, {}
    for r in _rows(page["analytics"], 6) + _rows(page["screening"], 6):
        if r[0].isdigit() and r[1] in NAMES:
            signals[(int(r[0]), r[1])] = r[2]
            if m := re.search(r"([\d,]+) output addresses", r[5]):
                screened[int(r[0])] = int(m.group(1).replace(",", ""))
            if m := re.match(r"(\d+) screening hit", r[5]):
                matches[int(r[0])] = int(m.group(1))
    cases = []
    for f in sorted((out / "cases").glob("*/export.json")):
        c = json.loads(f.read_text(encoding="utf-8"))["case"]
        v = c.get("verification") or {}
        kind = "ok" if v.get("passed") else "removed" if v.get("claims_removed") else "flagged"
        _, height, signal, _ = c["case_id"].split("-", 3)
        cases.append({"id": c["case_id"], "height": int(height), "signal": signal, "kind": kind,
                      "verified": v.get("claims_verified") or 0, "total": v.get("claims_total") or 0,
                      "at": c["created_at"]})
    nums = [int(n) for n in re.findall(r"<b>(\d+)</b>", page["evaluations"])[:2]]
    years = [(r[0], float(r[1]), float(r[2])) for r in re.findall(
        r'<b>(20\d\d)</b><span>([\d.]+)<.*?</span></span><span>([\d.]+)<', page["analytics"], re.S)]
    audit = {}
    for r in _rows(page["audit"], 5):
        audit[(r[0], r[1])] = r
    return {"signals": signals, "screened": screened, "matches": matches, "cases": cases,
            "ai": tuple(nums) if len(nums) == 2 and nums[1] <= nums[0] else None, "years": years, "audit": list(audit.values())}


def _case_link(d: dict, height: int, signal: str) -> str | None:
    hit = [c for c in d["cases"] if c["height"] == height and c["signal"] == signal]
    return f"../../cases/{max(hit, key=lambda c: c['at'])['id']}/index.html" if hit else None


def heatmap(d: dict) -> str:
    heights = sorted({h for h, _ in d["signals"]})
    alerts = sum(s in ("ALERT", "SCREENING_HIT") for s in d["signals"].values())
    rows = []
    for key, name in SIGNALS:
        cells = []
        for h in heights:
            cls, words = STATUS.get(d["signals"].get((h, key), ""), ("none", "not checked"))
            label = f"Block {h:,}: {name.lower()}, {words}"
            link = _case_link(d, h, key) if cls in ("alert", "hit") else None
            cells.append(f'<a class="hc {cls}" href="{link}" title="{label}. Open the case" aria-label="{label}. Open the case"></a>'
                         if link else f'<span class="hc {cls}" title="{label}"></span>')
        rows.append(f'<div class="hrow"><b>{name}</b><div class="hcells">{"".join(cells)}</div></div>')
    return (f'<section class="card viz"><h2>{alerts} of {len(d["signals"])} checks need a person</h2>'
            f'<p class="lede">Each column is one Bitcoin block. Each square is one check. Click a coloured square to open its case.</p>'
            f'<div class="heat">{"".join(rows)}<div class="hrow axis"><b></b><div class="ends"><span>Block {heights[0]:,}</span>'
            f'<span>Block {heights[-1]:,}</span></div></div></div>'
            '<div class="vkey"><span class="calm">Normal</span><span class="alert">Needs review</span>'
            '<span class="hit">Sanctions match</span><span class="none">Not enough data</span></div></section>')


def outcomes(d: dict) -> str:
    order = {"ok": 0, "flagged": 1, "removed": 2}
    words = {"ok": "Everything checked out", "flagged": "Facts right, a sentence went too far", "removed": "No claim could be verified"}
    cs = sorted(d["cases"], key=lambda c: (order[c["kind"]], c["height"]))
    tiles = "".join(f'<a class="ct {c["kind"]}" href="../../cases/{c["id"]}/index.html" title="Block {c["height"]:,}: {NAMES.get(c["signal"], c["signal"]).lower()}. '
                    f'{c["verified"]} of {c["total"]} claims verified. {words[c["kind"]]}">{c["verified"]}/{c["total"]}</a>' for c in cs)
    n = {k: sum(c["kind"] == k for c in cs) for k in order}
    return (f'<section class="card viz"><h2>{n["ok"]} of {len(cs)} cases passed every check</h2>'
            '<p class="lede">Each tile is a case, showing how many of its claims matched the evidence.</p>'
            f'<div class="tiles">{tiles}</div><div class="vkey">' +
            "".join(f'<span class="{k}">{words[k]} ({n[k]})</span>' for k in order) + "</div></section>")


def ai_claims(d: dict) -> str:
    if not d["ai"]:
        return ""
    total, bad = d["ai"]
    dots = "".join(f'<i class="{"bad" if i < bad else "good"}"></i>' for i in range(total))
    return (f'<section class="card viz"><h2>The code stopped {bad} of {total} claims the AI wrote</h2>'
            '<p class="lede">Each dot is one claim written by the AI model itself. Red claims did not match the evidence, so none '
            f'reached a final case.</p><div class="dots" role="img" aria-label="{bad} of {total} claims rejected">{dots}</div>'
            '<div class="vkey"><span class="hit">Rejected</span><span class="calm">Matched the evidence</span></div></section>')


def research(d: dict) -> str:
    ys = [y for y in d["years"] if max(y[1], y[2]) > 0.001]
    if not ys:
        return ""
    top = max(max(b, a) for _, b, a in ys)
    bars = "".join(f'<div class="yr"><b>{y}</b><div class="pair"><i class="without" style="width:{b / top * 100:.1f}%"></i>'
                   f'<i class="with" style="width:{a / top * 100:.1f}%"></i></div><span>{f"{(a / b - 1) * 100:+.1f}%".replace("-0.0%", "0.0%")}</span></div>' for y, b, a in ys)
    up = sum(a > b for _, b, a in ys)
    return (f'<section class="card viz"><h2>First-digit patterns helped in only {up} of {len(ys)} years</h2>'
            '<p class="lede">We tested whether they improve the ranking of known ransomware payments. They did not do so reliably, so '
            f'we never use them alone. Years with almost no known cases are left out.</p><div class="yrs">{bars}</div>'
            '<div class="vkey"><span class="without">Without first digits</span><span class="calm">With first digits</span></div></section>')


def screening(d: dict) -> str:
    hs = sorted(set(d["screened"]) | set(d["matches"]))
    top = max(d["screened"].values(), default=1)
    bars = []
    for h in hs:
        if h in d["matches"]:
            link = _case_link(d, h, "sanctions_screening")
            bars.append(f'<a class="sb hit" href="{link or "#"}" style="height:100%" title="Block {h:,}: {d["matches"][h]} matches. Open the case">'
                        f'<b>{d["matches"][h]}</b></a>')
        else:
            bars.append(f'<span class="sb" style="height:{max(4, d["screened"][h] / top * 100):.0f}%" title="Block {h:,}: '
                        f'{d["screened"][h]:,} addresses, no match"></span>')
    return (f'<section class="card viz"><h2>{len(d["matches"])} of {len(hs)} blocks contained a sanctioned address</h2>'
            f'<p class="lede">{sum(d["screened"].values()):,} receiving addresses were compared with the US sanctions list. Bar height is the number of '
            'addresses in the block. The red bar is the block with matches, and its number is how many. Click it to see the evidence.</p>'
            f'<div class="sbars">{"".join(bars)}</div><div class="vkey"><span class="calm">No match</span><span class="hit">Match</span></div></section>')


def timeline(d: dict) -> str:
    days: dict[str, list[str]] = {}
    for at, case, actor, action, reason in sorted(d["audit"], reverse=True):
        p = case.split("-")
        name = NAMES.get(p[2], p[2]) if len(p) > 3 else case
        m = re.search(r"(\d+)/(\d+)", reason)
        cls = "" if not m else "good" if m[1] == m[2] and "passed=True" in reason else "bad" if m[1] == "0" else "warn"
        who = "The agent opened" if actor.startswith("system:") else f"{H.escape(actor)} decided"
        days.setdefault(at[:10], []).append(
            f'<li class="{cls}"><time>{at[11:16]}</time><div><b>{who} <a href="../../cases/{H.escape(case)}/index.html">{name.lower()}, '
            f'block {int(p[1]):,}</a></b><span>{f"{m[1]} of {m[2]} claims verified" if m else H.escape(reason)}</span></div></li>')
    body = "".join(f'<h3>{k}</h3><ol class="tl">{"".join(v)}</ol>' for k, v in days.items())
    return ('<section class="card viz"><h2>What happened, and when</h2><p class="lede">Times are UTC. No case has been decided by a person yet.</p>'
            f'{body}</section>')


def _fold(html: str, start: int, end: int, title: str) -> str:
    return html[:start] + f'<details class="raw"><summary>{title}</summary>{html[start:end]}</details>' + html[end:]


def apply(name: str, html: str, d: dict) -> str:
    """Put the pictures first and fold the original tables away. Safe to run twice."""
    if MARK in html:
        return html
    main, end = html.index("<main"), html.index("</main>")
    top = {"analytics": lambda: heatmap(d) + '<div class="pairv">' + outcomes(d) + ai_claims(d) + "</div>" + research(d),
           "screening": lambda: screening(d), "audit": lambda: timeline(d), "monitoring": lambda: heatmap(d),
           "evaluations": lambda: '<div class="pairv">' + ai_claims(d) + outcomes(d) + "</div>"}
    if name == "overview":
        at = html.index('<section class="latest">', main)
        return html[:at] + MARK + heatmap(d) + html[at:]
    if name not in top:
        return html
    first = html.index("<section", main)
    if name == "monitoring":  # keep its own chart and alert list; fold the block tables
        cut = html.rfind("<section", 0, html.index("Recorded blocks ·", main))
        html = _fold(html, cut, end, "All recorded blocks")
        html = re.sub(r'<br><span class="meta mono">[a-z_]+</span>', "", html)
        split = html.rfind('<div class="split', main, first)
        first = split if split > 0 else first
    else:
        html = _fold(html, first, end, "All recorded values")
    return html[:first] + MARK + top[name]() + html[first:]


# ------------------------------------------------------------------ long codes
_LONG = re.compile(r"(?P<case>CASE-(?P<h>\d+)-[a-z_]+-(?P<c>[0-9a-f]{6}))|(?P<run>\bE\d{3}-\d{8}T\d{6}Z[\w.-]*)"
                   r"|(?P<uuid>\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)|(?P<hex>\b[0-9a-f]{24,}\b)"
                   r"|(?P<addr>\bbc1[0-9a-z]{20,}\b|\b[13][1-9A-HJ-NP-Za-km-z]{25,34}\b)")


def shorten(html: str) -> str:
    """Show long codes short. The full value stays in the tooltip."""
    def one(m: re.Match) -> str:
        full = m.group(0)
        if m["case"]:
            s = f"Case {m['h']}-{m['c']}"
        elif m["run"]:
            s = full[:4]
        else:
            s = f"{full[:8]}…{full[-6:]}"
        return f'<span class="code" title="{full}">{s}</span>'
    head, body = html.split("<body", 1)
    parts = re.split(r"(<svg.*?</svg>|<script.*?</script>|<textarea.*?</textarea>|<[^>]+>)", body, flags=re.S)
    return head + "<body" + "".join(p if p.startswith("<") else _LONG.sub(one, p) for p in parts)
