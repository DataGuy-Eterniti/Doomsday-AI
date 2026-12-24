"""Tracing for the investigation pipeline.

* A **local span log** is always recorded: name, kind, timing, truncated input and output,
  status and errors. It is saved with each case as evidence.
* **Future AGI export** (``fi_instrumentation.register``, OTLP) is switched on only when both
  ``FI_API_KEY`` and ``FI_SECRET_KEY`` are present and ``FI_TRACING`` is not disabled.
  Otherwise it is a no-op and no network call is made.

Honesty rule: ``status()`` reports ``configured`` after a successful ``register()``, but
``export_verified`` stays ``False`` until a human confirms in the Future AGI UI that the
spans arrived. The OTLP batch exporter does not reliably report delivery to the caller.
"""

from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from src.provenance import utc_now_iso

MAX_ATTR_CHARS = 4000


def _text(value: Any) -> str:
    s = value if isinstance(value, str) else json.dumps(value, default=str, sort_keys=True)
    return s if len(s) <= MAX_ATTR_CHARS else s[:MAX_ATTR_CHARS] + "...[truncated]"


@dataclass
class SpanHandle:
    record: dict
    otel_span: Any = None

    def set_output(self, value: Any) -> None:
        self.record["output"] = _text(value)
        if self.otel_span is not None:
            self.otel_span.set_attribute("output.value", self.record["output"])

    def set_attr(self, key: str, value: Any) -> None:
        self.record.setdefault("attrs", {})[key] = value
        if self.otel_span is not None and isinstance(value, (str, int, float, bool)):
            self.otel_span.set_attribute(key, value)


@dataclass
class Tracer:
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    spans: list[dict] = field(default_factory=list)
    _otel_tracer: Any = None
    _provider: Any = None
    _status: dict = field(default_factory=lambda: {"future_agi": "disabled",
                                                   "reason": "FI_API_KEY/FI_SECRET_KEY not set",
                                                   "export_verified": False})
    _stack: list[str] = field(default_factory=list)

    @contextmanager
    def span(self, name: str, kind: str = "CHAIN", input: Any = None,
             attrs: dict | None = None) -> Iterator[SpanHandle]:
        sid = uuid.uuid4().hex[:16]
        rec = {"span_id": sid, "parent_id": self._stack[-1] if self._stack else None, "name": name,
               "kind": kind, "start_utc": utc_now_iso(), "input": _text(input) if input is not None else None,
               "attrs": dict(attrs or {}), "status": "ok"}
        t0 = time.perf_counter()
        otel_cm = None
        handle = SpanHandle(rec)
        if self._otel_tracer is not None:
            otel_cm = self._otel_tracer.start_as_current_span(name)
            otel_span = otel_cm.__enter__()
            otel_span.set_attribute("gen_ai.span.kind", kind)
            otel_span.set_attribute("session.id", self.session_id)
            if rec["input"] is not None:
                otel_span.set_attribute("input.value", rec["input"])
            for k, v in rec["attrs"].items():
                if isinstance(v, (str, int, float, bool)):
                    otel_span.set_attribute(k, v)
            handle.otel_span = otel_span
            ctx = otel_span.get_span_context() if hasattr(otel_span, "get_span_context") else None
            if ctx is not None and getattr(ctx, "trace_id", 0):
                # The OTel ids are what the Future AGI UI shows; record them so a human can look the trace up.
                rec["otel_trace_id"] = format(ctx.trace_id, "032x")
                rec["otel_span_id"] = format(ctx.span_id, "016x")
        self._stack.append(sid)
        try:
            yield handle
        except Exception as exc:
            rec["status"], rec["error"] = "error", f"{type(exc).__name__}: {exc}"[:500]
            if handle.otel_span is not None:
                from opentelemetry.trace import Status, StatusCode

                handle.otel_span.set_status(Status(StatusCode.ERROR, rec["error"]))
            raise
        finally:
            self._stack.pop()
            rec["duration_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            self.spans.append(rec)
            if otel_cm is not None:
                otel_cm.__exit__(None, None, None)

    def status(self) -> dict:
        return dict(self._status)

    def flush(self) -> bool | None:
        if self._provider is None:
            return None
        try:
            return bool(self._provider.force_flush())
        except Exception:  # noqa: BLE001
            return False

    def export(self) -> list[dict]:
        return list(self.spans)


def init_tracing(settings, project_name: str | None = None) -> Tracer:
    """Build a tracer. Future AGI export is enabled only with both keys present (never otherwise)."""
    tracer = Tracer()
    if not settings.fi_tracing_enabled:
        tracer._status = {"future_agi": "disabled", "reason": "FI_TRACING=false", "export_verified": False}
        return tracer
    if not settings.fi_credentials_present:
        return tracer
    try:
        import os

        from fi_instrumentation import register
        from fi_instrumentation.fi_types import ProjectType

        # fi_instrumentation reads credentials from the environment; set them for this process only.
        os.environ.setdefault("FI_API_KEY", settings.key("FI_API_KEY"))
        os.environ.setdefault("FI_SECRET_KEY", settings.key("FI_SECRET_KEY"))
        provider = register(project_name=project_name or settings.fi_project_name,
                            project_type=ProjectType.OBSERVE, verbose=False)
        tracer._provider = provider
        tracer._otel_tracer = provider.get_tracer("doomsdayai")
        tracer._status = {"future_agi": "configured", "project": project_name or settings.fi_project_name,
                          "reason": "register() succeeded; confirm spans in the Future AGI UI",
                          "export_verified": False}
    except Exception as exc:  # noqa: BLE001 - tracing must never break the pipeline
        tracer._status = {"future_agi": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:200]}",
                          "export_verified": False}
    return tracer


def verify_tracing(settings, project_name: str | None = None, init=None) -> dict:
    """One-shot tracing check for when FI keys arrive. Emits a tiny span tree and flushes it.

    Returns a report. ``export_verified`` stays False: the only proof that export works is seeing the spans
    (session id below) in the Future AGI UI, which a human must confirm.
    """
    init = init or init_tracing
    report: dict = {"checked_at_utc": utc_now_iso(), "fi_credentials_present": settings.fi_credentials_present,
                    "tracing_enabled": settings.fi_tracing_enabled, "export_verified": False}
    if not settings.fi_tracing_enabled:
        return report | {"result": "disabled", "detail": "FI_TRACING=false"}
    if not settings.fi_credentials_present:
        return report | {"result": "no_keys", "detail": "FI_API_KEY and FI_SECRET_KEY are not both set; "
                                                         "tracing is a no-op (local spans only)"}
    tracer = init(settings, project_name)
    st = tracer.status()
    report["status"] = st
    if st.get("future_agi") != "configured":
        return report | {"result": "register_failed", "detail": st.get("reason")}
    with tracer.span("verify_tracing.agent", kind="AGENT", input={"check": "doomsdayai verify-tracing"}):
        with tracer.span("verify_tracing.tool", kind="TOOL", attrs={"tool.name": "noop"}) as sp:
            sp.set_output({"ok": True})
        with tracer.span("verify_tracing.guardrail", kind="GUARDRAIL") as sp:
            sp.set_output({"passed": True})
    flushed = tracer.flush()
    return report | {"result": "flushed" if flushed else "flush_failed", "flush_result": flushed,
                     "session_id": tracer.session_id, "project": st.get("project"),
                     "spans_sent": [s["name"] for s in tracer.export()],
                     "next_step": (f"Open the Future AGI UI, project '{st.get('project')}', and look for session.id "
                                   f"{tracer.session_id} with 3 spans. Only after seeing them, record "
                                   "'tracing export verified' with the session id in research/experiment_log.md.")}
