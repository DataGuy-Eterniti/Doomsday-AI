"""Offline tests for E020 (Future AGI integration). Nothing here touches the network."""
import pytest

from experiments import e020_futureagi_integration as e020
from src.observability.tracing import Tracer

pytestmark = pytest.mark.skipif(not (e020.CASE_DIR / f"{e020.CASE_ID}.json").exists(),
                                reason="recorded E018 case not present")


class _Settings:
    def key(self, name):
        return "test-key-not-real"


class _Result:
    def __init__(self, engine, passed):
        self.score, self.passed, self.reason, self.status = (0.0 if passed else 1.0), passed, "r", "completed"
        self.error, self.latency_ms, self.metadata = None, 12.0, {"engine": engine}


def test_payload_reproduces_recorded_verdicts():
    p = e020.build_payload(e020.load_source())
    assert p["assertions"]["rejected"]["text"].endswith("No sanctions violation indicated.")
    assert p["assertions"]["rejected"]["recheck"]["flags"][0]["issue"] == "unsupported_allegation"
    assert p["assertions"]["corrected"]["recheck"]["passed"] is True
    assert "No sanctions violation" not in p["assertions"]["corrected"]["text"]
    assert p["verified_claims_context"].count("\n") == 3          # 4 verified claims
    assert p["hosted_evaluations"]["engine"] == "turing" and p["hosted_evaluations"]["calls"] == 2


def test_local_engine_result_is_never_reported_as_hosted():
    calls = []

    def fake_eval(name, **kw):
        calls.append(kw)
        return _Result("local", True)

    r = e020.hosted_eval(fake_eval, _Settings(), "text", "ctx")
    assert r["ok"] is False and "not a hosted result" in r["error"]
    assert calls[0]["engine"] == "turing" and calls[0]["model"] == "turing_flash"
    assert set(("input", "output", "context")) <= set(calls[0])


def test_hosted_errors_are_recorded_not_raised():
    def boom(name, **kw):
        raise RuntimeError("401 unauthorized")

    r = e020.hosted_eval(boom, _Settings(), "t", "c")
    assert r == {"ok": False, "error": "RuntimeError: 401 unauthorized"}


def test_trace_tree_marks_replay_and_carries_guardrails_and_evaluators():
    case = e020.load_source()
    payload = e020.build_payload(case)
    tracer, results = Tracer(), {}
    n = [0]

    def fake_eval(name, **kw):
        n[0] += 1
        return _Result("turing", "No sanctions" not in kw["output"])

    e020.emit_trace(tracer, payload, case, results, fake_eval, _Settings())
    spans = tracer.export()
    assert n[0] == e020.MAX_HOSTED_EVALS
    assert len(spans) == 1 + len(payload["trace_plan"]["replayed_spans"]) + 4
    root = [s for s in spans if s["parent_id"] is None]
    assert len(root) == 1 and root[0]["attrs"]["doomsday.replay"] is True
    assert all(s["attrs"].get("doomsday.replay") for s in spans if s["parent_id"] and s["kind"] in ("LLM", "TOOL"))
    guards = {s["name"]: s["attrs"]["doomsday.verification_passed"] for s in spans if s["kind"] == "GUARDRAIL"
              and s["name"].startswith("verifier.narrative_check")}
    assert guards == {"verifier.narrative_check.rejected": False, "verifier.narrative_check.corrected": True}
    assert [s["name"] for s in spans if s["kind"] == "EVALUATOR" and s["name"].startswith("futureagi.")] == [
        "futureagi.detect_hallucination.rejected", "futureagi.detect_hallucination.corrected"]
    assert results["rejected"]["passed"] is False and results["corrected"]["passed"] is True


def test_tracer_records_otel_ids_when_exporting():
    otel = pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    provider, exporter = otel.TracerProvider(), InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    t = Tracer()
    t._otel_tracer = provider.get_tracer("test")
    with t.span("root", kind="AGENT"):
        with t.span("child", kind="TOOL"):
            pass
    recs = t.export()
    assert {r["otel_trace_id"] for r in recs} == {format(exporter.get_finished_spans()[0].context.trace_id, "032x")}
    assert all(len(r["otel_span_id"]) == 16 for r in recs)


def test_run_refuses_without_explicit_approval(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["e020", "run", "--confirm-free-tier"])
    with pytest.raises(SystemExit, match="Nothing was sent"):
        e020.main()
