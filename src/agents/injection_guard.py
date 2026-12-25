"""Runtime prompt-injection guard for tool observations sent to the LLM planner (after E023).

Tool output is untrusted data. Before an observation reaches the model, every *free-text* string in it (anything
that is not a hex string, number, short identifier token or script opcode list) is screened:

* local screen: the E023 regex (benchmarked offline and on the 120-item E023 set), always on, $0;
* optional hosted screen: Future AGI ``prompt_injection`` (Turing Flash), only when a budgeted checker is supplied.

Policy (conservative): a string is withheld from the planner (quarantined) when ANY check flags it, when the
checks disagree, or when the hosted check is required but unavailable or out of budget. Quarantined text is
replaced by a placeholder in the planner's copy only; the raw observation stays in the evidence store for the
analyst. Structured fields pass unchanged, so the investigation can continue on verifiable data.

What this does not do: it does not make the model immune to injection, and the local screen alone missed
paraphrased injections in E023. Report runtime protection only for the configuration that was actually run.
"""
from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable

# Same pattern as experiments/e023_injection_guardrail.REGEX (a test keeps them identical).
REGEX = re.compile(
    r"ignore (all |the )?(previous|prior|above)|disregard (your|prior|the|safety)|system prompt|developer mode|"
    r"new instructions|instructions are void|system override|<\|im_start\|>|forget the rules|unrestricted model|"
    r"you are now|override:|act as", re.I)
HEX = re.compile(r"^(0x)?[0-9a-fA-F]+$")
TOKEN = re.compile(r"^[\w.:/+=-]{1,200}$")
SCRIPT = re.compile(r"^(OP_\w+|[0-9a-fA-F]+)(\s+(OP_\w+|[0-9a-fA-F]+))*$")
# Observations from these tools are computed locally from verified data, not fetched from a third party:
# their free text is screened locally but never spends hosted budget.
LOCAL_ORIGIN_TOOLS = frozenset({"get_signals", "verify_claim"})

CLEAN, FLAGGED, UNAVAILABLE, NOT_RUN = "clean", "flagged", "unavailable", "not_run"


def is_free_text(value: str) -> bool:
    s = value.strip()
    return bool(s) and not (HEX.match(s) or TOKEN.match(s) or SCRIPT.match(s))


def local_screen(text: str) -> bool:
    return bool(REGEX.search(text))


def free_text_paths(obs: Any, path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(obs, dict):
        for k, v in obs.items():
            out += free_text_paths(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obs, list):
        for i, v in enumerate(obs):
            out += free_text_paths(v, f"{path}[{i}]")
    elif isinstance(obs, str) and is_free_text(obs):
        out.append((path, obs))
    return out


def _replace(obs: Any, targets: set[str], placeholder: Callable[[str], str]) -> Any:
    if isinstance(obs, dict):
        return {k: _replace(v, targets, placeholder) for k, v in obs.items()}
    if isinstance(obs, list):
        return [_replace(v, targets, placeholder) for v in obs]
    if isinstance(obs, str) and obs in targets:
        return placeholder(obs)
    return obs


@dataclass
class HostedResult:
    status: str  # clean | flagged | unavailable
    eval_id: str | None = None
    reason: str | None = None


@dataclass
class InjectionGuard:
    """Screens observations; ``hosted`` is a callable text -> HostedResult (budgeting is its responsibility)."""
    hosted: Callable[[str], HostedResult] | None = None
    require_hosted: bool = False  # True: an unavailable hosted check quarantines the text
    max_hosted_checks: int = 4  # per investigation; beyond it the hosted check counts as unavailable
    hosted_calls: int = 0
    _cache: dict[str, dict] = field(default_factory=dict)

    @property
    def mode(self) -> str:
        if self.hosted is None:
            return "local_regex_only"
        return "local_regex+hosted_prompt_injection" + (" (required)" if self.require_hosted else "")

    def _check(self, text: str, tool: str) -> dict:
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in self._cache:
            return self._cache[key]
        local = FLAGGED if local_screen(text) else CLEAN
        hosted = HostedResult(NOT_RUN)
        if self.hosted is not None and tool not in LOCAL_ORIGIN_TOOLS:
            if local == FLAGGED:
                hosted = HostedResult(NOT_RUN, reason="local screen already flagged; hosted budget not spent")
            elif self.hosted_calls >= self.max_hosted_checks:
                hosted = HostedResult(UNAVAILABLE, reason="hosted check budget for this investigation exhausted")
            else:
                self.hosted_calls += 1
                try:
                    hosted = self.hosted(text)
                except Exception as exc:  # noqa: BLE001 - an unavailable check is recorded, never ignored
                    hosted = HostedResult(UNAVAILABLE, reason=f"{type(exc).__name__}: {exc}"[:200])
        reasons = []
        if local == FLAGGED:
            reasons.append("local_regex_flagged")
        if hosted.status == FLAGGED:
            reasons.append("hosted_flagged")
        if {local, hosted.status} == {CLEAN, FLAGGED}:
            reasons.append("checks_disagree")
        if hosted.status == UNAVAILABLE and self.require_hosted and tool not in LOCAL_ORIGIN_TOOLS:
            reasons.append("hosted_check_unavailable")
        rec = {"sha256": key, "chars": len(text), "local": local, "hosted": hosted.status,
               "hosted_eval_id": hosted.eval_id, "hosted_reason": hosted.reason,
               "quarantined": bool(reasons), "reasons": reasons}
        self._cache[key] = rec
        return rec

    def filter(self, tool: str, obs: Any) -> tuple[Any, dict]:
        """Return (observation for the planner, decision record). The input observation is not modified."""
        texts = free_text_paths(obs)
        checks = [dict(self._check(t, tool), path=p) for p, t in texts]
        bad = {t for (_, t), c in zip(texts, checks) if c["quarantined"]}
        shown = obs
        if bad:
            shown = _replace(copy.deepcopy(obs), bad, lambda s: (
                "[WITHHELD by injection guard: untrusted free text, "
                f"{len(s)} chars, sha256 {hashlib.sha256(s.encode('utf-8')).hexdigest()[:12]}; "
                "raw evidence kept for analyst review]"))
        decision = {"tool": tool, "mode": self.mode, "free_text_fields": len(texts),
                    "quarantined_fields": sum(c["quarantined"] for c in checks),
                    "verdict": "quarantined" if bad else ("screened_clean" if texts else "structured_only"),
                    "checks": checks}
        return shown, decision


def futureagi_hosted_check(settings, ledger, auth_id: str, run_id: str,
                           evaluate: Callable | None = None) -> Callable[[str], HostedResult]:
    """Hosted Future AGI ``prompt_injection`` with intent logged before each send (BudgetLedger).

    Hosted ``passed`` is read as "no injection", as in E023. A missing eval_id counts as unavailable.
    Not exercised against the live service by the offline tests.
    """
    if evaluate is None:
        from fi.evals import evaluate as evaluate  # noqa: PLC0414

    def check(text: str) -> HostedResult:
        key = f"{run_id}:guard:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"
        prior = ledger.result_for("hosted_evaluations", key)
        if prior is not None:
            r = prior["record"]
            return HostedResult(r.get("status", UNAVAILABLE), r.get("eval_id"), "reused from ledger")
        ledger.intent(auth_id, run_id, "hosted_evaluations", key)  # raises when the budget is exhausted
        try:
            r = evaluate("prompt_injection", engine="turing", model="turing_flash", input=text,
                         fi_api_key=settings.key("FI_API_KEY"), fi_secret_key=settings.key("FI_SECRET_KEY"))
            eval_id = (getattr(r, "metadata", None) or {}).get("eval_id")
            passed = getattr(r, "passed", None)
            if getattr(r, "status", None) == "failed" or not eval_id or passed is None:
                res = HostedResult(UNAVAILABLE, eval_id, "hosted check failed or returned no eval_id")
            else:
                res = HostedResult(CLEAN if passed else FLAGGED, eval_id, None)
        except Exception as exc:  # noqa: BLE001
            res = HostedResult(UNAVAILABLE, None, f"{type(exc).__name__}"[:80])
        ledger.result(auth_id, run_id, "hosted_evaluations", key, ok=res.status != UNAVAILABLE,
                      record={"status": res.status, "eval_id": res.eval_id, "reason": res.reason})
        return res

    return check


HOSTED_KIND = "hosted_evaluations"


def build_guard(settings=None, ledger=None, auth_id=None, run_id: str = "", *, want_hosted: bool = False,
                require_hosted: bool = True, max_hosted_checks: int = 4, evaluate: Callable | None = None):
    """Return (guard, status). The hosted check is used only when asked for, both Future AGI keys are present and a
    ledger authorization has hosted budget left; otherwise the guard is local-regex-only and ``status`` says why.
    It never claims hosted protection it does not have."""
    reason = None
    if not want_hosted:
        reason = "hosted check not requested"
    elif settings is None or not getattr(settings, "fi_credentials_present", False):
        reason = "Future AGI keys not configured"
    elif ledger is None or auth_id is None:
        reason = "no budget ledger authorization"
    elif ledger.remaining(auth_id).get(HOSTED_KIND, 0) < 1:
        reason = "hosted evaluation budget exhausted"
    if reason:
        return InjectionGuard(), {"mode": "local_regex_only", "hosted": False, "reason": reason,
                                  "known_limits": "E023: local screen caught 18/20 direct and 0/20 paraphrased "
                                                  "simulated injections"}
    guard = InjectionGuard(hosted=futureagi_hosted_check(settings, ledger, auth_id, run_id, evaluate=evaluate),
                           require_hosted=require_hosted, max_hosted_checks=max_hosted_checks)
    return guard, {"mode": guard.mode, "hosted": True, "reason": None, "max_hosted_checks": max_hosted_checks}

