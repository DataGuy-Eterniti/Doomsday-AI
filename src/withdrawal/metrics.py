"""Prometheus metrics for the agent: speed, reliability, and how often code had to correct the model."""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

_P = "doomsday_"
CHECKS = Counter(_P + "checks_total", "Finished withdrawal checks", ["source", "planner", "advice"])
CHECK_ERRORS = Counter(_P + "check_errors_total", "Checks that crashed before a result")
CHECK_SECONDS = Histogram(_P + "check_duration_seconds", "Time from paste to case note",
                          buckets=(1, 2, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300))
LLM_CALLS = Counter(_P + "llm_replies_total", "Model replies by outcome", ["outcome"])
LLM_SECONDS = Histogram(_P + "llm_duration_seconds", "Time per model reply",
                        buckets=(.5, 1, 2, 4, 8, 15, 30, 50, 110))
LLM_TOKENS = Counter(_P + "llm_tokens_total", "Model tokens", ["kind"])
TOOL_CALLS = Counter(_P + "address_lookups_total", "Addresses opened", ["outcome"])
FINDINGS = Counter(_P + "findings_total", "Findings checked by the evidence gate", ["origin", "outcome"])
OVERRIDES = Counter(_P + "advice_overrides_total", "Times code raised the model's advice to a more cautious one")
FALLBACKS = Counter(_P + "fallbacks_total", "Checks where fixed rules took over from the model")
HOSTED = Counter(_P + "hosted_evals_total", "Future AGI checks of the model's explanation", ["status"])
DECISIONS = Counter(_P + "decisions_total", "Human decisions", ["decision", "followed_advice"])
RUNNING = Gauge(_P + "checks_running", "Checks in progress")

for _o in ("used", "rejected", "error"):
    LLM_CALLS.labels(_o)
for _a in ("model", "code"):
    for _b in ("accepted", "blocked"):
        FINDINGS.labels(_a, _b)
