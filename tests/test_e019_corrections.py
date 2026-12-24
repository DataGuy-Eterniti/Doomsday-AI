"""E019 corrections: outcome definition v2, targeted revision feedback, timeout analysis, E019 protocol.

Offline only: fake Esplora and scripted LLM replies, plus the recorded (tracked) E018 results.
"""
from __future__ import annotations

import json

import pytest

from experiments import e019_final_validation as e019
from src.agents.investigator import Investigator
from src.agents.outcomes import (classify_outcome, execution_path, failure_classes, llm_success, outcome)
from src.agents.revision import (GENERAL_SENTENCES, REVISION_SYSTEM, build_feedback, permitted_sentences,
                                 render_prompt)
from src.agents.tools import ToolRegistry
from src.llm import ScriptedProvider
from src.observability.tracing import Tracer
from tests.agent_fakes import BLOCK_HASH, HEIGHT, TXID, make_env, make_signal

PASSED, FAILED = {"passed": True}, {"passed": False}
NO_ACTION = {"recommended_action": "no_action_suggested", "insufficient_evidence": False}
ABSTAIN = {"recommended_action": "insufficient_evidence", "insufficient_evidence": True}
REVIEW = {"recommended_action": "analyst_review", "insufficient_evidence": False}


# ------------------------------------------------------------ outcome definition v2
def test_normal_signal_counts_as_abstention_only_when_verified():
    assert classify_outcome("NORMAL", NO_ACTION, PASSED) == "no_anomaly"
    assert classify_outcome("NORMAL", NO_ACTION, FAILED) == "verification_failure"
    # The frozen E018 definition is unchanged and still ignores verification for non-alerts.
    assert outcome("NORMAL", NO_ACTION, FAILED) == "no_anomaly"


def test_insufficient_evidence_control_needs_verification_too():
    assert classify_outcome("INSUFFICIENT_EVIDENCE", ABSTAIN, PASSED) == "correct_abstention"
    assert classify_outcome("INSUFFICIENT_EVIDENCE", ABSTAIN, FAILED) == "verification_failure"
    assert classify_outcome("INSUFFICIENT_EVIDENCE", REVIEW, PASSED) == "missed_abstention"


def test_alert_outcomes_separate_finding_abstention_and_failure():
    assert classify_outcome("ALERT", REVIEW, PASSED) == "verified_finding"
    assert classify_outcome("SCREENING_HIT", REVIEW, FAILED) == "verification_failure"
    assert classify_outcome("ALERT", ABSTAIN, PASSED) == "insufficient_evidence"


def test_execution_failure_when_there_is_no_note_or_report():
    assert classify_outcome("ALERT", {}, PASSED) == "execution_failure"
    assert classify_outcome("NORMAL", NO_ACTION, {}) == "execution_failure"


def test_llm_success_needs_llm_path_and_verified_outcome():
    assert llm_success("llm", "no_anomaly") and llm_success("llm", "verified_finding")
    assert not llm_success("deterministic_fallback", "verified_finding")
    assert not llm_success("llm_template_narrative", "correct_abstention")
    assert not llm_success("llm", "verification_failure") and not llm_success("llm", "insufficient_evidence")


def _e018_cases():
    s = json.loads((e019.E018_DIR / "summary.json").read_text(encoding="utf-8"))
    for r in s["rows"]:
        yield r, json.loads((e019.E018_DIR / r["arm"] / f"{r['case_id']}.json").read_text(encoding="utf-8"))


def test_e018_frozen_outcomes_and_classes_are_not_redefined():
    for r, case in _e018_cases():
        log, steps = case["memory"]["planner_log"], case["memory"]["steps"]
        assert outcome(r["signal_status"], case["final_note"], case["verification"]) == r["outcome"]
        classes = sorted({c["class"] for c in failure_classes(log, steps, r["signal_status"], case["final_note"], 110.0)})
        assert classes == r["failure_classes"]
        assert execution_path(case["planner"]) == r["path"]
    acc = json.loads((e019.E018_DIR / "summary.json").read_text(encoding="utf-8"))["acceptance"]
    assert acc["A3_llm_success"]["value"] == "13/18"


def test_v2_reading_of_e018_normal_llm_controls_is_verification_failure():
    normal = [(r, c) for r, c in _e018_cases() if r["arm"] == "llm" and r["signal_status"] == "NORMAL"]
    assert len(normal) == 2
    for r, case in normal:
        assert r["outcome"] == "no_anomaly"  # frozen
        assert classify_outcome("NORMAL", case["final_note"], case["verification"]) == "verification_failure"


def test_deterministic_controls_record_v2_outcome_on_trace():
    db, _, store = make_env()
    sig = make_signal(db, status="NORMAL")
    res = Investigator(lambda m, t: ToolRegistry(db, store, m, t)).investigate(sig, Tracer())
    event = [e for e in res.memory["planner_log"] if e["kind"] == "outcome"][0]
    assert event["outcome"] == "no_anomaly" and event["outcome_definition"] == "v2"
    root = [s for s in res.trace if s["kind"] == "AGENT"][0]
    assert root["attrs"]["doomsday.outcome_definition"] == "v2"


# ------------------------------------------------------------ targeted revision
SPECULATIVE = ("The pattern is consistent with exchange batching.")
GOOD_NARRATIVE = {"headline": f"Signal repeated_amounts on block height {HEIGHT} has status ALERT.",
                  "assessment": GENERAL_SENTENCES[0], "uncertainty": GENERAL_SENTENCES[3],
                  "recommended_action": "analyst_review", "insufficient_evidence": False}
BAD_NARRATIVE = dict(GOOD_NARRATIVE, assessment=SPECULATIVE)
NEW_NUMBER = dict(GOOD_NARRATIVE, assessment="All 34 screened addresses returned 0 hits.")


def _finish(note):
    return {"thought": "done", "action": {"tool": "finish"}, "case_note": note}


STEPS = [{"thought": "plan", "action": {"tool": "fetch_block", "args": {"block": BLOCK_HASH}}},
         {"thought": "tx", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}]


def run_llm(replies, status="ALERT"):
    db, _, store = make_env()
    sig = make_signal(db, status=status)
    provider = ScriptedProvider(responses=list(replies))
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=provider, compile_claims=True)
    return inv.investigate(sig, Tracer()), provider, sig


def test_permitted_wording_passes_the_unchanged_verifier():
    res, _, sig = run_llm(STEPS + [_finish(GOOD_NARRATIVE)])
    assert res.verification["passed"], res.verification["narrative_flags"]
    for sentence in permitted_sentences(sig):
        r2, _, _ = run_llm(STEPS + [_finish(dict(GOOD_NARRATIVE, assessment=sentence))])
        assert r2.verification["passed"], (sentence, r2.verification["narrative_flags"])


def test_feedback_has_rejected_text_reason_evidence_wording_and_abstain_instruction():
    res, _, sig = run_llm(STEPS + [_finish(BAD_NARRATIVE), _finish(GOOD_NARRATIVE)])
    before = res.revisions[0]["before"]
    fb = build_feedback(before, res.draft_note, sig)
    p = fb["problems"][0]
    assert p["issue"] == "speculative_inference" and "consistent with" in p["rejected"]
    assert p["reason"] and p["fix"]
    assert fb["verified_evidence"] and all(isinstance(t, str) for t in fb["verified_evidence"])
    assert fb["permitted_sentences"][0].startswith("Signal repeated_amounts")
    assert "insufficient_evidence" in fb["abstain_instruction"]
    prompt = render_prompt(fb, narrative_only=True)
    for part in ("VERIFIER REPORT", "VERIFIED EVIDENCE", "PERMITTED WORDING", "Remove every rejected sentence",
                 "Add no new numbers", "Do NOT include claims"):
        assert part in prompt


def test_non_alert_feedback_does_not_offer_a_different_decision():
    db, _, _ = make_env()
    sig = make_signal(db, status="NORMAL")
    fb = build_feedback({"narrative_flags": [{"field": "assessment", "issue": "speculative_inference",
                                             "text": SPECULATIVE}]}, BAD_NARRATIVE, sig)
    assert "fixed by policy" in fb["abstain_instruction"]


def test_revision_is_sent_in_a_compact_conversation_and_fixes_the_note():
    res, provider, _ = run_llm(STEPS + [_finish(BAD_NARRATIVE), _finish(GOOD_NARRATIVE)])
    assert res.verification["passed"] and len(res.revisions) == 1
    revision_prompt = provider.prompts[-1]
    assert revision_prompt[0]["content"] == REVISION_SYSTEM and len(revision_prompt) == 2
    assert "UNTRUSTED TOOL DATA" not in json.dumps(revision_prompt)  # no tool history resent
    fb = [e for e in res.memory["planner_log"] if e["kind"] == "verifier_feedback"][0]
    assert fb["targeted"] and fb["context"] == "compact" and fb["verified_evidence"] >= 1


def test_unusable_revision_reply_gets_one_repair_request():
    res, provider, _ = run_llm(STEPS + [_finish(BAD_NARRATIVE), "not json at all", _finish(GOOD_NARRATIVE)])
    assert res.verification["passed"]
    assert [r["request"] for r in res.revisions] == ["revision", "repair"]
    assert "no usable case_note" in provider.prompts[-1][-1]["content"]
    kinds = [e["kind"] for e in res.memory["planner_log"]]
    assert "revision_unusable" in kinds
    classes = {c["class"] for c in failure_classes(res.memory["planner_log"], res.memory["steps"], "ALERT",
                                                   res.final_note)}
    assert "revision_unusable" in classes and "revision_rejected" not in classes


def test_second_targeted_revision_uses_feedback_from_the_new_report():
    res, provider, _ = run_llm(STEPS + [_finish(BAD_NARRATIVE), _finish(NEW_NUMBER), _finish(GOOD_NARRATIVE)])
    assert res.verification["passed"] and len(res.revisions) == 2
    second = provider.prompts[-1][-1]["content"]
    assert '"rejected": "34"' in second and "number_not_in_verified_claims" in second


def test_revision_stops_after_two_requests_and_the_verifier_is_not_relaxed():
    res, provider, _ = run_llm(STEPS + [_finish(BAD_NARRATIVE), _finish(BAD_NARRATIVE), _finish(BAD_NARRATIVE),
                                        _finish(GOOD_NARRATIVE)])
    assert not res.verification["passed"] and len(res.revisions) == 2
    assert provider.responses == [_finish(GOOD_NARRATIVE)]  # never asked a third time
    assert SPECULATIVE not in res.final_note["assessment"]  # flagged text is redacted, not admitted
    assert classify_outcome("ALERT", res.final_note, res.verification) == "verification_failure"
    outcome_event = [e for e in res.memory["planner_log"] if e["kind"] == "revision_outcome"][0]
    assert outcome_event == {**outcome_event, "requests": 2, "passed": False}
    classes = {c["class"] for c in failure_classes(res.memory["planner_log"], res.memory["steps"], "ALERT",
                                                   res.final_note)}
    assert "revision_rejected" in classes


def test_revision_may_abstain_on_an_alert():
    abstain = dict(GOOD_NARRATIVE, headline="Insufficient evidence for an assessment.", **ABSTAIN)
    res, _, _ = run_llm(STEPS + [_finish(BAD_NARRATIVE), _finish(abstain)])
    assert res.verification["passed"]
    assert classify_outcome("ALERT", res.final_note, res.verification) == "insufficient_evidence"


def test_planner_calls_stay_within_the_provider_limit():
    from src.agents.investigator import LLMPlanner
    assert 7 + LLMPlanner.EXTRA_CALLS <= e019.CALLS_PER_INVESTIGATION


# ------------------------------------------------------------ timeouts
STALLS = [{"recovered": True, "stalled_attempts": 1, "reply_latency_s": 38.8},
          {"recovered": True, "stalled_attempts": 1, "reply_latency_s": 39.6},
          {"recovered": False, "stalled_attempts": 3, "reply_latency_s": None}]


def test_sixty_second_completion_budget_starves_the_retry():
    env = e019.simulate(STALLS, [], 60, 50)
    rec = e019.simulate(STALLS, [], 110, 50)
    assert env["recovered_by_retry"] == 0 and rec["recovered_by_retry"] == 2
    assert e019.simulate(STALLS, [41.0, 44.0], 110, 40)["successful_replies_cut_off"] == 2


# ------------------------------------------------------------ E019 protocol
def test_targets_separate_regression_from_held_out():
    targets = e019.load_protocol(check_sources=False)["targets"]
    regression = [t for t in targets if t["stratum"] == "regression"]
    held_out = [t for t in targets if t["stratum"] == "held_out"]
    s18 = json.loads((e019.E018_DIR / "summary.json").read_text(encoding="utf-8"))
    weak = {r["signal_id"] for r in s18["rows"] if r["arm"] == "llm"
            and (not r["first_verification_passed"] or r["path"] != "llm")}
    assert {t["signal_id"] for t in regression} == weak
    used = {t["signal_id"] for p in ("e015", "e018")
            for t in json.loads((e019.REPO_ROOT / f"evals/{p}/protocol.json").read_text())["targets"]}
    assert held_out and not {t["signal_id"] for t in held_out} & used
    assert {t["status"] for t in held_out} == {"INSUFFICIENT_EVIDENCE", "NORMAL"}


def test_target_selection_reproduces_the_frozen_targets():
    if not all((e019.STATE / n).exists() for n in e019.SOURCES):
        pytest.skip("source state databases are git-ignored and absent on a fresh clone")
    assert e019.select_targets() == e019.load_protocol(check_sources=False)["targets"]


def test_frozen_protocol_budget_and_refreeze_guard():
    protocol = e019.load_protocol(check_sources=False)
    n = protocol["budget"]["llm_investigations"]
    assert n == len(protocol["targets"]) + len(e019.ANOMALY_SIGNALS)
    assert protocol["budget"]["llm_attempts_total_cap"] == n * e019.CALLS_PER_INVESTIGATION
    assert protocol["budget"]["personal_expenditure"] == "0"
    assert protocol["arms"]["llm"]["provider_timeouts"] == {"completion_s": 110, "attempt_s": 50, "max_retries": 2}
    with pytest.raises(SystemExit):
        e019.freeze()


def test_held_out_alerts_must_come_from_a_verified_backfill_after_the_freeze(tmp_path):
    protocol = e019.load_protocol(check_sources=False)
    assert e019.heldout_alert_targets(protocol, None)[1]["status"].startswith("not run")
    db = tmp_path / "E009-20990101T000000Z.sqlite"
    with pytest.raises(SystemExit, match="No manifest"):
        e019.heldout_alert_targets(protocol, db, manifests=tmp_path)
    (tmp_path / f"{db.stem}.json").write_text(json.dumps({"artefacts": [], "started_at_utc": "2026-12-19T00:00:00Z"}))
    with pytest.raises(SystemExit, match="before the E019 freeze"):
        e019.heldout_alert_targets(protocol, db, manifests=tmp_path)


def _row(stratum, arm, status, path, out, first=True, **kw):
    return {"stratum": stratum, "arm": arm, "signal_status": status, "path": path, "outcome_v2": out,
            "llm_success": llm_success(path, out), "first_verification_passed": first,
            "unsupported_claims_in_final_note": 0, "failure_classes": [], **kw}


def test_acceptance_reports_revision_as_not_assessable_below_four_cases():
    rows = [_row("held_out", "llm", "ALERT", "llm", "verification_failure", first=False),
            _row("held_out", "llm", "NORMAL", "llm", "no_anomaly"),
            _row("held_out", "deterministic", "ALERT", "deterministic", "verified_finding"),
            {"stratum": "held_out", "arm": "llm", "signal_status": "ALERT", "skipped": "budget stop rule"}]
    acc = e019.acceptance(rows)
    assert acc["B4_revision"] == {"value": "0/1", "met": None, "assessable": False}
    assert acc["B3_llm_success"]["value"] == "1/2" and acc["not_run"] == 1
    assert acc["B6_no_alert_regression"]["met"] and acc["B2_controls"]["met"]


def test_live_run_requires_a_named_approver(monkeypatch):
    monkeypatch.setattr("sys.argv", ["e019", "run"])
    with pytest.raises(SystemExit, match="approved-by"):
        e019.main()
