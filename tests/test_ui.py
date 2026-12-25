"""Analyst UI: queue, detail with verification status, decisions writing the audit log, refusals, escaping."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.compliance.cases import CaseStore
from src.state import StateDB
from src.ui.app import create_app
from src.ui.security import AccessConfig

TXID = "a" * 64


def _client(p):
    app = create_app([p], access=AccessConfig("a.analyst", "test-password-123456"))
    c = TestClient(app)
    c.auth = ("a.analyst", "test-password-123456")
    return c


def _seed(path, headline="Anomaly signal requires analyst review."):
    db = StateDB(path)
    db.save_signal({"signal_id": "b" * 64 + ":repeated_amounts", "name": "repeated_amounts", "height": 5,
                    "block_hash": "b" * 64, "status": "ALERT", "score": 9.0, "threshold": 3.5, "sample_size": 10,
                    "evidence": {}, "explanation": "x", "method": "x", "caveat": "x", "reference_heights": []},
                   "2026-12-19T00:00:00Z")
    ref_ok = {"type": "tx", "id": TXID, "field": "fee", "claimed": 100, "actual": 100, "outcome": "VERIFIED", "reason": ""}
    ref_bad = {"type": "tx", "id": TXID, "field": "fee", "claimed": 7, "actual": 100, "outcome": "CONTRADICTED",
               "reason": "claimed 7 but source has 100"}
    ver = {"passed": False, "claims_total": 2, "claims_verified": 1, "narrative_flags": [],
           "results": [{"claim_id": "C1", "text": f"Transaction {TXID} paid a fee of 100 sats.", "outcome": "VERIFIED",
                        "reasons": [], "refs": [ref_ok]},
                       {"claim_id": "C2", "text": "Fee was 7 sats.", "outcome": "CONTRADICTED",
                        "reasons": ["claimed 7 but source has 100"], "refs": [ref_bad]}],
           "removed_claims": []}
    note = {"headline": headline, "height": 5, "block_hash": "b" * 64, "assessment": "a", "uncertainty": "u",
            "recommended_action": "analyst_review", "disclaimer": "d", "evidence_index": {},
            "claims": [{"id": "C1", "text": "t", "refs": []}]}
    memory = {"plan": ["get_signals(...)"], "steps": [{"step": 1, "tool": "fetch_tx", "args": {"txid": TXID}, "ok": True,
                                                        "evidence_id": "E1", "thought": "check fee"}],
              "planner_log": [{"seq": 1, "kind": "llm_reply", "thought": "Plan: fetch the tx", "tool": "fetch_tx"}]}
    CaseStore(db).create("CASE-UI-1", "b" * 64 + ":repeated_amounts", "b" * 64, note, ver, memory, "llm:test")
    db.conn.close()


def test_queue_detail_and_approve(tmp_path):
    p = str(tmp_path / "s.sqlite")
    _seed(p)
    c = _client(p)
    q = c.get("/")
    assert q.status_code == 200 and "CASE-UI-1" in q.text and "ALERT" in q.text
    d = c.get("/cases/CASE-UI-1")
    assert d.status_code == 200
    assert "badge VERIFIED" in d.text and "badge CONTRADICTED" in d.text and "<s>Fee was 7 sats.</s>" in d.text
    assert f"https://blockstream.info/tx/{TXID}" in d.text and "Plan: fetch the tx" in d.text and "check fee" in d.text
    r = c.post("/cases/CASE-UI-1/decision", data={"decision": "approve", "analyst": "a.analyst",
                                                   "reason": "escalate to MLRO", "csrf_token": c.app.state.csrf_token}, follow_redirects=False)
    assert r.status_code == 303
    d = c.get("/cases/CASE-UI-1")
    assert "Decisions are final" in d.text and "case_approved" in d.text and "a.analyst" in d.text
    assert c.get("/?status=approved").text.count("CASE-UI-1") >= 1


def test_refusals_are_shown_and_nothing_changes(tmp_path):
    p = str(tmp_path / "s.sqlite")
    _seed(p)
    c = _client(p)
    r = c.post("/cases/CASE-UI-1/decision", data={"decision": "dismiss", "analyst": "a", "reason": "no", "csrf_token": c.app.state.csrf_token})
    assert r.status_code == 400 and "Refused" in r.text
    r = c.post("/cases/CASE-UI-1/decision", data={"decision": "approve", "analyst": "system:bot", "reason": "automatic"})
    assert r.status_code == 403
    r = c.post("/cases/CASE-UI-1/decision", data={"decision": "freeze", "analyst": "a", "reason": "freeze it now", "csrf_token": c.app.state.csrf_token})
    assert r.status_code == 400
    assert CaseStore(StateDB(p)).get("CASE-UI-1")["status"] == "pending"
    assert c.get("/cases/NOPE").status_code == 404


def test_output_is_escaped(tmp_path):
    p = str(tmp_path / "s.sqlite")
    _seed(p, headline="<script>alert(1)</script>")
    c = _client(p)
    for url in ("/", "/cases/CASE-UI-1"):
        assert "<script>alert(1)</script>" not in c.get(url).text
    # the queue card shows the accessible title; the model headline is rendered (escaped) on the case page
    assert "&lt;script&gt;" in c.get("/cases/CASE-UI-1").text
