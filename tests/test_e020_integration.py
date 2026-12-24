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
        self.error, self.latency_ms = None, 12.0
        self.metadata = {"engine": engine} if engine else {"eval_id": "ev-test-1"}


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
        return _Result(None, "No sanctions" not in kw["output"])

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


def test_result_without_eval_id_or_engine_is_not_hosted():
    class Bare(_Result):
        def __init__(self):
            super().__init__("local", True)
            self.metadata = {}

    r = e020.hosted_eval(lambda name, **kw: Bare(), _Settings(), "t", "c")
    assert r["ok"] is False and "eval_id" in r["error"]


def test_hosted_result_keeps_eval_id():
    r = e020.hosted_eval(lambda name, **kw: _Result(None, True), _Settings(), "t", "c")
    assert r["ok"] is True and r["eval_id"] == "ev-test-1"


def test_confirm_records_human_and_credits(tmp_path, monkeypatch):
    import json
    from src import provenance
    root = tmp_path
    (root / "data/manifests").mkdir(parents=True)
    run_dir = root / "results/e020_futureagi_integration/E020-RUN"
    f = provenance.write_json(run_dir / "summary.json", {"hosted": True})
    man = provenance.build_manifest(run_id="E020-RUN", experiment="x", started_at=provenance.utc_now_iso(), config={},
                                    files=[f], extra={"summary": {"hosted": True, "trace_id": "t1"}})
    monkeypatch.setattr(e020, "REPO_ROOT", root)
    monkeypatch.setattr(e020, "OUT_ROOT", root / "results/e020_futureagi_integration")
    monkeypatch.setattr(provenance, "REPO_ROOT", root)
    (root / "data/manifests/E020-RUN.json").write_text(json.dumps(man))
    with pytest.raises(SystemExit, match="trace-seen"):
        e020.confirm("E020-RUN", "A. Analyst", False, False)
    e020.confirm("E020-RUN", "A. Analyst", True, True, "0.002", "1999.998")
    new = [p for p in (root / "data/manifests").glob("E020-*.json") if p.name != "E020-RUN.json"]
    s = json.loads(new[0].read_text())["summary"]
    assert s["ui_confirmed"] and s["ui_confirmed_by"] == "A. Analyst" and s["confirms_run"] == "E020-RUN"
    assert s["credits_used"] == "0.002" and s["credits_remaining"] == "1999.998"


def test_evaluations_page_reports_real_hosted_run_honestly():
    from src.ui.dashboard import hosted_status
    if not list((e020.REPO_ROOT / "data/manifests").glob("E020-*.json")):
        pytest.skip("no E020 run recorded")
    h = hosted_status()
    assert h["status"] in ("Sent; awaiting UI check", "Received in Future AGI")
    assert h["verified"] == (h["status"] == "Received in Future AGI")
    labels = [e["label"] for e in h["evals"]]
    assert labels == ["Original (rejected by verifier)", "Revised (accepted by verifier)"]
    for e in h["evals"]:
        assert e["eval_id"] != "-" or not e["ok"]
