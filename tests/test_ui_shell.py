"""Regression gates for the enterprise navigation shell, brand assets and search."""
import re

from fastapi.testclient import TestClient

from src.ui.app import create_app
from src.ui.console import NAV_GROUPS
from tests.test_ui import _seed

PAGES = {
    "investigate": "/investigate",
    "overview": "/workspace/overview",
    "monitoring": "/workspace/monitoring",
    "investigations": "/",
    "screening": "/workspace/screening",
    "analytics": "/workspace/analytics",
    "evaluations": "/workspace/evaluations",
    "audit": "/workspace/audit",
    "settings": "/workspace/settings",
}


def _client(tmp_path):
    db = str(tmp_path / "shell.sqlite")
    _seed(db)
    app = create_app(db, demo_mode=True)
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


def test_nav_groups_match_information_architecture():
    groups = {name: [item[0] for item in items] for name, items in NAV_GROUPS}
    assert groups == {
        "Operations": ["investigate", "overview", "monitoring", "investigations", "screening"],
        "Intelligence": ["analytics", "evaluations"],
        "Administration": ["audit", "settings"],
    }


def test_every_page_marks_exactly_one_active_link(tmp_path):
    with _client(tmp_path) as c:
        for key, url in PAGES.items():
            html = c.get(url).text
            active = re.findall(r'<a class="navlink active"[^>]*href="([^"]+)"|<a href="([^"]+)" class="navlink active"', html)
            assert len(active) == 1, (url, active)
            assert PAGES[key] in "".join(active[0]), (url, active)
            assert 'aria-current="page"' in html, url


def test_legacy_routes_redirect_to_new_sections(tmp_path):
    with _client(tmp_path) as c:
        for old, new in {"/workspace/monitor": "/workspace/monitoring",
                         "/workspace/alerts": "/workspace/monitoring",
                         "/workspace/sanctions": "/workspace/screening",
                         "/workspace/statistics": "/workspace/analytics"}.items():
            r = c.get(old, follow_redirects=False)
            assert r.status_code in (307, 308), old
            assert r.headers["location"].startswith(new), old
            assert c.get(old).status_code == 200, old


def test_brand_assets_are_served_and_allow_listed(tmp_path):
    with _client(tmp_path) as c:
        for path in ("/static/brand/mark.svg", "/static/brand/favicon.svg"):
            r = c.get(path)
            assert r.status_code == 200 and "<svg" in r.text, path
        assert c.get("/static/shell.js").status_code == 200
        assert c.get("/favicon.ico", follow_redirects=False).headers["location"] == "/static/brand/favicon.svg"
        for bad in ("/static/../.env", "/static/..%2f..%2f.env", "/static/brand/missing.svg", "/static/app.py"):
            assert c.get(bad).status_code == 404, bad


def test_shell_positioning_and_no_live_or_partner_claims(tmp_path):
    with _client(tmp_path) as c:
        for url in PAGES.values():
            html = c.get(url).text
            assert "DOOMSDAY AI" in html and "Financial Crime Intelligence" in html, url
            assert "Recorded activity" in html, url
            assert "Built for Future AGI Hacks · Geek Room × Future AGI" in html, url
            assert re.search(r"endorsed by|official partner|in partnership with|certified by", html, re.I) is None, url
            assert re.search(r"\blive feed\b", html.replace("not a live feed", "")) is None, url
            assert "<script>" not in html, url  # CSP forbids inline scripts


def test_overview_answers_the_four_questions(tmp_path):
    with _client(tmp_path) as c:
        html = c.get("/workspace/overview").text
        for q in ("What is being monitored", "What needs investigation",
                  "What has been verified", "What needs a human"):
            assert q.lower() in html.lower(), q
        assert "Detect. Investigate. Verify." in html


def test_search_finds_cases_and_rejects_nothing_unsafely(tmp_path):
    with _client(tmp_path) as c:
        html = c.get("/search", params={"q": "CASE-UI-1"}).text
        assert "/cases/CASE-UI-1" in html
        empty = c.get("/search", params={"q": "zzzz-no-such-thing"})
        assert empty.status_code == 200 and "No matches" in empty.text
        xss = c.get("/search", params={"q": "<script>alert(1)</script>"}).text
        assert "<script>alert(1)</script>" not in xss
        assert c.get("/search", params={"q": "x" * 500}).status_code == 200


def test_verifier_corrections_from_planner_log():
    from src.ui.app import verifier_corrections
    fb = {"kind": "verifier_feedback", "problems": [
        {"field": "assessment", "issue": "unsupported_allegation", "text": "No sanctions violation indicated."}]}
    passed = verifier_corrections({"planner_log": [fb, {"kind": "revision_verified", "passed": True, "claims_verified": 4}]})
    assert passed == [{"text": "No sanctions violation indicated.", "field": "assessment",
                       "issue": "unsupported_allegation",
                       "next": "The model revised the note; the revision passed verification with 4 claims verified."}]
    rejected = verifier_corrections({"planner_log": [fb, {"kind": "revision_outcome", "passed": False}]})
    assert "redacted" in rejected[0]["next"]
    assert "redacted" in verifier_corrections({"planner_log": [fb]})[0]["next"]
    assert verifier_corrections({}) == [] and verifier_corrections(None) == []
