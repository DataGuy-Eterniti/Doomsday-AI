"""Evidence-bound narratives (E025): citations, explicit uncertainty and the compiled fallback."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.agents.evidence_binding import (check_binding, compose_bound_note, limitation_statements, prompt_rules,
                                         signal_kind)
from src.agents.investigator import Investigator
from src.agents.revision import build_feedback
from src.agents.tools import ToolRegistry
from src.llm import ScriptedProvider
from src.observability.tracing import Tracer
from tests.agent_fakes import BLOCK_HASH, HEIGHT, TXID, make_env, make_signal

ALERT = {"name": "repeated_amounts", "status": "ALERT"}
REPORT = {"results": [
    {"claim_id": "C1", "outcome": "VERIFIED", "text": "Signal repeated_amounts on block height 980780 has status ALERT",
     "refs": []},
    {"claim_id": "C2", "outcome": "VERIFIED", "text": "The most repeated amount occurs 412 times", "refs": []},
    {"claim_id": "C3", "outcome": "CONTRADICTED", "text": "The amount occurs 900 times", "refs": []}]}
LIMITS = limitation_statements(ALERT)


def _note(assessment, uncertainty=" ".join(LIMITS[1:])):
    return {"assessment": assessment, "uncertainty": uncertainty, "recommended_action": "analyst_review"}


def _issues(flags):
    return [f["issue"] for f in flags]


def test_signal_kinds_choose_the_limitation_statements():
    assert signal_kind(ALERT) == "statistical"
    assert signal_kind({"name": "sanctions_screening", "status": "SCREENING_HIT"}) == "sanctions"
    assert signal_kind({"name": "repeated_amounts", "status": "NORMAL"}) == "none"
    assert "OFAC SDN" in limitation_statements({"status": "SCREENING_HIT"})[0]
    assert all("not proof" in s or "not a finding" in s or "cannot show" in s or "No ownership" in s
               for s in LIMITS)


def test_cited_sentences_and_limitations_pass():
    note = _note("The most repeated amount occurs 412 times [C2]. " + LIMITS[0])
    assert check_binding(note, REPORT, ALERT) == []


def test_uncited_background_is_flagged():
    note = _note("Common legitimate explanations include exchange or pool batch payouts. "
                 "The most repeated amount occurs 412 times [C2].")
    assert _issues(check_binding(note, REPORT, ALERT)) == ["uncited_statement"]


def test_citing_a_rejected_or_unknown_claim_is_flagged():
    assert _issues(check_binding(_note("The amount occurs 900 times [C3]."), REPORT, ALERT)) == [
        "citation_not_verified"]
    assert _issues(check_binding(_note("Something [C9]."), REPORT, ALERT)) == ["citation_not_verified"]


def test_value_must_appear_in_the_cited_claim():
    flags = check_binding(_note("The most repeated amount occurs 413 times [C2]."), REPORT, ALERT)
    assert _issues(flags) == ["value_not_in_cited_claim"]
    # the right value cited to the wrong claim is also refused
    flags = check_binding(_note("The most repeated amount occurs 412 times [C1]."), REPORT, ALERT)
    assert _issues(flags) == ["value_not_in_cited_claim"]


def test_empty_uncertainty_is_missing_and_free_text_uncertainty_is_unbound():
    assert "missing_uncertainty_statement" in _issues(check_binding(_note("x [C1].", ""), REPORT, ALERT))
    flags = check_binding(_note("Signal repeated_amounts on block height 980780 has status ALERT [C1].",
                                "This uses a short rolling baseline."), REPORT, ALERT)
    assert _issues(flags) == ["unbound_uncertainty"]


def test_composed_note_uses_only_verified_claims_and_limitations():
    out = compose_bound_note(_note("anything", ""), REPORT, ALERT)
    assert "[C1]" in out["assessment"] and "[C2]" in out["assessment"] and "900" not in out["assessment"]
    assert out["uncertainty"] and check_binding(out, REPORT, ALERT) == []
    assert out["recommended_action"] == "analyst_review" and "fallback" in out["narrative_source"]


def test_composed_note_abstains_when_nothing_is_verified():
    out = compose_bound_note(_note("x"), {"results": [REPORT["results"][2]]}, ALERT)
    assert out["insufficient_evidence"] and out["recommended_action"] == "insufficient_evidence"
    assert out["uncertainty"]


def test_prompt_rules_list_verified_claims_and_limitations_only():
    rules = prompt_rules(ALERT, REPORT)
    assert "[C1]" in rules and "[C2]" in rules and "[C3]" not in rules
    assert all(s in rules for s in LIMITS) and "never left empty" in rules


def test_bound_feedback_never_says_delete_for_the_uncertainty_field():
    report = {"narrative_flags": [{"field": "uncertainty", "issue": "speculative_inference",
                                   "text": "This may be exchange batching."}], "results": REPORT["results"]}
    fb = build_feedback(report, _note("x", "This may be exchange batching."), ALERT, bound=True)
    assert fb["permitted_sentences"] == LIMITS
    text = json.dumps(fb)
    assert "Never leave the uncertainty field empty" in text


E024 = Path("demo-site/cases/CASE-980780-repeated_amounts-f8d5f4/export.json")


@pytest.mark.skipif(not E024.exists(), reason="E024 demo export not present")
def test_e024_final_note_is_flagged_and_its_compiled_fallback_is_bound():
    case = json.loads(E024.read_text(encoding="utf-8"))["case"]
    flags = _issues(check_binding(case["note"], case["verification"], ALERT))
    assert "uncited_statement" in flags and "unbound_uncertainty" in flags
    composed = compose_bound_note(case["note"], case["verification"], ALERT)
    assert check_binding(composed, case["verification"], ALERT) == []


# ---- investigator, bound mode, scripted provider (offline) ----

STEPS = [{"thought": "plan", "action": {"tool": "fetch_block", "args": {"block": BLOCK_HASH}}},
         {"thought": "tx", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}]
SPECULATIVE = "The pattern is consistent with exchange batching."
DRAFT = {"headline": f"Signal repeated_amounts on block height {HEIGHT} has status ALERT.",
         "assessment": SPECULATIVE, "uncertainty": "Exchange batching may explain it.",
         "recommended_action": "analyst_review", "insufficient_evidence": False}
EMPTIED = dict(DRAFT, uncertainty="")


def _finish(note):
    return {"thought": "done", "action": {"tool": "finish"}, "case_note": note}


def _run(replies, bound=True):
    db, _, store = make_env()
    sig = make_signal(db, status="ALERT")
    provider = ScriptedProvider(responses=list(replies))
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=provider, compile_claims=True,
                       evidence_bound=bound)
    return inv.investigate(sig, Tracer()), provider, sig


def test_revision_that_deletes_uncertainty_ends_in_the_compiled_fallback():
    res, provider, sig = _run(STEPS + [_finish(DRAFT), _finish(EMPTIED), _finish(EMPTIED), _finish(DRAFT)])
    assert len(res.revisions) == 2 and provider.responses == [_finish(DRAFT)]  # budget respected
    assert res.verification["passed"]
    note = res.final_note
    assert note["uncertainty"] and SPECULATIVE not in note["assessment"]
    assert note["planner"].endswith("[narrative compiled from verified claims]")
    log = res.memory["planner_log"]
    fb = [e for e in log if e["kind"] == "narrative_fallback"]
    assert fb and fb[0]["verifier_passed"] and fb[0]["binding_flags"] == []
    assert "missing_uncertainty_statement" in fb[0]["replaced_flags"]
    assert check_binding(note, res.verification, sig) == []
    # bound revision prompts carry the binding rules
    assert "EVIDENCE-BOUND NARRATIVE RULES" in provider.prompts[-1][-1]["content"]


def test_bound_mode_off_keeps_the_previous_behaviour():
    res, _, _ = _run(STEPS + [_finish(DRAFT), _finish(EMPTIED), _finish(EMPTIED)], bound=False)
    assert not any(e["kind"] in ("narrative_fallback", "evidence_binding") for e in res.memory["planner_log"])
    assert not res.final_note["planner"].endswith("[narrative compiled from verified claims]")
