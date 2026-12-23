"""Tests for settings and LLM providers (no network: HTTP session is faked)."""

from __future__ import annotations

import json

import pytest

from src.llm import (
    EchoProvider,
    LLMBudgetExceeded,
    LLMError,
    OpenAICompatibleProvider,
    PaidInferenceBlocked,
    ScriptedProvider,
    get_provider,
    load_settings,
)

SECRET = "gsk_test_SECRET_value_123456"


def settings(**env):
    return load_settings(env_file=None, environ=env)


def test_defaults_are_safe_and_offline():
    s = settings()
    assert s.allow_paid_inference is False
    assert s.resolved_provider() == "offline"
    assert get_provider(s) is None  # deterministic planner


def test_env_file_parsed_and_env_overrides(tmp_path):
    f = tmp_path / ".env"
    f.write_text(f"GROQ_API_KEY={SECRET}\nLLM_MAX_CALLS=5\nALLOW_PAID_INFERENCE=false\n")
    s = load_settings(env_file=f, environ={"LLM_MAX_CALLS": "7"})
    assert s.resolved_provider() == "groq"
    assert s.llm_max_calls == 7


def test_secrets_never_in_repr_or_summary():
    s = settings(GROQ_API_KEY=SECRET, FI_API_KEY="fi_SECRET_1", FI_SECRET_KEY="fi_SECRET_2")
    for text in (repr(s), json.dumps(s.public_summary())):
        assert SECRET not in text and "fi_SECRET" not in text
    assert s.public_summary()["keys_present"] == ["FI_API_KEY", "FI_SECRET_KEY", "GROQ_API_KEY"]
    assert s.fi_credentials_present


def test_auto_prefers_groq_then_gemini():
    assert settings(GEMINI_API_KEY="g").resolved_provider() == "gemini"
    assert settings(GEMINI_API_KEY="g", GROQ_API_KEY="q").resolved_provider() == "groq"


def test_paid_provider_blocked_unless_allowed():
    with pytest.raises(PaidInferenceBlocked):
        get_provider(settings(LLM_PROVIDER="openai", OPENAI_API_KEY="k"))


def test_missing_key_is_an_error():
    with pytest.raises(LLMError):
        get_provider(settings(LLM_PROVIDER="groq"))


class FakeResp:
    def __init__(self, status, payload=None, headers=None, text=""):
        self.status_code, self._payload, self.headers, self.text = status, payload, headers or {}, text

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.script.pop(0)


def _ok(content="{\"a\": 1}"):
    return FakeResp(200, {"model": "m", "choices": [{"message": {"content": content}}],
                          "usage": {"prompt_tokens": 10, "completion_tokens": 3}})


def test_openai_compatible_request_shape_and_parse():
    sess = FakeSession([_ok()])
    p = get_provider(settings(GROQ_API_KEY=SECRET), session=sess)
    r = p.complete([{"role": "user", "content": "hi"}], json_mode=True)
    call = sess.calls[0]
    assert call["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert call["json"]["temperature"] == 0
    assert call["json"]["response_format"] == {"type": "json_object"}
    assert call["headers"]["Authorization"] == f"Bearer {SECRET}"
    assert r.json() == {"a": 1} and r.prompt_tokens == 10


def test_gemini_endpoint():
    sess = FakeSession([_ok()])
    p = get_provider(settings(GEMINI_API_KEY="g"), session=sess)
    p.complete([{"role": "user", "content": "x"}])
    assert sess.calls[0]["url"].startswith("https://generativelanguage.googleapis.com/")


def test_retry_on_429_then_success_and_budget_counts_attempts():
    sess = FakeSession([FakeResp(429, headers={"retry-after": "0"}), _ok()])
    p = OpenAICompatibleProvider(api_key="k", session=sess, sleep=lambda s: None, max_calls=5)
    p.complete([{"role": "user", "content": "x"}])
    assert p.calls_made == 2


def test_error_message_does_not_leak_key():
    sess = FakeSession([FakeResp(401, text="invalid api key")])
    p = OpenAICompatibleProvider(api_key=SECRET, session=sess)
    with pytest.raises(LLMError) as ei:
        p.complete([{"role": "user", "content": "x"}])
    assert SECRET not in str(ei.value)


def test_budget_is_hard_limit():
    p = EchoProvider(max_calls=1)
    assert p.complete([{"role": "user", "content": "ping"}]).text == "ping"
    with pytest.raises(LLMBudgetExceeded):
        p.complete([{"role": "user", "content": "ping"}])


def test_scripted_provider_and_fenced_json():
    p = ScriptedProvider(responses=["```json\n{\"x\": 2}\n```", {"y": 3}])
    assert p.complete([{"role": "user", "content": "a"}]).json() == {"x": 2}
    assert p.complete([{"role": "user", "content": "b"}]).json() == {"y": 3}
    with pytest.raises(LLMError):
        p.complete([{"role": "user", "content": "c"}])


def test_http_base_url_rejected():
    with pytest.raises(ValueError):
        OpenAICompatibleProvider(api_key="k", base_url="http://api.groq.com/openai/v1")


def test_reply_json_tolerates_trailing_and_leading_text():
    from src.llm.providers import LLMResponse
    base = '{"action": {"tool": "get_signals", "args": {"block_hash": "00ab"}}}'
    for text in (base + "},", "Let me try:" + base, "```json\n" + base + "\n```"):
        assert LLMResponse(text=text, model="m", provider="p", latency_ms=0).json()["action"]["tool"] == "get_signals"
    with pytest.raises(ValueError):
        LLMResponse(text="no json here", model="m", provider="p", latency_ms=0).json()


def test_reply_json_repairs_missing_closing_braces():
    from src.llm.providers import LLMResponse
    text = '{"thought": "t", "action": {"tool": "fetch_block", "args": {"block": "00ab"}}'
    assert LLMResponse(text=text, model="m", provider="p", latency_ms=0).json()["action"]["args"]["block"] == "00ab"
