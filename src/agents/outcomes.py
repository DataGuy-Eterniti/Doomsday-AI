"""Separate how an investigation ran (path) from what it concluded (outcome), and classify failures.

E015 counted a case produced by the deterministic fallback as a final pass of the LLM arm. Here the
execution path and the outcome are separate fields, so a fallback is never an LLM success. The failure
classes are read from the recorded planner log only; nothing is inferred from the note text.

No outcome is a finding of wrongdoing: a verified finding means every claim matched source evidence and
the case goes to a named analyst.
"""
from __future__ import annotations

from datetime import datetime

PATHS = ("llm", "llm_template_narrative", "deterministic_fallback", "deterministic")
OUTCOMES = (
    "verified_finding",            # alert or screening hit; note verified; sent to an analyst
    "needs_further_investigation",  # note failed verification; flagged items remain for the analyst
    "insufficient_evidence",       # agent abstained on an alert it could not support
    "correct_abstention",          # agent abstained on a signal that is not an alert
    "no_anomaly",                  # NORMAL signal, no action suggested
    "execution_failure",           # no usable note at all
)
FAILURE_CLASSES = (
    "provider_timeout",            # a completion request hung until the client deadline
    "provider_error",              # other provider failure (HTTP status, connection)
    "invalid_structured_output",   # a reply could not be used as a protocol object
    "invented_identifier",         # a tool was called with an identifier that was never observed
    "tool_misuse",                 # wrong kind of argument (e.g. block hash given to screen_address)
    "step_limit",                  # the planner reached its step limit without a usable note
    "tool_budget_exhausted",       # a tool call was refused by the per-case tool budget
    "verification_rejected",       # the first verification failed (claims or narrative flags)
    "revision_failed",             # the revision call failed
    "missed_abstention",           # non-alert signal, but the case did not abstain
    # Added for E019 from log kinds that E018 did not write, so E017/E018 classifications are unchanged.
    "revision_unusable",           # a revision reply had no usable case note
    "revision_rejected",           # the revision requests ended with a note that still failed verification
)
ALERTS = {"ALERT", "SCREENING_HIT"}


def execution_path(planner: str) -> str:
    if "[fallback after LLM failure]" in planner:
        return "deterministic_fallback"
    if planner.startswith("llm:"):
        return "llm_template_narrative" if "LLM did not finish its note" in planner else "llm"
    return "deterministic"


def outcome(signal_status: str, note: dict, report: dict) -> str:
    """Outcome as frozen for E017/E018. Kept unchanged so those results stay reproducible.

    Known flaw (found after the E018 live run): a non-alert case is classed without checking verification,
    so a NORMAL control whose narrative failed verification still counts as no_anomaly. New runs use
    ``classify_outcome`` (definition v2) instead.
    """
    if not note:
        return "execution_failure"
    abstained = bool(note.get("insufficient_evidence")) or note.get("recommended_action") == "insufficient_evidence"
    if signal_status not in ALERTS:
        if abstained:
            return "correct_abstention"
        return "no_anomaly" if note.get("recommended_action") == "no_action_suggested" else "needs_further_investigation"
    if abstained:
        return "insufficient_evidence"
    return "verified_finding" if report.get("passed") else "needs_further_investigation"


# ----------------------------------------------------------- definition v2 (E019 onwards)
OUTCOME_DEFINITION = "v2"
OUTCOMES_V2 = (
    "verified_finding",       # alert or screening hit; decision analyst_review; note passed verification
    "correct_abstention",     # INSUFFICIENT_EVIDENCE signal; agent abstained; note passed verification
    "no_anomaly",             # NORMAL signal; no action suggested (or abstained); note passed verification
    "insufficient_evidence",  # alert, but the agent abstained; the abstaining note passed verification
    "missed_abstention",      # non-alert signal, but the note recommends review; verification passed
    "verification_failure",   # a usable note whose claims or narrative failed verification
    "execution_failure",      # no usable note at all
)
SUCCESSFUL_ABSTENTIONS = ("correct_abstention", "no_anomaly")
GOOD_OUTCOMES_V2 = ("verified_finding",) + SUCCESSFUL_ABSTENTIONS


def _abstained(note: dict) -> bool:
    return bool(note.get("insufficient_evidence")) or note.get("recommended_action") == "insufficient_evidence"


def classify_outcome(signal_status: str, note: dict, report: dict) -> str:
    """Outcome definition v2: every outcome that counts as a success also requires passed verification.

    Separates successful abstention, verification failure, insufficient evidence and execution failure.
    An abstention is judged by the same verifier as a finding: a NORMAL control whose narrative carries a
    speculative or unsupported sentence is a verification failure, not a successful abstention.
    """
    if not note or not report:
        return "execution_failure"
    if not report.get("passed"):
        return "verification_failure"
    abstained = _abstained(note)
    if signal_status in ALERTS:
        return "insufficient_evidence" if abstained else "verified_finding"
    if signal_status == "NORMAL":
        return "no_anomaly" if abstained or note.get("recommended_action") == "no_action_suggested" \
            else "missed_abstention"
    return "correct_abstention" if abstained else "missed_abstention"


def llm_success(path: str, outcome_v2: str) -> bool:
    """An LLM success needs the LLM path (no fallback, no template narrative) and a v2 good outcome."""
    return path == "llm" and outcome_v2 in GOOD_OUTCOMES_V2


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _gap_before(log: list[dict], index: int) -> float | None:
    prior = [e for e in log[:index] if e.get("at")]
    if not prior or not log[index].get("at"):
        return None
    return (_ts(log[index]["at"]) - _ts(prior[-1]["at"])).total_seconds()


def failure_classes(planner_log: list[dict], tool_calls: list[dict], signal_status: str, note: dict,
                    timeout_s: float = 60.0) -> list[dict]:
    """Return [{"class", "evidence"}] for one investigation, each backed by a log entry."""
    found: list[dict] = []

    def add(cls: str, evidence: str) -> None:
        found.append({"class": cls, "evidence": evidence})

    for i, e in enumerate(planner_log):
        kind = e.get("kind")
        if kind in ("fallback", "revision_failed"):
            detail = str(e.get("detail") or e.get("reason") or "")
            gap = _gap_before(planner_log, i)
            if "deadline exceeded" in detail or "Timeout" in detail or (gap is not None and gap >= timeout_s - 1):
                add("provider_timeout", f"{kind} {gap:.0f} s after the previous log entry: {detail[:100]}"
                    if gap is not None else f"{kind}: {detail[:100]}")
            else:
                add("provider_error", f"{kind}: {detail[:100]}")
            if kind == "revision_failed":
                add("revision_failed", f"revision call failed: {detail[:100]}")
        elif kind == "llm_reply" and e.get("tool") == "__invalid__":
            add("invalid_structured_output", f"reply {e.get('call')}: {str(e.get('thought'))[:60]}")
        elif kind == "narrative_source" and e.get("source") == "template":
            add("step_limit", "the LLM did not produce a usable case note; template narrative used")
        elif kind == "verification" and not e.get("passed") and not any(f["class"] == "verification_rejected"
                                                                        for f in found):
            add("verification_rejected", f"first verification failed: flags {e.get('flags')}")
        elif kind == "revision_unusable":
            add("revision_unusable", f"revision request {e.get('request')}: {e.get('reason')}")
        elif kind == "revision_outcome" and not e.get("passed"):
            add("revision_rejected", f"after {e.get('requests')} revision request(s) the note still failed verification")
    for t in tool_calls:
        err = str(t.get("error") or "")
        if not err:
            continue
        if "budget" in err and "exhausted" in err:
            add("tool_budget_exhausted", f"step {t.get('step')} {t.get('tool')}: {err[:80]}")
        elif "not found at source" in err or "does not appear in the signal" in err:
            add("invented_identifier", f"step {t.get('step')} {t.get('tool')}({t.get('args')}): {err[:80]}")
        elif "invalid or non-canonical" in err or "needs a Bitcoin address" in err:
            add("tool_misuse", f"step {t.get('step')} {t.get('tool')}({t.get('args')}): {err[:80]}")
    abstained = bool(note.get("insufficient_evidence")) or note.get("recommended_action") == "insufficient_evidence"
    if signal_status == "INSUFFICIENT_EVIDENCE" and not abstained:
        add("missed_abstention", f"signal status {signal_status}; recommended_action {note.get('recommended_action')}")
    return found
