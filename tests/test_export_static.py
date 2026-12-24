"""Offline tests for the static read-only demo exporter."""
import json
import re

import pytest

from src.ui import export_static as ex
from tests.test_ui import _seed


def test_target_file_mapping():
    assert ex.target_file("/") == "index.html"
    assert ex.target_file("/workspace/overview") == "workspace/overview/index.html"
    assert ex.target_file("/cases/C1/export.json") == "cases/C1/export.json"
    assert ex.target_file("/static/brand/favicon.svg") == "static/brand/favicon.svg"
    assert ex.target_file("/?status=pending") == "q-status-pending/index.html"
    assert ex.relative("workspace/overview/index.html", "index.html") == "../../index.html"


def test_export_is_static_relative_and_safe(tmp_path):
    db = str(tmp_path / "x.sqlite")
    _seed(db)
    out = tmp_path / "site"
    info = ex.export([db], out)
    assert info["pages"] >= 9 and (out / "index.html").exists() and (out / "_headers").exists()
    assert (out / "cases/CASE-UI-1/index.html").exists() and (out / "cases/CASE-UI-1/export.json").exists()
    demo = json.loads((out / "DEMO.json").read_text())
    assert demo["sources"][0]["db"] == "x.sqlite" and "not a live feed" in demo["mode"]
    for f in out.rglob("*.html"):
        html = f.read_text(encoding="utf-8")
        assert not re.search(r'(href|src)="/', html), f          # every internal link is relative
        assert 'class="search"' not in html and 'method="post"' not in html.lower()
        assert "Public demo · read-only" in html and "Recorded activity" in html


def test_export_refuses_credentials_and_post_forms():
    with pytest.raises(ex.ExportError, match="credential"):
        ex.check_safe("p", "token nvapi-" + "a" * 30)
    with pytest.raises(ex.ExportError, match="credential"):
        ex.check_safe("p", "FI_SECRET_KEY=abcdefghijkl")
    with pytest.raises(ex.ExportError, match="POST"):
        ex.check_safe("p", '<form method="post" action="/x">')
    ex.check_safe("p", "<p>FI_API_KEY is configured</p>")      # naming a variable is fine


def test_export_banner_and_link_check(tmp_path):
    db = str(tmp_path / "b.sqlite")
    _seed(db)
    out = tmp_path / "site"
    ex.export([db], out)
    assert ex.check_links(out) == []
    for f in out.rglob("*.html"):
        assert "data-static-export" in f.read_text(encoding="utf-8"), f
    (out / "index.html").write_text('<g data-src="addr:1abc" data-dst="tx:00ff"></g><a href="missing/index.html">x</a>',
                                    encoding="utf-8")  # graph data attributes are not links
    assert ex.check_links(out) == ["index.html -> missing/index.html"]


def test_validate_static_rejects_active_content(tmp_path):
    db = str(tmp_path / "v.sqlite")
    _seed(db)
    out = tmp_path / "site"
    ex.export([db], out, meta_csp=True)
    assert ex.validate_static(out) == [] and (out / ".nojekyll").exists()
    assert all('http-equiv="Content-Security-Policy"' in f.read_text(encoding="utf-8") for f in out.rglob("*.html"))
    page = out / "index.html"
    page.write_text(page.read_text(encoding="utf-8") + '<form><button onclick="x()">x</button></form><script>1</script>',
                    encoding="utf-8")
    (out / "leak.sqlite").write_bytes(b"x")
    js = next(out.rglob("*.js"))
    js.write_text("fetch('/alerts/investigate')", encoding="utf-8")
    problems = "\n".join(ex.validate_static(out))
    for what in ("form", "inline script", "inline event handler", "data or code file", "network requests"):
        assert what in problems, what


def test_check_site_blocks_unapproved_or_sensitive_content(tmp_path):
    db = str(tmp_path / "c.sqlite")
    _seed(db)
    out = tmp_path / "site"
    ex.export([db], out, meta_csp=True)
    assert ex.check_site(out) == []
    (out / "extra.html").write_text("<p data-static-export>x</p>", encoding="utf-8")
    page = out / "index.html"
    page.write_text(page.read_text(encoding="utf-8") + "<p>analyst.person@example.com C:\\Users\\someone\\x</p>",
                    encoding="utf-8")
    problems = "\n".join(ex.check_site(out))
    for what in ("extra.html: not in the approved file list", "index.html: changed since export",
                 "email address", "local Windows user path"):
        assert what in problems, what