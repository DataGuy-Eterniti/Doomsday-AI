"""LLM providers behind one small interface.

* :class:`OpenAICompatibleProvider` - Groq and Gemini through their documented
  OpenAI-compatible ``/chat/completions`` endpoints (plain HTTPS via ``requests``;
  the session is injectable so tests never touch the network).
* :class:`EchoProvider` - offline; returns the last user message (smoke tests).
* :class:`ScriptedProvider` - offline; returns queued responses (deterministic agent tests,
  including deliberately hallucinating responses).

Cost guard: with ``ALLOW_PAID_INFERENCE=false`` only free-tier providers are permitted
and every provider enforces a hard per-process call budget.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import requests

from src.llm.settings import FREE_TIER_PROVIDERS, OFFLINE_PROVIDERS, PROVIDER_DEFAULTS, Settings


class LLMError(RuntimeError):
    pass


class PaidInferenceBlocked(LLMError):
    pass


class LLMBudgetExceeded(LLMError):
    pass


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    latency_ms: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    def json(self) -> Any:
        """Parse the response as JSON, tolerating a fenced ```json block."""
        t = self.text.strip()
        if t.startswith("```"):
            t = t.split("\n", 1)[1] if "\n" in t else t
            t = t.rsplit("```", 1)[0]
        return json.loads(t)


@dataclass
class _Budgeted:
    max_calls: int = 40
    calls_made: int = 0

    def _spend(self) -> None:
        if self.calls_made >= self.max_calls:
            raise LLMBudgetExceeded(f"LLM call budget of {self.max_calls} exhausted")
        self.calls_made += 1


@dataclass
class EchoProvider(_Budgeted):
    name: str = "echo"
    model: str = "echo"

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> LLMResponse:
        self._spend()
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        return LLMResponse(text=last, model=self.model, provider=self.name, latency_ms=0.0)


@dataclass
class ScriptedProvider(_Budgeted):
    """Returns queued responses in order; records every prompt it receives."""

    responses: list[str | dict] = field(default_factory=list)
    name: str = "scripted"
    model: str = "scripted"
    prompts: list[list[dict]] = field(default_factory=list)

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> LLMResponse:
        self._spend()
        self.prompts.append(messages)
        if not self.responses:
            raise LLMError("scripted provider has no responses left")
        r = self.responses.pop(0)
        text = json.dumps(r) if isinstance(r, dict) else r
        return LLMResponse(text=text, model=self.model, provider=self.name, latency_ms=0.0)


@dataclass
class OpenAICompatibleProvider(_Budgeted):
    name: str = "groq"
    base_url: str = PROVIDER_DEFAULTS["groq"]["base_url"]
    model: str = PROVIDER_DEFAULTS["groq"]["model"]
    api_key: str = field(default="", repr=False)
    max_tokens: int = 1800
    timeout_s: float = 60.0
    max_retries: int = 2
    session: requests.Session | None = None
    sleep: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if not self.base_url.startswith("https://"):
            raise ValueError("provider base_url must be https")
        if not self.api_key:
            raise LLMError(f"no API key configured for provider {self.name!r}")
        self.session = self.session or requests.Session()

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> LLMResponse:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0,
                                "max_tokens": self.max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        url = self.base_url.rstrip("/") + "/chat/completions"
        for attempt in range(self.max_retries + 1):
            self._spend()
            t0 = time.monotonic()
            try:
                resp = self.session.post(url, json=body, timeout=self.timeout_s,
                                         headers={"Authorization": f"Bearer {self.api_key}"})
            except requests.RequestException as exc:
                if attempt < self.max_retries:
                    self.sleep(2.0 * 2 ** attempt)
                    continue
                raise LLMError(f"{self.name} request failed: {type(exc).__name__}") from exc
            latency = (time.monotonic() - t0) * 1000
            if resp.status_code == 200:
                data = resp.json()
                usage = data.get("usage") or {}
                return LLMResponse(
                    text=data["choices"][0]["message"]["content"] or "",
                    model=data.get("model", self.model), provider=self.name, latency_ms=latency,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                )
            if resp.status_code in (429, 500, 502, 503) and attempt < self.max_retries:
                retry_after = resp.headers.get("retry-after", "")
                self.sleep(float(retry_after) if retry_after.replace(".", "", 1).isdigit()
                           else 2.0 * 2 ** attempt)
                continue
            # Never echo request headers (they contain the key); body text only, truncated.
            raise LLMError(f"{self.name} returned HTTP {resp.status_code}: {resp.text[:300]}")
        raise LLMError("unreachable")  # pragma: no cover


def get_provider(settings: Settings, **overrides: Any):
    """Return a provider for ``settings`` or ``None`` for the deterministic (no-LLM) planner."""
    name = settings.resolved_provider()
    if name == "offline":
        return None
    if name == "echo":
        return EchoProvider(max_calls=settings.llm_max_calls)
    if name not in FREE_TIER_PROVIDERS and not settings.allow_paid_inference:
        raise PaidInferenceBlocked(
            f"provider {name!r} is not a free-tier provider and ALLOW_PAID_INFERENCE=false"
        )
    if name not in PROVIDER_DEFAULTS:
        raise LLMError(f"unknown provider {name!r}; known: {sorted(PROVIDER_DEFAULTS) + sorted(OFFLINE_PROVIDERS)}")
    d = PROVIDER_DEFAULTS[name]
    return OpenAICompatibleProvider(
        name=name, base_url=d["base_url"], model=settings.llm_model or d["model"],
        api_key=settings.key(d["key_env"]) or "", max_tokens=settings.llm_max_tokens,
        timeout_s=settings.llm_timeout_s, max_calls=settings.llm_max_calls, **overrides,
    )
