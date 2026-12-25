"""Bounded live mode: refusals before spending, budget from a named authorization, read-only results (offline)."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.budget_ledger import BudgetLedger
from src.live_mode import LIVE_TARGETS, NV, LiveLimits, LiveRefused, LiveService
from src.llm import ScriptedProvider
from src.ui.app import create_app

STATE = Path("data/state")
TARGET = "repeated-amounts-980780"
SOURCE_DB = STATE / LIVE_TARGETS[TARGET]["db"]
needs_db = pytest.mark.skipif(not SOURCE_DB.exists(), reason="curated local database not present")
NOTE = {"headline": "h", "assessment": "a", "uncertainty": "u", "recommended_action": "analyst_review",
        "insufficient_evidence": False}


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def service(tmp_path, budget=24, made=None, **limits):
    led = BudgetLedger(tmp_path / "ledger.jsonl")
    if budget:
        led.authorize("Test Operator", {NV: budget}, note="test")

    def factory(session):
        p = ScriptedProvider(responses=[{"thought": "done", "action": {"tool": "finish"}, "case_note": NOTE}] * 6)
        if made is not None:
            made.append(p)
        return p
    return LiveService(led, limits=LiveLimits(**limits), provider_factory=factory, state_dir=STATE,
                       clock=Clock())


def test_refusals_send_nothing(tmp_path):
    made = []
    with pytest.raises(LiveRefused, match="no budget authorization"):
        service(tmp_path / "a", budget=0, made=made).run(TARGET, "1.2.3.4")
    with pytest.raises(LiveRefused, match="Unknown case"):
        service(tmp_path / "b", made=made).run("anything-else", "1.2.3.4")
    with pytest.raises(LiveRefused, match="used up"):
        service(tmp_path / "c", budget=5, made=made, llm_calls_per_run=12).run(TARGET, "1.2.3.4")
    assert made == []  # no provider was even built


def test_limits_from_env_are_clamped():
    lim = LiveLimits.from_env({"LIVE_PER_CLIENT_PER_DAY": "99", "LIVE_LLM_CALLS_PER_RUN": "500",
                               "LIVE_MIN_INTERVAL_S": "1"})
    assert (lim.per_client_per_day, lim.llm_calls_per_run, lim.min_interval_s) == (5, 12, 10)


def test_client_addresses_are_hashed():
    svc = LiveService(BudgetLedger(Path("unused.jsonl")))
    k = svc.client_key("203.0.113.9")
    assert "203.0.113.9" not in k and len(k) == 16


@needs_db
def test_run_is_bounded_read_only_and_rate_limited(tmp_path):
    before = hashlib.sha256(SOURCE_DB.read_bytes()).hexdigest()
    made = []
    svc = service(tmp_path, made=made, per_client_per_day=1, min_interval_s=60)
    svc.state_dir = STATE
    token = svc.run(TARGET, "203.0.113.9")
    r = svc.results[token]
    assert r["ok"], r
    assert made[0].max_calls == 12 and r["llm_attempts"] == made[0].calls_made <= 12
    assert r["case"]["status"].startswith("live result") and r["authorized_by"] == "Test Operator"
    assert hashlib.sha256(SOURCE_DB.read_bytes()).hexdigest() == before  # source database untouched
    kinds = [e["kind"] for e in r["case"]["memory"]["planner_log"]]
    assert "injection_guard_enabled" in kinds
    with pytest.raises(LiveRefused, match="recently"):
        svc.run(TARGET, "198.51.100.7")  # global spacing
    svc.clock.t += 61
    with pytest.raises(LiveRefused, match="Daily"):
        svc.run(TARGET, "203.0.113.9")  # per-client cap
    svc.clock.t += 61
    with pytest.raises(LiveRefused, match="recently") as exc:
        svc._last_run = svc.clock()  # a refusal must not reset spacing: simulate a just-finished run
        svc.run(TARGET, "198.51.100.7")
    assert exc.value


def test_one_run_at_a_time(tmp_path):
    svc = service(tmp_path)
    svc._lock.acquire()
    try:
        with pytest.raises(LiveRefused, match="already running"):
            svc.run(TARGET, "1.2.3.4")
    finally:
        svc._lock.release()


def _client(svc, public=False):
    app = create_app([str(SOURCE_DB)], demo_mode=True, live=svc, public=public)
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 9))


@needs_db
def test_routes_need_csrf_and_render_a_read_only_live_result(tmp_path):
    svc = service(tmp_path)
    with _client(svc) as cl:
        page = cl.get("/live")
        assert page.status_code == 200 and "Test Operator" in page.text
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        assert cl.post("/live/run", data={"target": TARGET, "csrf_token": "x"}).status_code == 403
        assert cl.post("/cases/x/decision", data={"decision": "approve"}).status_code == 403
        r = cl.post("/live/run", data={"target": TARGET, "csrf_token": csrf}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/live/result/")
        res = cl.get(r.headers["location"])
        assert res.status_code == 200 and "Live run." in res.text and "Replay mode." not in res.text
        assert 'href="/cases/' not in res.text.split("rafter")[0]  # no link into decision pages
        again = cl.post("/live/run", data={"target": TARGET, "csrf_token": csrf})
        assert again.status_code == 429 and "recently" in again.text
        assert "/live" in cl.get("/investigate").text


@needs_db
def test_without_live_the_demo_stays_read_only_and_loopback_only(tmp_path):
    app = create_app([str(SOURCE_DB)], demo_mode=True)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 9)) as cl:
        assert cl.get("/live").status_code == 404
        assert cl.post("/live/run", data={"target": "x"}).status_code == 403
        assert "/live" not in cl.get("/investigate").text
    with TestClient(app, base_url="http://127.0.0.1", client=("192.0.2.5", 9)) as cl:
        assert cl.get("/investigate").status_code == 403
    pub = create_app([str(SOURCE_DB)], demo_mode=True, public=True)
    with TestClient(pub, base_url="http://demo.example", client=("192.0.2.5", 9)) as cl:
        assert cl.get("/investigate").status_code == 200
        assert cl.post("/cases/x/decision", data={"decision": "approve"}).status_code == 403


def test_public_mode_requires_read_only_demo():
    with pytest.raises(ValueError):
        create_app([], public=True)


def test_serve_public_refuses_without_approval(monkeypatch):
    from src.cli import main
    monkeypatch.delenv("DOOMSDAY_PUBLIC_DEPLOY_APPROVED", raising=False)
    with pytest.raises(SystemExit, match="refused"):
        main(["serve-public"])
