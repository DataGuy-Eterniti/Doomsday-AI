"""Compiled-claims mode: the LLM plans and writes the narrative; claims come from tool evidence."""

from __future__ import annotations

from src.agents.investigator import Investigator, merge_compiled_claims
from src.agents.tools import ToolRegistry
from src.llm import ScriptedProvider
from src.observability.tracing import Tracer
from tests.agent_fakes import BLOCK_HASH, TXID, make_env, make_signal
from tests.test_agent import GOOD_NOTE, HALLUCINATED_NOTE, _finish


def run(responses):
    db, _, store = make_env()
    sig = make_signal(db)
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=ScriptedProvider(responses=responses),
                       compile_claims=True)
    return inv.investigate(sig, Tracer())


def steps(*extra):
    return [{"thought": "plan", "action": {"tool": "fetch_block", "args": {"block": BLOCK_HASH}}},
            {"thought": "tx", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}, *extra]


def test_hallucinated_llm_claims_are_measured_but_not_used():
    res = run(steps(_finish(HALLUCINATED_NOTE)))
    assert res.planner.endswith("[claims compiled from tool evidence]")
    assert res.verification["passed"], res.verification
    assert res.verification["claims_verified"] == res.verification["claims_total"] >= 3
    assert res.final_note["headline"] == HALLUCINATED_NOTE["headline"]  # LLM narrative kept
    assert "950000000" not in str(res.final_note["claims"])  # hallucinated value never reaches the case
    checked = [e for e in res.memory["planner_log"] if e["kind"] == "llm_claims_checked"][0]
    assert checked["claims_verified"] < checked["claims_total"]  # the LLM's own accuracy is recorded


def test_compiled_claims_cite_the_llms_own_tool_calls():
    res = run(steps(_finish(GOOD_NOTE)))
    cited = {r["id"] for c in res.final_note["claims"] for r in c["refs"]}
    assert TXID in cited and BLOCK_HASH in cited
    assert [s["tool"] for s in res.memory["steps"]] == ["fetch_block", "fetch_tx"]


def test_llm_narrative_is_still_verified():
    bad = {**GOOD_NOTE, "assessment": "This is clearly money laundering."}
    res = run(steps(_finish(bad), _finish(bad)))
    assert not res.verification["passed"]
    assert any(f["issue"] == "unsupported_allegation" for f in res.verification["narrative_flags"])


def test_merge_keeps_narrative_and_replaces_claims():
    llm = {"headline": "H", "assessment": "A", "uncertainty": "U", "recommended_action": "analyst_review",
           "insufficient_evidence": False, "claims": [{"id": "C9"}]}
    compiled = {"headline": "x", "claims": [{"id": "C1"}]}
    merged = merge_compiled_claims(llm, compiled)
    assert merged["headline"] == "H" and merged["claims"] == [{"id": "C1"}]
    assert merge_compiled_claims({}, compiled)["headline"] == "x"  # missing narrative falls back to compiled


def test_unfinished_llm_note_is_labelled_template_narrative():
    loop = [{"thought": "t", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}] * 3
    db, _, store = make_env()
    sig = make_signal(db)
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t),
                       provider=ScriptedProvider(responses=loop + [{"thought": "no note"}] * 2),
                       max_steps=3, compile_claims=True)
    res = inv.investigate(sig, Tracer())
    assert res.planner.endswith("[claims and narrative from template: LLM did not finish its note]")
    assert any(e["kind"] == "structured_output_repair" for e in res.memory["planner_log"])  # one bounded re-ask
    assert "did not produce" not in res.final_note["headline"]
    assert res.verification["passed"]


def test_llm_narrative_number_must_match_a_verified_claim():
    wrong = {**GOOD_NOTE, "uncertainty": "The block timestamp corresponds to 10 March 2020."}
    res = run(steps(_finish(wrong), _finish(wrong)))
    assert not res.verification["passed"]
    flagged = {f["text"] for f in res.verification["narrative_flags"] if f["issue"] == "number_not_in_verified_claims"}
    assert flagged == {"10", "2020"}


def test_llm_narrative_numbers_backed_by_claims_pass():
    from tests.agent_fakes import HEIGHT
    ok = {**GOOD_NOTE, "assessment": f"The block at height {HEIGHT} was reviewed; 1 transaction is cited."}
    res = run(steps(_finish(ok)))
    assert res.verification["passed"], res.verification["narrative_flags"]


def test_fallback_records_the_provider_error_detail():
    from src.llm.providers import LLMError

    class Failing:
        name, model, calls, timeout_s = "nvidia", "m", 0, 30.0

        def complete(self, *a, **k):
            raise LLMError("nvidia returned HTTP 429")

    db, _, store = make_env()
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=Failing(), compile_claims=True)
    res = inv.investigate(make_signal(db), Tracer())
    fb = [e for e in res.memory["planner_log"] if e["kind"] == "fallback"][0]
    assert fb["detail"] == "nvidia returned HTTP 429" and res.verification["passed"]
