"""E025 live runner: refuses without authorization; an offline rehearsal exercises the whole path with fakes."""
from __future__ import annotations

import json
import sys
import types

import pytest

from experiments import e025_live as e025
from src.budget_ledger import BudgetLedger
from src.llm import ScriptedProvider
from src.observability.tracing import Tracer

SOURCE = e025.STATE / json.loads(e025.PROTOCOL.read_text(encoding="utf-8"))["target"]["source_db"]
needs_db = pytest.mark.skipif(not SOURCE.exists(), reason="E018 state database not present")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(e025, "LEDGER", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(e025, "OUT_ROOT", tmp_path / "out")
    monkeypatch.setattr(e025, "LOCK", tmp_path / "E025.lock")
    monkeypatch.setattr(e025, "COPY_DIR", tmp_path)
    return tmp_path


def test_check_is_offline_and_prints_no_key_values(sandbox, monkeypatch, capsys):
    import requests
    monkeypatch.setattr(requests.Session, "send", lambda *a, **k: pytest.fail("network used"))
    r = e025.readiness()
    assert r["ready"] is False and any("authorization" in b for b in r["blockers"])
    text = json.dumps(r)
    for bad in ("nvapi-", "sk-", "FI_API_KEY="):
        assert bad not in text


def test_run_refuses_without_authorization(sandbox):
    with pytest.raises(SystemExit, match="Nothing was sent"):
        e025.run("Test Approver")


def test_cli_run_needs_explicit_confirmation(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["e025_live", "run"])
    with pytest.raises(SystemExit, match="confirm-free-tier"):
        e025.main()


def test_outcome_separates_llm_success_from_fallback():
    base = {"verification": {"passed": True, "results": [{"claim_id": "C1", "outcome": "VERIFIED"}]},
            "final_note": {"claims": [{"id": "C1"}]}, "memory": {"planner_log": []}}
    hosted = {"final": {"ok": True, "passed": True}}
    llm = e025.outcome(dict(base, planner="llm:nvidia:m"), [], hosted)
    assert llm["llm_narrative_success"] and llm["C4_narrative_source"] == "llm" and llm["C3_hosted_passes_final"]
    fb = e025.outcome(dict(base, planner="llm:nvidia:m [narrative compiled from verified claims]"), [], hosted)
    assert not fb["llm_narrative_success"] and fb["C4_narrative_source"] == "compiled fallback"
    bad = e025.outcome(dict(base, planner="llm:nvidia:m"), [{"issue": "uncited_statement"}], {})
    assert not bad["C2_verifier_and_binding_pass"] and bad["C3_hosted_passes_final"] is None


class _R:
    def __init__(self):
        self.status, self.passed, self.score, self.reason = "completed", True, 1.0, "fake"
        self.metadata = {"engine": "turing", "eval_id": "rehearsal-eval"}


@needs_db
def test_offline_rehearsal_runs_the_whole_path_without_network(sandbox, monkeypatch):
    import requests
    monkeypatch.setattr(requests.Session, "send", lambda *a, **k: pytest.fail("network used"))
    BudgetLedger(e025.LEDGER).authorize("Test Approver", dict(e025.MAX), note="rehearsal")
    calls = []
    monkeypatch.setitem(sys.modules, "fi.evals",
                        types.SimpleNamespace(evaluate=lambda *a, **k: calls.append(k) or _R()))
    sig_block = "0000000000000000000162ae389328adf70bd3856cd1aff101209465ea1725de"
    note = {"headline": "h", "assessment": "The pattern is consistent with exchange batching.", "uncertainty": "",
            "recommended_action": "analyst_review", "insufficient_evidence": False}
    replies = [{"thought": "plan: fetch the block", "action": {"tool": "fetch_block", "args": {"block": sig_block}}},
               {"thought": "done", "action": {"tool": "finish"}, "case_note": note}] + \
              [{"thought": "rev", "action": {"tool": "finish"}, "case_note": note}] * 4
    s = e025.run("Test Approver", provider_factory=lambda session: ScriptedProvider(responses=list(replies)),
                 tracer_factory=lambda settings: Tracer())
    assert s["rehearsal"] and s["blockchain_requests"] == 0 and s["case_status"] == "pending"
    hosted_calls = [c for c in calls if c.get("engine") == "turing"]  # local `equals` checks also use evaluate()
    assert s["nvidia_http_attempts"] <= 12 and len(hosted_calls) == 2
    assert s["ledger_remaining_after"]["hosted_evaluations"] == 0
    assert s["criteria"]["C4_narrative_source"] == "compiled fallback"  # the scripted note never binds
    assert s["criteria"]["llm_narrative_success"] is False and s["uncertainty_present"]
    assert s["injection_guard"]["mode"] == "local_regex_only" and s["injection_guard"]["hosted"] is False
    assert any(sp["name"] == "guardrail.prompt_injection" for sp in json.loads(
        (e025.OUT_ROOT / s["run_id"] / "spans.json").read_text(encoding="utf-8")))
    assert not list((e025.REPO_ROOT / "data/manifests").glob(f"{s['run_id']}.json"))  # rehearsal: no manifest
    assert not e025.LOCK.exists()
