"""E015 runner logic, offline: frozen-protocol check, schedule order and metric definitions."""

from __future__ import annotations

import pytest

from experiments import e015_live_reliability as e015


def test_frozen_protocol_hash_matches_and_schedule_is_fixed():
    protocol = e015.load_protocol(check_sources=False)   # raises if protocol.json changed; works on a fresh clone
    plan = e015.schedule(protocol)
    assert len(protocol["targets"]) == 10
    assert [p[0] for p in plan[:2]] == ["deterministic", "llm"]
    assert sum(p[0] == "llm" for p in plan) == 12 and sum(p[0] == "deterministic" for p in plan) == 10
    worst_case = sum(p[0] == "llm" for p in plan) * protocol["budget"]["llm_calls_per_investigation"]
    assert worst_case <= protocol["budget"]["llm_calls_total"]


def test_changed_protocol_is_refused(monkeypatch, tmp_path):
    (tmp_path / "protocol.json").write_text("{}", encoding="utf-8")
    (tmp_path / "protocol.sha256").write_text("0" * 64 + "  protocol.json\n", encoding="utf-8")
    monkeypatch.setattr(e015, "E015", tmp_path)
    with pytest.raises(SystemExit, match="Protocol changed"):
        e015.load_protocol()


def case(planner, log, passed=True, claims=None, results=None, revisions=None, note_extra=None):
    return {"planner": planner, "memory": {"planner_log": log}, "revisions": revisions or [], "llm_calls": 9,
            "final_note": {"claims": claims or [{"id": "C1"}], **(note_extra or {})},
            "verification": {"passed": passed, "claims_total": 1, "claims_verified": 1 if passed else 0,
                             "narrative_flags": [], "results": results or [{"claim_id": "C1", "outcome": "VERIFIED"}]}}


LLM = "llm:nvidia:m [claims compiled from tool evidence]"


def test_first_attempt_success_requires_a_finished_llm_note_and_a_first_pass():
    m = e015.measure(case(LLM, [{"kind": "verification", "passed": True, "flags": []}]), {}, {})
    assert m["first_attempt_success"] and not m["revision_success"] and m["final_pass"]


def test_revision_success_is_counted_separately():
    log = [{"kind": "verification", "passed": False, "flags": ["speculative_inference"]},
           {"kind": "revision_verified", "passed": True}]
    m = e015.measure(case(LLM, log, revisions=[{}]), {}, {})
    assert not m["first_attempt_success"] and m["revision_success"] and m["narrative_flags_first"] == ["speculative_inference"]


def test_fallback_and_template_are_not_llm_successes():
    fb = e015.measure(case("deterministic-template (no LLM) [fallback after LLM failure]",
                           [{"kind": "fallback", "reason": "LLMError"}, {"kind": "verification", "passed": True}]), {}, {})
    assert fb["fallback"] and fb["final_pass"] and not fb["first_attempt_success"]
    tm = e015.measure(case("llm:nvidia:m [claims and narrative from template: LLM did not finish its note]",
                           [{"kind": "verification", "passed": True}]), {}, {})
    assert tm["template_narrative"] and not tm["first_attempt_success"]


def test_unsupported_claims_left_in_a_final_note_are_counted():
    m = e015.measure(case(LLM, [{"kind": "verification", "passed": False}], passed=False,
                          results=[{"claim_id": "C1", "outcome": "UNSUPPORTED"}]), {}, {})
    assert m["unsupported_claims_in_final_note"] == 1


def test_aggregate_separates_arms_and_counts_skips():
    rows = [{"arm": "llm", "category": "x", "skipped": "budget stop rule"},
            {"arm": "deterministic", "category": "x", "wall_s": 3.0, "evidence_requests": 4, "final_pass": True,
             "narrative_flags_first": [], "unsupported_claims_in_final_note": 0, "llm_claims_written": None,
             "llm_claims_verified": None, "llm_calls": 0}]
    agg = e015.aggregate(rows)
    assert agg["by_arm"]["llm"]["skipped"] == 1 and agg["by_arm"]["llm"]["completed"] == 0
    assert agg["by_arm"]["deterministic"]["final_pass"] == 1


def test_source_databases_are_checked_when_present():
    sources = [e015.STATE / n for n in e015.load_protocol(check_sources=False)["source_databases"]]
    if not all(p.exists() for p in sources):
        pytest.skip("source state databases are git-ignored and absent on a fresh clone")
    e015.load_protocol()   # raises SystemExit if a source database changed since the freeze


def test_missing_source_database_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(e015, "STATE", tmp_path)
    with pytest.raises(SystemExit, match="missing or changed"):
        e015.load_protocol()
