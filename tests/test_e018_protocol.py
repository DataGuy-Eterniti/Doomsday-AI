"""E018: frozen protocol, schedule, acceptance criteria, replay helpers and trace fields."""

from __future__ import annotations

import json

import pytest

from experiments import e018_corrected_agent as e018
from src.agents.investigator import Investigator
from src.agents.tools import ToolRegistry
from src.observability.tracing import Tracer
from tests.agent_fakes import make_env, make_signal


def test_frozen_protocol_hash_matches():
    protocol = e018.load_protocol(check_sources=False)
    assert protocol["schema"] == "doomsdayai.e018-protocol/1" and len(protocol["sha256"]) == 64


def test_protocol_keeps_e015_targets_and_adds_unseen_ones():
    protocol = e018.load_protocol(check_sources=False)
    e015 = json.loads((e018.REPO_ROOT / "evals/e015/protocol.json").read_text())
    ids = [t["signal_id"] for t in protocol["targets"]]
    assert ids[:len(e015["targets"])] == [t["signal_id"] for t in e015["targets"]]
    unseen = [t for t in protocol["targets"] if t["origin"] == "unseen"]
    assert unseen and not {t["signal_id"] for t in unseen} & {t["signal_id"] for t in e015["targets"]}
    assert len(ids) == len(set(ids))


def test_schedule_and_budget_are_consistent():
    protocol = e018.load_protocol(check_sources=False)
    plan = e018.schedule(protocol)
    llm = sum(1 for arm, _, _ in plan if arm == "llm")
    assert llm == protocol["budget"]["llm_investigations"]
    assert protocol["budget"]["llm_attempts_total_cap"] == llm * e018.CALLS_PER_INVESTIGATION
    assert protocol["budget"]["personal_expenditure"] == "0"


def test_protocol_is_never_refrozen():
    with pytest.raises(SystemExit):
        e018.freeze()


def test_live_run_requires_a_named_approver(monkeypatch):
    monkeypatch.setattr("sys.argv", ["e018", "run"])
    with pytest.raises(SystemExit, match="approved-by"):
        e018.main()


def _row(arm, status, path, out, unsupported=0, classes=()):
    return {"arm": arm, "signal_status": status, "path": path, "outcome": out,
            "unsupported_claims_in_final_note": unsupported, "failure_classes": list(classes)}


def test_acceptance_does_not_count_fallbacks_as_llm_success():
    rows = [_row("llm", "ALERT", "deterministic_fallback", "verified_finding") for _ in range(3)]
    acc = e018.acceptance(rows)
    assert acc["A3_llm_success"]["value"] == "0/3" and not acc["A3_llm_success"]["met"]
    assert acc["A4_fallbacks"]["value"] == 3 and not acc["A4_fallbacks"]["met"]


def test_acceptance_requires_control_abstention_and_zero_unsupported_claims():
    rows = [_row("deterministic", "INSUFFICIENT_EVIDENCE", "deterministic", "needs_further_investigation"),
            _row("llm", "ALERT", "llm", "verified_finding", unsupported=1)]
    acc = e018.acceptance(rows)
    assert not acc["A2_control_abstention"]["met"] and not acc["A1_unsupported_claims"]["met"]


def test_replay_marks_provider_failures_and_uses_recorded_revisions():
    case = {"draft_note": {"headline": "first"}, "revisions": [{"revised_note": {"headline": "revised"}}]}
    log = {"planner_log": [
        {"kind": "llm_reply", "tool": "fetch_block", "args": {"block": "b"}, "thought": "t"},
        {"kind": "llm_reply", "tool": "finish", "thought": "f"},
        {"kind": "revision_failed"},
        {"kind": "llm_reply", "tool": "finish", "thought": "f2"}]}
    replies, hang_at = e018.recorded_replies(case, log)
    assert hang_at == {2}
    assert json.loads(replies[1]["text"])["case_note"]["headline"] == "first"
    assert json.loads(replies[2]["text"])["case_note"]["headline"] == "revised"


def test_replay_session_serves_a_timeout_then_the_next_reply():
    import requests
    s = e018.ReplaySession([{"kind": "recorded", "text": "{}"}], hang_at={0})
    with pytest.raises(requests.ReadTimeout):
        s.post("u")
    assert s.post("u").text == "{}" and s.stand_ins == 0
    s.post("u")  # beyond the recording: a counted stand-in
    assert s.stand_ins == 1


def test_trace_records_path_outcome_and_failure_classes_separately():
    db, _, store = make_env()
    sig = make_signal(db, status="INSUFFICIENT_EVIDENCE")
    tracer = Tracer()
    res = Investigator(lambda m, t: ToolRegistry(db, store, m, t)).investigate(sig, tracer)
    event = [e for e in res.memory["planner_log"] if e["kind"] == "outcome"][0]
    assert event["path"] == "deterministic" and event["outcome"] == "correct_abstention"
    root = [s for s in res.trace if s["name"] == "agent.investigate"][0]
    assert root["attrs"]["doomsday.outcome"] == "correct_abstention"
