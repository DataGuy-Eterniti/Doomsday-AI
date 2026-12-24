from src.agents.dual_verification import OFFLINE_LABEL, reconcile

PASS = {"passed": True, "narrative_flags": [], "removed_claims": []}
FAIL = {"passed": False, "narrative_flags": [{"issue": "unsupported_negative_screening", "text": "No OFAC match."}],
        "removed_claims": []}


def h(passed, ok=True, **kw):
    return {"ok": ok, "passed": passed, "reason": "r", "eval_id": "ev1", **kw}


def test_agreement():
    v = reconcile(PASS, h(True))
    assert (v.status, v.action, v.hosted_eval_id) == ("agreed_pass", "present", "ev1")
    assert reconcile(FAIL, h(False), revisions_left=1).action == "revise"
    assert reconcile(FAIL, h(False)).action == "abstain"


def test_disputes_never_auto_accept():
    v = reconcile(PASS, h(False))
    assert (v.status, v.action) == ("disputed", "escalate")
    assert reconcile(PASS, h(False), revisions_left=1).action == "revise"
    v = reconcile(FAIL, h(True), revisions_left=2)
    assert (v.status, v.action) == ("disputed", "escalate") and "redaction stands" in v.label
    assert any(r.startswith("deterministic:") for r in v.reasons) and any(r.startswith("hosted:") for r in v.reasons)


def test_offline_mode_is_labelled():
    v = reconcile(PASS, None, offline=True)
    assert (v.status, v.action, v.label) == ("deterministic_only", "present", OFFLINE_LABEL)
    assert reconcile(FAIL, None).action == "abstain"
    v = reconcile(PASS, {"ok": False, "error": "402 payment required"})
    assert v.status == "deterministic_only" and "unavailable" in v.label and v.hosted_passed is None


def test_case_page_labels_offline_and_dual_modes(tmp_path):
    import json
    import sqlite3
    from fastapi.testclient import TestClient
    from src.ui.app import create_app
    from tests.test_ui import _seed
    db = str(tmp_path / "d.sqlite")
    _seed(db)
    client = TestClient(create_app(db, demo_mode=True), base_url="http://127.0.0.1", client=("127.0.0.1", 5))
    assert "Offline mode: deterministic verification only" in client.get("/cases/CASE-UI-1").text
    with sqlite3.connect(db) as c:
        note = json.loads(c.execute("select note from cases where case_id='CASE-UI-1'").fetchone()[0])
        note["dual_verification"] = {"status": "disputed", "action": "escalate", "label": "Disputed: x",
                                     "hosted_eval_id": "ev-9", "trace_id": "t-1"}
        c.execute("update cases set note=? where case_id='CASE-UI-1'", (json.dumps(note),))
    html = client.get("/cases/CASE-UI-1").text
    assert "Dual verification: disputed" in html and "ev-9" in html and "Offline mode" not in html
