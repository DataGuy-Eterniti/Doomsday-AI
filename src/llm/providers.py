"""LLM providers behind one small interface.

* :class:`OpenAICompatibleProvider` - Groq, Gemini and NVIDIA through their documented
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

from src.llm.settings import FREE_TIER_PROVIDERS, NVIDIA_ALLOWED_MODELS, NVIDIA_BASE_URL, NVIDIA_MODEL, OFFLINE_PROVIDERS, PROVIDER_DEFAULTS, Settings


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
        """Parse the response as JSON, tolerating a fenced ```json block, leading prose and trailing junk.

        Small models often append characters after a complete object (seen live: an extra ``}``).
        The first complete JSON object is used; everything after it is ignored.
        """
        t = self.text.strip()
        if t.startswith("```"):
            t = t.split("\n", 1)[1] if "\n" in t else t
            t = t.rsplit("```", 1)[0]
        try:
            return json.loads(t)
        except json.JSONDecodeError:
            start = t.find("{")
            if start < 0:
                raise
            body = t[start:]
            for missing in range(4):  # seen live: replies missing their final closing brace(s)
                try:
                    obj, _ = json.JSONDecoder().raw_decode(body + "}" * missing)
                    return obj
                except json.JSONDecodeError:
                    continue
            raise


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
    # timeout_s bounds the whole completion (all attempts); attempt_timeout_s bounds one HTTP attempt.
    # E015: with both equal to 60 s, one hung request used the whole budget and the retry never ran
    # (five provider failures, each exactly 60 s after the previous reply). Successful E015 replies
    # took at most 48.2 s, so one attempt gets 50 s and a hung attempt still leaves room to retry.
    timeout_s: float = 110.0
    attempt_timeout_s: float = 50.0
    max_retries: int = 2
    session: requests.Session | None = None
    sleep: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if not self.base_url.startswith("https://"):
            raise ValueError("provider base_url must be https")
        if not self.api_key:
            raise LLMError(f"no API key configured for provider {self.name!r}")
        if self.name == "nvidia":
            if self.base_url != NVIDIA_BASE_URL or self.model not in NVIDIA_ALLOWED_MODELS:
                raise PaidInferenceBlocked("NVIDIA endpoint/model not allowlisted")
            if (not self.api_key.startswith("nvapi-") or len(self.api_key) < 20
                    or any(char.isspace() for char in self.api_key)):
                raise LLMError("NVIDIA API key appears incomplete or malformed")
        self.session = self.session or requests.Session()

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> LLMResponse:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0,
                                "max_tokens": self.max_tokens}
        if self.name == "nvidia":
            # Text only: no remote image fetching. Match the documented NIM request shape.
            if any(not isinstance(m.get("content"), str) for m in messages):
                raise LLMError("NVIDIA adapter accepts text messages only")
            body["messages"] = [
                {"role": m["role"], "content": ([{"type": "text", "text": m["content"]}]
                                               if m["role"] == "user" else m["content"])}
                for m in messages
            ]
            body["stream"] = False
            body["reasoning_effort"] = "low"
            body["seed"] = 0
            body.pop("temperature")
            # This model-specific API reference does not list response_format.
            # The investigator already requests JSON and validates it locally.
            if "nemotron" in self.model:
                # Reasoning models can spend the whole budget thinking and return empty content
                # (observed in E010-20261223T205040Z). The planner needs direct JSON answers.
                body["chat_template_kwargs"] = {"enable_thinking": False}
        elif json_mode:
            body["response_format"] = {"type": "json_object"}
        url = self.base_url.rstrip("/") + "/chat/completions"
        deadline = time.monotonic() + self.timeout_s
        last_failure = ""
        for attempt in range(self.max_retries + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LLMError(f"Provider completion deadline exceeded after {attempt} attempt(s)"
                               + (f"; last failure: {last_failure}" if last_failure else ""))
            self._spend()
            t0 = time.monotonic()
            try:
                options = {"allow_redirects": False} if self.name == "nvidia" else {}
                resp = self.session.post(url, json=body, timeout=min(self.attempt_timeout_s, self.timeout_s, remaining),
                                         headers={"Authorization": f"Bearer {self.api_key}"}, **options)
            except requests.RequestException as exc:
                last_failure = type(exc).__name__
                if attempt < self.max_retries:
                    self.sleep(min(2.0 * 2 ** attempt, max(0, deadline - time.monotonic())))
                    continue
                raise LLMError(f"{self.name} request failed after {attempt + 1} attempt(s): "
                               f"{type(exc).__name__}") from exc
            latency = (time.monotonic() - t0) * 1000
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    usage = data.get("usage") or {}
                    if not isinstance(content, str) or not content.strip() or not isinstance(usage, dict):
                        raise ValueError("unusable completion")
                    if data["choices"][0].get("finish_reason") in {"length", "content_filter"}:
                        raise ValueError("incomplete completion")
                except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                    raise LLMError(f"{self.name} returned an unusable completion") from None
                return LLMResponse(
                    text=content,
                    model=data.get("model", self.model), provider=self.name, latency_ms=latency,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                )
            last_failure = f"HTTP {resp.status_code}"
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                retry_after = resp.headers.get("retry-after", "")
                delay = min(10.0, float(retry_after)) if retry_after.replace(".", "", 1).isdigit() else min(10.0, 2.0 * 2 ** attempt)
                self.sleep(min(delay, max(0, deadline - time.monotonic())))
                continue
            # Never echo request headers (they contain the key); body text only, truncated.
            raise LLMError(f"{self.name} returned HTTP {resp.status_code}")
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
    if name == "nvidia":
        if settings.allow_paid_inference or not settings.nvidia_free_endpoint_confirmed:
            raise PaidInferenceBlocked(
                "NVIDIA requires a confirmed free endpoint and ALLOW_PAID_INFERENCE=false"
            )
        if settings.llm_model is not None and settings.llm_model not in NVIDIA_ALLOWED_MODELS:
            raise PaidInferenceBlocked("NVIDIA model not allowlisted")
        if not 1 <= settings.llm_max_calls <= 12 or not 1 <= settings.llm_max_tokens <= 4096:
            raise LLMError("NVIDIA requires LLM_MAX_CALLS=1..12 and LLM_MAX_TOKENS=1..4096")
        if set(overrides) - {"session", "sleep", "max_retries"}:
            raise LLMError("Unsupported NVIDIA provider override")
    return OpenAICompatibleProvider(
        name=name, base_url=d["base_url"], model=settings.llm_model or d["model"],
        api_key=settings.key(d["key_env"]) or "", max_tokens=settings.llm_max_tokens,
        timeout_s=settings.llm_timeout_s, max_calls=settings.llm_max_calls, **overrides,
    )
