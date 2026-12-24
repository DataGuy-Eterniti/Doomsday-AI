"""Regression gates for the explicit password-free local console."""
from fastapi.testclient import TestClient

from src.ui.app import create_app
from src.ui.security import AccessConfig
from tests.test_ui import _seed


def test_local_demo_read_only(tmp_path):
    db = str(tmp_path / "console.sqlite")
    _seed(db)
    app = create_app(db, demo_mode=True)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        for url in ("/workspace/overview", "/workspace/monitor", "/workspace/alerts",
                    "/workspace/sanctions", "/workspace/statistics", "/workspace/evaluations",
                    "/workspace/audit", "/workspace/settings", "/", "/cases/CASE-UI-1",
                    "/cases/CASE-UI-1/export.json"):
            assert c.get(url).status_code == 200, url
        assert "Local demo · read-only" in c.get("/").text
        assert "Approve escalation</button>" not in c.get("/cases/CASE-UI-1").text
        assert c.post("/cases/CASE-UI-1/decision", data={"decision": "approve"}).status_code == 403
        assert c.post("/alerts/investigate", data={}).status_code == 403
        assert c.get("/", headers={"host": "external.example"}).status_code == 403
    with TestClient(app, base_url="http://127.0.0.1", client=("192.0.2.1", 50000)) as c:
        assert c.get("/").status_code == 403


def test_original_authenticated_mode(tmp_path):
    db = str(tmp_path / "console.sqlite")
    _seed(db)
    app = create_app(db, access=AccessConfig("a.analyst", "test-password-123456"))
    with TestClient(app) as c:
        assert c.get("/").status_code == 401
        c.auth = ("a.analyst", "test-password-123456")
        assert "Approve escalation</button>" in c.get("/cases/CASE-UI-1").text
        response = c.post("/cases/CASE-UI-1/decision",
                          data={"decision": "approve", "reason": "synthetic test only",
                                "csrf_token": app.state.csrf_token}, follow_redirects=False)
        assert response.status_code == 303


def test_verified_research_export(tmp_path, monkeypatch):
    import hashlib
    import json
    from src.ui import console
    root = tmp_path / "results/raw/E013_test"
    root.mkdir(parents=True)
    contents = {
        "E013_results.json": b"{}",
        "E013_temporal_evaluation.pdf": b"fixture",
        "E013_temporal_evaluation.png": b"fixture",
        "E013_temporal_evaluation.svg": b"fixture",
        "temporal_summary.csv": b"Year,Positives,Baseline_AP,Benford_AP,AP_Change_Pct,Status\n2014,100,0.1,0.09,-10,eligible_for_exploratory_comparison\n2018,1,0.00001,0.00002,100,underpowered_descriptive_only\n",
    }
    manifest = {}
    for name, data in contents.items():
        (root / name).write_bytes(data)
        manifest[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    (root / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(console, "REPO_ROOT", tmp_path)
    rows = console.verified_research()
    assert len(rows) == 2
    assert rows[0]["delta"] == -10
    assert rows[1]["underpowered"]
    (root / "temporal_summary.csv").write_bytes(b"modified")
    assert console.verified_research() == []
