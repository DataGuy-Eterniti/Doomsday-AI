"""Agent, case workflow and tracing tests (offline: fake Esplora, scripted LLM)."""

from __future__ import annotations

import json
import sqlite3

import pytest

from src.agents.investigator import Investigator, render_text
from src.agents.tools import CaseMemory, ToolRegistry
from src.compliance.cases import APPROVED, DISMISSED, PENDING, CaseError, CaseStore
from src.llm import ScriptedProvider, load_settings
from src.observability.tracing import Tracer, init_tracing
from tests.agent_fakes import ADDRESS, BLOCK_HASH, HEIGHT, REAL_TX, TXID, make_env, make_signal

OUT0 = REAL_TX["vout"][0]["value"]


def agent(provider=None, max_calls=12):
    db, fake, store = make_env()
    sig = make_signal(db)
    inv = Investigator(tools_factory=lambda mem, tr: ToolRegistry(db, store, mem, tr, max_calls=max_calls),
                       provider=provider)
    return db, fake, sig, inv


# ------------------------------------------------------------ deterministic
def test_deterministic_investigation_all_claims_verified():
    db, fake, sig, inv = agent()
    res = inv.investigate(sig, Tracer())
    assert res.planner.startswith("deterministic")
    assert res.verification["passed"], res.verification
    assert res.verification["claims_verified"] == res.verification["claims_total"] >= 4
    tools_used = [s["tool"] for s in res.memory["steps"]]
    assert tools_used == ["get_signals", "fetch_block", "fetch_tx", "fetch_address_history"]
    assert set(res.final_note["evidence_index"]) == {"E1", "E2", "E3", "E4"}
    kinds = {s["kind"] for s in res.trace}
    assert {"AGENT", "TOOL", "GUARDRAIL"} <= kinds
    text = render_text(res.final_note, res.verification)
    assert TXID in text and "PENDING ANALYST REVIEW" in text and "no automated blocking" in text


def test_every_claim_cites_an_identifier():
    _, _, sig, inv = agent()
    res = inv.investigate(sig, Tracer())
    for c in res.final_note["claims"]:
        assert c["refs"] and all(r["id"] for r in c["refs"])


def test_tool_errors_become_observations_and_budget_enforced():
    db, fake, store = make_env()
    sig = make_signal(db)
    mem = CaseMemory("C", sig)
    tools = ToolRegistry(db, store, mem, Tracer(), max_calls=2)
    assert tools.call("fetch_tx", {"txid": "f" * 64})["ok"] is False  # 404 -> error observation
    assert tools.call("nope", {})["error"].startswith("unknown tool")
    assert tools.call("fetch_tx", {"txid": TXID})["ok"] is True
    assert "budget" in tools.call("fetch_tx", {"txid": TXID})["error"]
    assert tools.call("fetch_tx", {"bad_arg": 1})["ok"] is False


def test_cache_avoids_refetch_but_address_has_ttl():
    db, fake, store = make_env()
    store.tx(TXID)
    n = fake.requests_made
    store.tx(TXID)
    assert fake.requests_made == n
    t = [1000.0]
    store.clock = lambda: t[0]
    store.address(ADDRESS)
    n = fake.requests_made
    store.address(ADDRESS)
    assert fake.requests_made == n
    t[0] += 601
    store.address(ADDRESS)
    assert fake.requests_made == n + 2


# ------------------------------------------------------------------ LLM path
def _finish(note):
    return {"thought": "done", "action": {"tool": "finish"}, "case_note": note}


GOOD_NOTE = {
    "headline": "Repeated amount pattern needs review.",
    "claims": [{"id": "C1", "text": f"Transaction {TXID} output 0 pays {OUT0} sats.",
                "refs": [{"type": "tx", "id": TXID, "field": "outputs[0].value_sats", "value": OUT0}]}],
    "assessment": "The values alone cannot distinguish batch payouts from other causes; no ownership information was used.",
    "uncertainty": "Short baseline.", "recommended_action": "analyst_review", "insufficient_evidence": False,
}
HALLUCINATED_NOTE = {
    **GOOD_NOTE,
    "claims": GOOD_NOTE["claims"] + [
        {"id": "C2", "text": f"Transaction {TXID} output 0 pays 950000000 sats.",
         "refs": [{"type": "tx", "id": TXID, "field": "outputs[0].value_sats", "value": 950_000_000}]},
        {"id": "C3", "text": "The receiving wallet belongs to a ransomware group.", "refs": []}],
}


def test_llm_agent_hallucination_removed_then_revised():
    provider = ScriptedProvider(responses=[
        {"thought": "Plan: check the cited tx.", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}},
        _finish(HALLUCINATED_NOTE),
        _finish(GOOD_NOTE),  # revision after verifier feedback
    ])
    _, _, sig, inv = agent(provider)
    res = inv.investigate(sig, Tracer())
    assert res.planner == "llm:scripted:scripted"
    assert len(res.revisions) == 1
    before = res.revisions[0]["before"]
    assert before["by_outcome"]["CONTRADICTED"] == 1 and before["by_outcome"]["UNSUPPORTED"] == 1
    assert res.verification["passed"] and res.verification["claims_verified"] == 1
    assert [c["id"] for c in res.final_note["claims"]] == ["C1"]
    # The verifier feedback was actually sent to the model.
    assert "VERIFIER REPORT" in provider.prompts[-1][-1]["content"]
    assert res.memory["plan"] == ["Plan: check the cited tx."]
    assert res.llm_calls == 3
    assert sum(1 for s in res.trace if s["kind"] == "LLM") == 3


def test_llm_revision_still_bad_keeps_only_verified_claims():
    provider = ScriptedProvider(responses=[_finish(HALLUCINATED_NOTE), _finish(HALLUCINATED_NOTE)])
    _, _, sig, inv = agent(provider)
    res = inv.investigate(sig, Tracer())
    assert not res.verification["passed"]
    assert [c["id"] for c in res.final_note["claims"]] == ["C1"]


def test_llm_invalid_json_and_unknown_tool_recovered():
    provider = ScriptedProvider(responses=["not json", {"action": {"tool": "hack_db"}}, _finish(GOOD_NOTE)])
    _, _, sig, inv = agent(provider)
    res = inv.investigate(sig, Tracer())
    assert res.verification["passed"]
    assert res.memory["steps"][0]["error"].startswith("unknown tool")


def test_llm_never_finishing_yields_insufficient_evidence():
    loop = [{"thought": "again", "action": {"tool": "get_signals", "args": {"block_hash": BLOCK_HASH}}}] * 3
    provider = ScriptedProvider(responses=loop + [{"thought": "still no"}, {"thought": "no"}])
    db, fake, store = make_env()
    sig = make_signal(db)
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=provider, max_steps=3)
    res = inv.investigate(sig, Tracer())
    assert res.final_note["insufficient_evidence"] is True


# --------------------------------------------------------------------- cases
def test_case_lifecycle_and_audit():
    db, fake, store = make_env()
    sig = make_signal(db)
    res = Investigator(lambda m, t: ToolRegistry(db, store, m, t)).investigate(sig, Tracer(), case_id="CASE-1")
    cs = CaseStore(db)
    c = cs.create("CASE-1", sig["signal_id"], sig["block_hash"], res.final_note, res.verification,
                  res.memory, res.planner)
    assert c["status"] == PENDING
    with pytest.raises(CaseError):
        cs.decide("CASE-1", APPROVED, "system:bot", "auto approve")
    with pytest.raises(CaseError):
        cs.decide("CASE-1", APPROVED, "Analyst A", "")
    c = cs.decide("CASE-1", APPROVED, "Analyst A", "Pattern warrants escalation to compliance lead.")
    assert c["status"] == APPROVED
    with pytest.raises(CaseError):
        cs.decide("CASE-1", DISMISSED, "Analyst B", "changed my mind")
    log = cs.audit("CASE-1")
    assert [e["action"] for e in log] == ["case_opened", "case_approved"]
    assert log[1]["actor"] == "Analyst A" and log[1]["payload_sha256"]
    with pytest.raises(CaseError):
        cs.create("CASE-1", sig["signal_id"], sig["block_hash"], {}, {}, {}, "x")


def test_audit_log_is_append_only():
    db, _, _ = make_env()
    db.execute("INSERT INTO audit_log (ts, case_id, actor, action) VALUES ('t','c','a','x')")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE audit_log SET actor = 'mallory'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM audit_log")


def test_dismiss_path():
    db, fake, store = make_env()
    sig = make_signal(db)
    cs = CaseStore(db)
    cs.create("CASE-2", sig["signal_id"], sig["block_hash"], {"claims": []}, {"passed": False}, {}, "x")
    assert cs.decide("CASE-2", DISMISSED, "Analyst B", "Known exchange batch payout.")["status"] == DISMISSED
    assert [c["case_id"] for c in cs.list(DISMISSED)] == ["CASE-2"]


# ------------------------------------------------------------------- tracing
def test_tracing_disabled_without_keys_and_records_locally():
    tr = init_tracing(load_settings(env_file=None, environ={}))
    assert tr.status()["future_agi"] == "disabled" and tr.status()["export_verified"] is False
    with tr.span("outer", kind="AGENT", input={"a": 1}) as s:
        with tr.span("inner", kind="TOOL"):
            pass
        s.set_output("ok")
    names = {s["name"]: s for s in tr.export()}
    assert names["inner"]["parent_id"] == names["outer"]["span_id"]
    assert names["outer"]["output"] == "ok" and tr.flush() is None


def test_tracing_failure_never_breaks_pipeline(monkeypatch):
    import fi_instrumentation

    def boom(**kw):
        raise RuntimeError("collector unreachable")

    monkeypatch.setattr(fi_instrumentation, "register", boom)
    tr = init_tracing(load_settings(env_file=None, environ={"FI_API_KEY": "k", "FI_SECRET_KEY": "s"}))
    assert tr.status()["future_agi"] == "failed" and "collector unreachable" in tr.status()["reason"]
    with tr.span("still-works"):
        pass
    assert tr.export()[0]["name"] == "still-works"


def test_span_records_errors():
    tr = Tracer()
    with pytest.raises(ValueError):
        with tr.span("bad"):
            raise ValueError("boom")
    assert tr.export()[0]["status"] == "error"
