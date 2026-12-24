"""Budget ledger and the interruption-safe E024 runner (offline; nothing is sent)."""
import hashlib

import pytest
import requests

from experiments import e024_fresh_traced_investigation as e024
from src.budget_ledger import BudgetExceeded, BudgetLedger, LedgerSession, UnknownOutcome


def test_intent_counts_and_budget(tmp_path):
    led = BudgetLedger(tmp_path / "l.jsonl")
    a = led.authorize("Analyst A", {"calls": 2})
    led.intent(1, "R1", "calls", "k1")
    led.result(1, "R1", "calls", "k1", ok=True)
    led.intent(1, "R1", "calls", "k2")            # sent, never answered: still spent
    assert led.remaining(a["auth_id"]) == {"calls": 0}
    with pytest.raises(BudgetExceeded):
        led.intent(1, "R1", "calls", "k3")
    with pytest.raises(ValueError):
        led.authorize(" ", {"calls": 1})


def test_unknown_outcome_is_not_resent(tmp_path):
    led = BudgetLedger(tmp_path / "l.jsonl")
    led.authorize("Analyst A", {"evals": 3})
    led.intent(1, "R1", "evals", "same")
    with pytest.raises(UnknownOutcome):
        led.intent(1, "R1", "evals", "same")
    led.intent(1, "R1", "evals", "same", allow_unknown=True)  # explicit override still spends budget
    assert led.remaining(1) == {"evals": 1}


def test_unreconciled_upper_bound_then_reconciled(tmp_path):
    led = BudgetLedger(tmp_path / "l.jsonl")
    led.authorize("Analyst A", {"n": 12, "h": 2})
    led.unreconciled(1, "R0", {"n": 12, "h": 2}, note="interrupted")
    assert led.remaining(1) == {"n": 0, "h": 0}
    led.reconcile("R0", {"n": 3, "h": 0}, by="Analyst A", source="provider dashboard")
    assert led.remaining(1) == {"n": 9, "h": 2}


class _Adapter(requests.adapters.BaseAdapter):
    def __init__(self, status=200, fail=False):
        super().__init__()
        self.status, self.fail, self.sent = status, fail, 0

    def send(self, request, **kw):
        self.sent += 1
        if self.fail:
            raise requests.ConnectionError("down")
        r = requests.Response()
        r.status_code, r._content, r.request = self.status, b"{}", request
        return r

    def close(self):
        pass


def test_ledger_session_records_before_sending(tmp_path):
    led = BudgetLedger(tmp_path / "l.jsonl")
    led.authorize("Analyst A", {"nv": 2})
    s = LedgerSession(led, 1, "R1", "nv")
    ad = _Adapter(status=429)
    s.mount("https://", ad)
    assert s.post("https://example.invalid/x").status_code == 429
    s.mount("https://", _Adapter(fail=True))
    with pytest.raises(requests.ConnectionError):
        s.post("https://example.invalid/x")
    with pytest.raises(BudgetExceeded):        # third attempt refused before any byte is sent
        s.post("https://example.invalid/x")
    ev = [r["event"] for r in led.records()]
    assert ev == ["authorization", "intent", "result", "intent", "result"]


def test_e024_seeds_attempt_one_and_refuses_without_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(e024, "LEDGER", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(e024, "LOCK", tmp_path / "E024.lock")
    led = e024.ledger()
    assert led.remaining(1) == {e024.NV: 0, e024.HOSTED: 0, e024.TRACES: 0}
    called = []
    monkeypatch.setattr(e024, "preflight", lambda *a: called.append(1))
    with pytest.raises(SystemExit, match="no budget left"):
        e024.run("Analyst A")
    assert not called and not (tmp_path / "E024.lock").exists()


def test_e024_lock_blocks_second_run(tmp_path, monkeypatch):
    monkeypatch.setattr(e024, "LOCK", tmp_path / "E024.lock")
    e024.acquire_lock("E024-A")
    with pytest.raises(SystemExit, match="Another E024 run"):
        e024.acquire_lock("E024-B")


def test_hosted_phase_reuses_results_and_never_resends_unknown(tmp_path, monkeypatch):
    import experiments.e020_futureagi_integration as e020
    sent = []
    monkeypatch.setattr(e020, "hosted_eval",
                        lambda ev, s, text, ctx: sent.append(text) or {"ok": True, "passed": True, "eval_id": "x"})
    led = BudgetLedger(tmp_path / "l.jsonl")
    led.authorize("Analyst A", {e024.HOSTED: 2})
    auth = led.current()
    items = [("final", "A"), ("draft", "B")]
    h, stop = e024.hosted_phase(led, auth, "R1", None, items, "ctx", None, False, lambda *a, **k: None)
    assert stop is None and sent == ["A", "B"]
    h2, stop2 = e024.hosted_phase(led, auth, "R1", None, items, "ctx", None, False, lambda *a, **k: None)
    assert sent == ["A", "B"] and h2["final"]["reused_from_ledger"] and stop2 is None
    # an interrupted call (intent, no result) is not resent on resume
    led2 = BudgetLedger(tmp_path / "l2.jsonl")
    led2.authorize("Analyst A", {e024.HOSTED: 2})
    key = "R2:final:" + hashlib.sha256(b"A\nctx").hexdigest()[:16]
    led2.intent(1, "R2", e024.HOSTED, key)
    h3, stop3 = e024.hosted_phase(led2, led2.current(), "R2", None, items, "ctx", None, False, lambda *a, **k: None)
    assert "outcome is unknown" in stop3 and h3 == {} and sent == ["A", "B"]
