"""Transaction-reference correctness evaluation.

Two scorers are provided and compared in experiment E001:

* :func:`futureagi_equals` - Future AGI ``agent-learning-kit`` local metric
  ``equals`` (``fi.evals.evaluate``), run fully offline on the local engine.
  NOTE: it is **case-insensitive by default** and does not trim whitespace;
  pass ``case_sensitive=True`` for byte-exact comparison.
* :func:`canonical_txid_match` - project scorer that validates both values as
  Bitcoin txids (64 hex chars), canonicalises (trim + lower-case) and compares.
  Malformed references score 0 with an explicit reason instead of silently
  matching.

Hex txids are case-insensitive by definition, so for *txids* the Future AGI
default is semantically correct. For case-sensitive identifiers (e.g. Base58
addresses, payment references) the default would produce false matches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class MatchResult:
    scorer: str
    score: float | None
    passed: bool | None
    reason: str
    status: str
    latency_ms: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def futureagi_equals(output: str, expected: str, *, case_sensitive: bool = False) -> MatchResult:
    """Score with Future AGI's local ``equals`` metric (no network, no API key)."""
    from fi.evals import evaluate

    res = evaluate(
        "equals",
        engine="local",
        output=output,
        expected_output=expected,
        config={"case_sensitive": case_sensitive},
    )
    return MatchResult(
        scorer=f"futureagi.equals(case_sensitive={case_sensitive})",
        score=res.score,
        passed=res.passed,
        reason=res.reason or (res.error or ""),
        status=res.status,
        latency_ms=res.latency_ms,
    )


def canonical_txid_match(output: str, expected: str) -> MatchResult:
    name = "doomsdayai.canonical_txid_match"
    if not isinstance(output, str) or not isinstance(expected, str):
        return MatchResult(name, 0.0, False, "non-string input", "completed")
    o, e = output.strip().lower(), expected.strip().lower()
    if not _HEX64.match(e):
        return MatchResult(name, None, None, "expected value is not a valid txid", "failed")
    if not _HEX64.match(o):
        return MatchResult(name, 0.0, False, "output is not a valid 64-hex txid", "completed")
    ok = o == e
    return MatchResult(name, 1.0 if ok else 0.0, ok,
                       "canonical txids match" if ok else "txids differ", "completed")
