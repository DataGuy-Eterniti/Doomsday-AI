"""Export the read-only demo workspace as static files (for a public demo; publishing needs the owner's approval).

The app runs in-process in ``--demo`` mode through Starlette's TestClient: no server, no network, no credentials.
Every same-origin GET link is crawled, saved as ``<path>/index.html`` (JSON and static assets keep their names), and
rewritten as a relative link so the folder works from any static host or straight from disk.

What the export removes or refuses:
* the search form (a static site cannot run ``/search``);
* any POST form (refused: demo mode should never render one);
* any text that looks like a credential (refused);
* query-string and redirect pages other than the queue filters.

usage: python -m src.ui.export_static --out build/demo --db data/state/A.sqlite [--db ...]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

from src.provenance import sha256_file, utc_now_iso

SEEDS = ["/investigate", "/workspace/overview", "/workspace/monitoring", "/", "/workspace/screening", "/workspace/analytics",
         "/workspace/evaluations", "/workspace/audit", "/workspace/settings"]
SKIP_PREFIXES = ("/search", "/alerts/", "/favicon.ico")
LINK = re.compile(r'(href|src|action)="(/[^"]*)"')
SEARCH_FORM = re.compile(r'<form class="search".*?</form>', re.S)
POST_FORM = re.compile(r'<form[^>]*method="post"', re.I)
MAIN_OPEN = re.compile(r"(<main\b[^>]*>)")
REL_LINK = re.compile(r'(?<![\w-])(?:href|src)="(?!https?:|#|mailto:)([^"#]+)(?:#[^"]*)?"')
SECRET_PATTERNS = [re.compile(p) for p in (
    r"nvapi-[A-Za-z0-9_-]{16,}", r"\bsk-[A-Za-z0-9_-]{16,}", r"\bgsk_[A-Za-z0-9]{16,}", r"AIza[0-9A-Za-z_-]{30,}",
    r"(FI_API_KEY|FI_SECRET_KEY|NVIDIA_API_KEY|GROQ_API_KEY|GEMINI_API_KEY|UI_ANALYST_PASSWORD)\s*[=:]\s*\S{8,}")]
HEADERS = """/*
  Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
"""


BANNER = ('<p class="banner" role="note" data-static-export>Static export of recorded investigations, generated '
          '{generated}. Nothing on this site runs live: no monitoring, no AI calls and no analyst decisions. Each '
          'figure comes from a stored, checksummed run.</p>')


# For hosts that cannot send response headers (GitHub Pages). frame-ancestors cannot be set from a meta tag.
META_CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'self\'; '
            'style-src \'self\' \'unsafe-inline\'; form-action \'none\'; base-uri \'none\'">')
FORBIDDEN_FILES = (".sqlite", ".sqlite3", ".db", ".env", ".jsonl", ".py")
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.I)
INLINE_HANDLER = re.compile(r"\son[a-z]+\s*=", re.I)
NETWORK_JS = re.compile(r"fetch\(|XMLHttpRequest|sendBeacon|WebSocket|EventSource|\.submit\(")


SENSITIVE = [(re.compile(p), what) for p, what in (
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", "email address"),
    (r"[A-Za-z]:[\\/]+Users[\\/]", "local Windows user path"),
    (r"/home/[a-z_][a-z0-9_-]*/", "local home path"),
    (r"/Users/[A-Za-z0-9_-]+/", "local macOS user path"),
    (r"\b(approved_by|decided_by)\"?\s*[:=]", "named approver field"),
)]
TEXT_SUFFIXES = {".html", ".js", ".css", ".json", ".svg", ".txt", ""}


class ExportError(RuntimeError):
    pass


def check_site(out: Path) -> list[str]:
    """Everything a publish step re-checks on the committed folder. Empty list = publishable."""
    problems = check_links(out) + validate_static(out)
    demo = out / "DEMO.json"
    if not demo.is_file():
        return problems + ["DEMO.json missing"]
    info = json.loads(demo.read_text(encoding="utf-8"))
    if "not a live feed" not in info.get("mode", ""):
        problems.append("DEMO.json does not state that the demo is recorded, not live")
    listed = info.get("sha256", {})
    present = {f.relative_to(out).as_posix(): f for f in out.rglob("*") if f.is_file() and f.name != "DEMO.json"}
    for rel in sorted(set(present) - set(listed)):
        problems.append(f"{rel}: not in the approved file list (DEMO.json)")
    for rel in sorted(set(listed) - set(present)):
        problems.append(f"{rel}: listed in DEMO.json but missing")
    for rel, f in present.items():
        if rel in listed and sha256_file(f) != listed[rel]:
            problems.append(f"{rel}: changed since export (SHA-256 differs from DEMO.json)")
        if f.suffix in TEXT_SUFFIXES:
            text = f.read_text(encoding="utf-8", errors="replace")
            try:
                check_safe(rel, text)
            except ExportError as exc:
                problems.append(str(exc))
            for rx, what in SENSITIVE:
                if rx.search(text):
                    problems.append(f"{rel}: {what}")
    return problems


def validate_static(out: Path) -> list[str]:
    """The export must be inert: no forms, no inline or networked script, no data files, banner on every page."""
    problems = []
    for f in out.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(out).as_posix()
        if f.name.lower().endswith(FORBIDDEN_FILES) or f.name.startswith(".env"):
            problems.append(f"{rel}: data or code file in the export")
        if f.suffix == ".html":
            text = f.read_text(encoding="utf-8")
            for what, rx in (("form", re.compile(r"<form\b", re.I)), ("inline script", INLINE_SCRIPT),
                             ("inline event handler", INLINE_HANDLER)):
                if rx.search(text):
                    problems.append(f"{rel}: {what}")
            if "data-static-export" not in text:
                problems.append(f"{rel}: no static-export banner")
        elif f.suffix == ".js" and NETWORK_JS.search(f.read_text(encoding="utf-8")):
            problems.append(f"{rel}: script that can make network requests or submit forms")
    if not (out / "_headers").is_file():
        problems.append("_headers missing")
    return problems


def check_links(out: Path) -> list[str]:
    """Every relative href/src in every exported page must resolve to an exported file."""
    broken = []
    for page in out.rglob("*.html"):
        for link in REL_LINK.findall(page.read_text(encoding="utf-8")):
            if not (page.parent / link).resolve().is_file():
                broken.append(f"{page.relative_to(out).as_posix()} -> {link}")
    return broken


def target_file(url: str) -> str:
    """Map a site URL (no fragment) to a relative file path in the export."""
    parts = urlsplit(url)
    path = parts.path.strip("/")
    if parts.query:
        path = f"{path}/q-{re.sub(r'[^A-Za-z0-9]+', '-', parts.query).strip('-')}".lstrip("/")
    last = path.rsplit("/", 1)[-1]
    if "." in last and not parts.query:      # static asset or JSON export keeps its name
        return path
    return f"{path}/index.html" if path else "index.html"


def relative(from_file: str, to_file: str) -> str:
    depth = from_file.count("/")
    return "../" * depth + to_file


def crawlable(url: str) -> bool:
    if url.startswith(SKIP_PREFIXES):
        return False
    q = urlsplit(url).query
    return not q or (urlsplit(url).path == "/" and q.startswith("status="))


def check_safe(name: str, body: str) -> None:
    if POST_FORM.search(body):
        raise ExportError(f"{name}: a POST form was rendered in demo mode; export refused")
    for pat in SECRET_PATTERNS:
        if pat.search(body):
            raise ExportError(f"{name}: text matching a credential pattern; export refused")


def export(db_paths: list[str], out: Path, client=None, meta_csp: bool = False) -> dict:
    if client is None:
        from fastapi.testclient import TestClient

        from src.ui.app import create_app
        client = TestClient(create_app(db_paths, demo_mode=True), base_url="http://127.0.0.1",
                            client=("127.0.0.1", 50000))
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    queue, seen, pages, assets = list(SEEDS), set(), [], []
    generated = utc_now_iso()[:16].replace("T", " ") + " UTC"
    while queue:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        r = client.get(url, follow_redirects=False)
        if r.status_code != 200:
            continue
        name = target_file(url)
        ctype = r.headers.get("content-type", "")
        dest = out / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if "text/html" in ctype:
            html = SEARCH_FORM.sub("", r.text).replace("Local demo · read-only", "Public demo · read-only")
            html = MAIN_OPEN.sub(lambda m: m.group(1) + BANNER.format(generated=generated), html, count=1)
            if meta_csp:
                html = re.sub(r"(<head\b[^>]*>)", lambda m: m.group(1) + META_CSP, html, count=1)

            def rewrite(m: re.Match) -> str:
                attr, link = m.group(1), m.group(2)
                base, frag = urldefrag(link)
                if attr == "action":
                    return m.group(0)
                if crawlable(base) and base not in seen:
                    queue.append(base)
                if not crawlable(base):
                    return f'{attr}="#"'
                return f'{attr}="{relative(name, target_file(base))}{"#" + frag if frag else ""}"'

            html = LINK.sub(rewrite, html)
            check_safe(name, html)
            dest.write_text(html, encoding="utf-8", newline="\n")
            pages.append(name)
        else:
            body = r.content
            check_safe(name, body.decode("utf-8", "replace"))
            dest.write_bytes(body)
            assets.append(name)
            if name.endswith(".js") or name.endswith(".css"):
                for m in LINK.finditer(r.text):
                    if crawlable(m.group(2)):
                        queue.append(m.group(2))
    broken = check_links(out)
    if broken:
        raise ExportError(f"{len(broken)} broken internal links, e.g. {broken[:3]}")
    (out / "_headers").write_text(HEADERS, encoding="utf-8", newline="\n")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # GitHub Pages: serve files as they are
    problems = validate_static(out)
    if problems:
        raise ExportError(f"export is not inert: {problems[:5]}")
    info = {"generated_at_utc": utc_now_iso(), "mode": "static read-only demo of recorded activity; not a live feed",
            "sources": [{"db": Path(p).name, "sha256": sha256_file(Path(p))} for p in db_paths if Path(p).exists()],
            "pages": len(pages), "assets": len(assets), "files": sorted(pages + assets),
            "sha256": {f.relative_to(out).as_posix(): sha256_file(f) for f in sorted(out.rglob("*")) if f.is_file()}}
    (out / "DEMO.json").write_text(json.dumps(info, indent=1), encoding="utf-8", newline="\n")
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="build/demo")
    ap.add_argument("--db", action="append")
    ap.add_argument("--meta-csp", action="store_true", help="add a CSP meta tag (hosts without custom headers)")
    ap.add_argument("--check", metavar="DIR", help="only re-check an existing export (used by the publish workflow)")
    a = ap.parse_args()
    if a.check:
        problems = check_site(Path(a.check))
        for p in problems:
            print("PROBLEM:", p)
        print(f"{a.check}: {'publishable' if not problems else f'{len(problems)} problem(s); do not publish'}")
        raise SystemExit(1 if problems else 0)
    if not a.db:
        ap.error("--db is required to export")
    info = export(a.db, Path(a.out), meta_csp=a.meta_csp)
    print(f"exported {info['pages']} pages and {info['assets']} assets to {a.out} (not published)")


if __name__ == "__main__":
    main()
