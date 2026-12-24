"""Regression tests: one or more per failure class identified in the E015 traces (E017 taxonomy)."""

from __future__ import annotations

import requests

from src.agents.investigator import Investigator, apply_decision_policy, normalise_reply
from src.agents.outcomes import execution_path, failure_classes, outcome
from src.agents.tools import CaseMemory, ToolRegistry
from src.llm import ScriptedProvider
from src.llm import providers as prov
from src.llm.providers import LLMError, OpenAICompatibleProvider
from src.observability.tracing import Tracer
from tests.agent_fakes import BLOCK_HASH, TXID, make_env, make_signal
from tests.test_agent import GOOD_NOTE, _finish
from tests.test_llm import FakeResp, _ok


# ----------------------------------------------------------- provider_timeout
class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class HangThenAnswer:
    """First attempt hangs until its read timeout (the clock advances by it); the next answers."""

    def __init__(self, clock, hangs=1):
        self.clock, self.hangs, self.timeouts = clock, hangs, []

    def post(self, url, json=None, timeout=None, headers=None, **_):
        self.timeouts.append(timeout)
        if len(self.timeouts) <= self.hangs:
            self.clock.t += timeout
            raise requests.ReadTimeout("read timed out")
        return _ok()


def _provider(monkeypatch, session, **kw):
    clock = session.clock
    monkeypatch.setattr(prov.time, "monotonic", clock)
    return OpenAICompatibleProvider(api_key="k", session=session, sleep=lambda s: None, max_calls=10, **kw)


def test_e015_configuration_reproduces_the_lost_retry(monkeypatch):
    sess = HangThenAnswer(Clock())
    p = _provider(monkeypatch, sess, timeout_s=60.0, attempt_timeout_s=60.0)
    try:
        p.complete([{"role": "user", "content": "x"}])
        raise AssertionError("expected the E015 configuration to fail")
    except LLMError as exc:
        assert "deadline exceeded after 1 attempt(s)" in str(exc) and "ReadTimeout" in str(exc)
    assert sess.timeouts == [60.0]  # the retry never ran


def test_hung_attempt_is_retried_within_the_completion_deadline(monkeypatch):
    sess = HangThenAnswer(Clock())
    p = _provider(monkeypatch, sess)  # defaults: 110 s per completion, 50 s per attempt
    assert p.complete([{"role": "user", "content": "x"}]).json() == {"a": 1}
    assert sess.timeouts[0] == 50.0 and len(sess.timeouts) == 2


def test_attempt_timeout_covers_the_slowest_successful_e015_reply():
    assert OpenAICompatibleProvider.attempt_timeout_s > 48.2


def test_gateway_timeout_is_retried():
    class Sess:
        def __init__(self):
            self.script = [FakeResp(504), _ok()]

        def post(self, *a, **k):
            return self.script.pop(0)

    p = OpenAICompatibleProvider(api_key="k", session=Sess(), sleep=lambda s: None, max_calls=5)
    assert p.complete([{"role": "user", "content": "x"}]).json() == {"a": 1}


# -------------------------------------------------- invalid_structured_output
def test_note_without_action_object_is_treated_as_finish():
    reply = normalise_reply({"thought": "done", "case_note": {"headline": "h"}})
    assert reply["action"] == {"tool": "finish"}


def test_string_action_is_mapped_to_the_protocol_shape():
    reply = normalise_reply({"thought": "t", "action": "fetch_tx", "args": {"txid": TXID}})
    assert reply["action"] == {"tool": "fetch_tx", "args": {"txid": TXID}}


def test_unusable_reply_is_still_rejected():
    assert normalise_reply({"thought": "no action, no note"}) == {"thought": "no action, no note"}


# ----------------------------------------------------------------- step_limit
def test_repair_reask_keeps_the_llm_narrative():
    loop = [{"thought": "t", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}] * 3
    db, _, store = make_env()
    sig = make_signal(db)
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t),
                       provider=ScriptedProvider(responses=loop + [{"thought": "garbled"}, _finish(GOOD_NOTE)]),
                       max_steps=3, compile_claims=True)
    res = inv.investigate(sig, Tracer())
    assert res.planner.endswith("[claims compiled from tool evidence]")  # not the template
    assert res.final_note["headline"] == GOOD_NOTE["headline"]


# ------------------------------------------------- invented_identifier / tool_misuse
def _registry(db, store, sig):
    reg = ToolRegistry(db, store, CaseMemory(case_id="C", signal=sig), Tracer(), max_calls=3)
    reg.require_known_ids = True
    return reg


def test_unseen_txid_is_rejected_without_spending_budget():
    db, fake, store = make_env()
    reg = _registry(db, store, make_signal(db))
    step = reg.call("fetch_tx", {"txid": "a1b2c3d4e5f6" * 5 + "a1b2"})
    assert not step["ok"] and "does not appear" in step["error"] and step["rejected_before_call"]
    assert reg.calls == 0


def test_txid_from_the_signal_is_allowed():
    db, _, store = make_env()
    reg = _registry(db, store, make_signal(db))
    assert reg.call("fetch_tx", {"txid": TXID})["ok"] and reg.calls == 1


def test_block_hash_given_to_screen_address_gets_guidance():
    db, _, store = make_env()
    reg = _registry(db, store, make_signal(db))
    step = reg.call("screen_address", {"address": BLOCK_HASH})
    assert "needs a Bitcoin address" in step["error"] and reg.calls == 0


def test_deterministic_planner_is_not_restricted():
    db, _, store = make_env()
    reg = ToolRegistry(db, store, CaseMemory(case_id="C", signal=make_signal(db)), Tracer())
    assert reg._argument_problem("fetch_tx", {"txid": "f" * 64}) is None


# ------------------------------------------- tool_budget_exhausted in fallback
def test_fallback_has_budget_and_reuses_llm_evidence():
    db, _, store = make_env()
    sig = make_signal(db)
    # The LLM spends calls, then the provider fails (script exhausted -> LLMError).
    script = [{"thought": "b", "action": {"tool": "fetch_block", "args": {"block": BLOCK_HASH}}},
              {"thought": "t", "action": {"tool": "fetch_tx", "args": {"txid": TXID}}}]
    inv = Investigator(lambda m, t: ToolRegistry(db, store, m, t, max_calls=2),
                       provider=ScriptedProvider(responses=script), compile_claims=True)
    res = inv.investigate(sig, Tracer())
    assert "[fallback after LLM failure]" in res.planner
    errors = [s.get("error") for s in res.memory["steps"] if not s.get("ok")]
    assert not any("budget" in (e or "") for e in errors), errors
    texts = [c["text"] for c in res.final_note["claims"]]
    assert len(texts) == len(set(texts))  # no duplicate claims from evidence fetched twice
    assert any(e["kind"] == "evidence_reused" for e in res.memory["planner_log"])
    assert execution_path(res.planner) == "deterministic_fallback"  # never counted as LLM success


# ---------------------------------------------------------- missed_abstention
def test_insufficient_evidence_signal_abstains_in_the_deterministic_arm():
    db, _, store = make_env()
    sig = make_signal(db, status="INSUFFICIENT_EVIDENCE")
    res = Investigator(lambda m, t: ToolRegistry(db, store, m, t)).investigate(sig, Tracer())
    note = res.final_note
    assert note["recommended_action"] == "insufficient_evidence" and note["insufficient_evidence"] is True
    assert note["headline"].startswith("Insufficient evidence")
    assert outcome(sig["status"], note, res.verification) == "correct_abstention"


def test_llm_cannot_send_a_non_alert_to_review_as_if_it_were_a_finding():
    db, _, store = make_env()
    sig = make_signal(db, status="INSUFFICIENT_EVIDENCE")
    script = [{"thought": "b", "action": {"tool": "fetch_block", "args": {"block": BLOCK_HASH}}},
              _finish({**GOOD_NOTE, "recommended_action": "analyst_review", "insufficient_evidence": False})]
    res = Investigator(lambda m, t: ToolRegistry(db, store, m, t), provider=ScriptedProvider(responses=script),
                       compile_claims=True).investigate(sig, Tracer())
    assert res.final_note["recommended_action"] == "insufficient_evidence"
    policy = [e for e in res.memory["planner_log"] if e["kind"] == "decision_policy"]
    assert policy and "recommended_action" in policy[0]["changed"]


def test_normal_signal_suggests_no_action():
    note, changed = apply_decision_policy({"recommended_action": "analyst_review"}, {"status": "NORMAL"})
    assert note["recommended_action"] == "no_action_suggested" and changed


def test_alert_is_never_closed_as_no_action():
    note, _ = apply_decision_policy({"recommended_action": "no_action_suggested"}, {"status": "ALERT"})
    assert note["recommended_action"] == "analyst_review"


def test_alert_abstention_is_kept():
    note, changed = apply_decision_policy({"recommended_action": "insufficient_evidence",
                                           "insufficient_evidence": True}, {"status": "SCREENING_HIT"})
    assert note["recommended_action"] == "insufficient_evidence" and not changed


# ------------------------------------------------------------- the taxonomy
def test_failure_classes_cite_log_entries():
    log = [{"kind": "llm_reply", "at": "2026-12-23T23:00:48.000Z", "tool": "fetch_tx", "call": 5},
           {"kind": "fallback", "at": "2026-12-23T23:01:48.000Z", "reason": "LLMError: planner unavailable"}]
    found = failure_classes(log, [], "ALERT", {"recommended_action": "analyst_review"})
    assert [f["class"] for f in found] == ["provider_timeout"] and "60 s" in found[0]["evidence"]


def test_e017_reproduces_from_the_recorded_e015_traces():
    from experiments.e017_failure_taxonomy import analyse
    llm = analyse()["by_arm"]["llm"]
    assert llm["paths"] == {"deterministic_fallback": 4, "llm": 6, "llm_template_narrative": 2}
    assert llm["investigations_with_class"]["provider_timeout"] == 5
    assert llm["investigations_with_class"]["missed_abstention"] == 2
    assert llm["clean_llm_path_and_verified"] == 5 and llm["e015_final_pass"] == 11
