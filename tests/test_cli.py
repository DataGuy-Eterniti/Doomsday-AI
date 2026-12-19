"""Offline CLI tests: human approval workflow and refusals (no network)."""

from __future__ import annotations

from src.cli import main
from src.compliance.cases import CaseStore
from src.state import StateDB


def _seed(path) -> str:
    db = StateDB(path)
    note = {"case_id": "CASE-T1", "headline": "Anomaly signal requires analyst review.", "claims": [],
            "assessment": "", "uncertainty": "Short window.", "recommended_action": "analyst_review",
            "height": 1, "block_hash": "00" * 32, "signal_id": "x:repeated_amounts", "planner": "deterministic"}
    CaseStore(db).create("CASE-T1", "x:repeated_amounts", "00" * 32, note,
                         {"passed": False, "claims_verified": 0, "claims_total": 0, "removed_claims": []},
                         {}, "deterministic")
    db.conn.close()
    return "CASE-T1"


def test_cases_list_show_approve_and_audit(tmp_path, capsys):
    db = str(tmp_path / "s.sqlite")
    cid = _seed(db)
    assert main(["cases", "list", "--db", db]) == 0
    assert "pending" in capsys.readouterr().out
    assert main(["cases", "show", cid, "--db", db]) == 0
    assert "PENDING ANALYST REVIEW" in capsys.readouterr().out
    assert main(["cases", "approve", cid, "--db", db, "--analyst", "a.analyst", "--reason", "escalate to MLRO"]) == 0
    assert "approved" in capsys.readouterr().out
    assert main(["cases", "audit", cid, "--db", db]) == 0
    out = capsys.readouterr().out
    assert "case_opened" in out and "case_approved" in out and "a.analyst" in out


def test_cases_refusals(tmp_path, capsys):
    db = str(tmp_path / "s.sqlite")
    cid = _seed(db)
    assert main(["cases", "dismiss", cid, "--db", db, "--analyst", "a.analyst", "--reason", "no"]) == 2
    assert "reason" in capsys.readouterr().err
    assert main(["cases", "approve", cid, "--db", db, "--analyst", "system:bot", "--reason", "auto approve"]) == 2
    assert "human analyst" in capsys.readouterr().err
    assert main(["cases", "dismiss", cid, "--db", db, "--analyst", "b.analyst", "--reason", "benign batch payout"]) == 0
    capsys.readouterr()
    # final states cannot be changed
    assert main(["cases", "approve", cid, "--db", db, "--analyst", "b.analyst", "--reason", "changed my mind"]) == 2
    assert "cannot move" in capsys.readouterr().err
    assert main(["cases", "show", "NOPE", "--db", db]) == 2


def test_signals_on_empty_db(tmp_path, capsys):
    assert main(["signals", "--db", str(tmp_path / "e.sqlite")]) == 1
    assert "no blocks" in capsys.readouterr().out
