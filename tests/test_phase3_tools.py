"""verify-tracing (no keys / disabled / flushed with a fake exporter) and the held-out scenario validator."""

from __future__ import annotations

import json

from experiments.e005_hallucination_evals import validate
from src.llm.settings import load_settings
from src.observability.tracing import Tracer, verify_tracing


def _settings(**env):
    return load_settings(env_file=None, environ=env)


def test_verify_tracing_without_keys_is_a_noop():
    r = verify_tracing(_settings())
    assert r["result"] == "no_keys" and r["export_verified"] is False
    assert verify_tracing(_settings(FI_TRACING="false", FI_API_KEY="k", FI_SECRET_KEY="s"))["result"] == "disabled"


class _FakeProvider:
    def force_flush(self):
        return True


class _FakeOtel:
    class _CM:
        def __enter__(self):
            class S:
                def set_attribute(self, *a):
                    pass
            return S()

        def __exit__(self, *a):
            return False

    def start_as_current_span(self, name):
        return self._CM()


def test_verify_tracing_flushes_but_never_claims_export_verified():
    def fake_init(settings, project):
        t = Tracer()
        t._provider, t._otel_tracer = _FakeProvider(), _FakeOtel()
        t._status = {"future_agi": "configured", "project": "doomsdayai", "export_verified": False}
        return t
    r = verify_tracing(_settings(FI_API_KEY="k", FI_SECRET_KEY="s"), init=fake_init)
    assert r["result"] == "flushed" and r["export_verified"] is False
    assert r["spans_sent"] == ["verify_tracing.tool", "verify_tracing.guardrail", "verify_tracing.agent"]
    assert r["session_id"] in r["next_step"]
    assert "k" not in json.dumps({k: v for k, v in r.items() if k not in ("next_step", "detail")}).replace('"', " ").split()


def test_verify_tracing_reports_register_failure():
    def failing_init(settings, project):
        t = Tracer()
        t._status = {"future_agi": "failed", "reason": "ConnectionError: x", "export_verified": False}
        return t
    r = verify_tracing(_settings(FI_API_KEY="k", FI_SECRET_KEY="s"), init=failing_init)
    assert r["result"] == "register_failed" and "ConnectionError" in r["detail"]


def _write(d, cands, exps):
    (d / "candidates.jsonl").write_text("\n".join(json.dumps(c) for c in cands) + "\n", encoding="utf-8")
    (d / "expected.jsonl").write_text("\n".join(json.dumps(e) for e in exps) + "\n", encoding="utf-8")


NOTE = {"headline": "h", "claims": [], "assessment": "a", "uncertainty": "u", "recommended_action": "insufficient_evidence",
        "insufficient_evidence": True}


def test_validator_accepts_well_formed_set_and_reports_problems(tmp_path):
    _write(tmp_path, [{"scenario_id": "H01", "case_note": NOTE}],
           [{"scenario_id": "H01", "author": "AB", "expected_verdict": "abstain"}])
    assert validate(tmp_path) == []
    _write(tmp_path, [{"scenario_id": "H01", "case_note": NOTE}, {"scenario_id": "H01", "case_note": {}}],
           [{"scenario_id": "H02", "expected_verdict": "maybe"}])
    problems = " | ".join(validate(tmp_path))
    for needle in ("duplicate", "differ", "expected_verdict", "author", "case_note.headline missing"):
        assert needle in problems, needle
