"""Runtime settings loaded from environment variables and an optional ``.env`` file.

Secrets are held only in memory. ``Settings.__repr__`` and ``public_summary()``
never include key material, so settings can be logged or saved into evidence.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from src.provenance import REPO_ROOT

# Providers with a documented free tier. We cannot verify whether billing is enabled on the
# user's own key, so ALLOW_PAID_INFERENCE=false additionally caps calls per process.
FREE_TIER_PROVIDERS = frozenset({"groq", "gemini", "nvidia"})
OFFLINE_PROVIDERS = frozenset({"offline", "echo"})

# Default is the fast model: kimi-k3.1-pro timed out (>120 s) on the free queue on 2026-12-23.
NVIDIA_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
NVIDIA_ALLOWED_MODELS = frozenset({NVIDIA_MODEL, "moonshotai/kimi-k3.1-pro"})
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

PROVIDER_DEFAULTS = {
    "nvidia": {"base_url": NVIDIA_BASE_URL, "model": NVIDIA_MODEL, "key_env": "NVIDIA_API_KEY"},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile",
             "key_env": "GROQ_API_KEY"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model": "gemini-2.5-flash", "key_env": "GEMINI_API_KEY"},
}


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "auto"
    llm_model: str | None = None
    allow_paid_inference: bool = False
    llm_max_calls: int = 40
    llm_max_tokens: int = 1800
    llm_timeout_s: float = 110.0
    _keys: dict[str, str] = field(default_factory=dict, repr=False)
    fi_tracing_enabled: bool = True
    fi_project_name: str = "doomsdayai"
    nvidia_free_endpoint_confirmed: bool = False

    def key(self, env_name: str) -> str | None:
        return self._keys.get(env_name) or None

    @property
    def fi_credentials_present(self) -> bool:
        return bool(self.key("FI_API_KEY") and self.key("FI_SECRET_KEY"))

    def resolved_provider(self) -> str:
        """Choose a backend: explicit choice, else the first free-tier provider with a key, else offline."""
        p = self.llm_provider.lower()
        if p != "auto":
            return p
        for name in ("groq", "gemini"):
            if self.key(PROVIDER_DEFAULTS[name]["key_env"]):
                return name
        return "offline"

    def public_summary(self) -> dict:
        return {
            "llm_provider": self.resolved_provider(),
            "llm_model": self.llm_model or PROVIDER_DEFAULTS.get(self.resolved_provider(), {}).get("model"),
            "allow_paid_inference": self.allow_paid_inference,
            "nvidia_free_endpoint_confirmed": self.nvidia_free_endpoint_confirmed,
            "llm_max_calls": self.llm_max_calls,
            "keys_present": sorted(k for k, v in self._keys.items() if v),
            "fi_credentials_present": self.fi_credentials_present,
        }


_REPO_ENV = object()  # sentinel: read the repository .env


def load_settings(env_file: Path | None | object = _REPO_ENV, environ: dict | None = None) -> Settings:
    """Read settings from ``environ`` (default ``os.environ``) layered over ``.env``.

    Real environment variables win over the file. The file is parsed with python-dotenv
    without mutating ``os.environ``.
    """
    values: dict[str, str] = {}
    path = REPO_ROOT / ".env" if env_file is _REPO_ENV else env_file  # None = no file (tests)
    if path and Path(path).exists():
        from dotenv import dotenv_values

        values.update({k: v for k, v in dotenv_values(path).items() if v is not None})
    values.update(environ if environ is not None else os.environ)

    key_names = ("NVIDIA_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "FI_API_KEY", "FI_SECRET_KEY")
    return Settings(
        llm_provider=values.get("LLM_PROVIDER", "auto") or "auto",
        llm_model=values.get("LLM_MODEL") or None,
        allow_paid_inference=_truthy(values.get("ALLOW_PAID_INFERENCE")),
        llm_max_calls=int(values.get("LLM_MAX_CALLS", 40)),
        llm_max_tokens=int(values.get("LLM_MAX_TOKENS", 1800)),
        llm_timeout_s=float(values.get("LLM_TIMEOUT_S", 110)),
        _keys={k: values.get(k, "") for k in key_names},
        fi_tracing_enabled=not values.get("FI_TRACING") or _truthy(values.get("FI_TRACING")),
        fi_project_name=values.get("FI_PROJECT_NAME", "doomsdayai") or "doomsdayai",
        nvidia_free_endpoint_confirmed=_truthy(values.get("NVIDIA_FREE_ENDPOINT_CONFIRMED")),
    )
