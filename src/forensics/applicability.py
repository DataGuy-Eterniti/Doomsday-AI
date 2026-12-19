"""Sample-size and applicability validation for Benford's Law tests.

Benford's Law is only an appropriate reference distribution for data that are
(roughly) scale-invariant: positive, spanning several orders of magnitude,
right-skewed, not dominated by assigned or fixed values, and numerous enough
for the chosen test. This module turns those conditions into explicit,
machine-checkable criteria so that the engine never reports a Benford
"anomaly" on data where Benford's Law should not hold in the first place.

Thresholds and their sources
----------------------------
* Hard minimum n (``error``): derived from Cochran's rule that every expected
  cell count should be >= 5:  n_min = ceil(5 / min_d P(d)).
  first: 110, second: 59, first_two: 1146.
* Recommended n (``warning``): 1,000 for first/second-digit and 3,000 for the
  first-two-digits test. Project heuristic informed by Nigrini (2012), who
  notes MAD-based conformity ranges are unreliable for small samples.
* Orders of magnitude, ``log10(P99/P1)``: < 1 is an ``error`` (data cannot
  exhibit Benford behaviour); < 3 is a ``warning`` (Kossovsky 2014 recommends
  data span well over three orders of magnitude).
* Excluded non-positive / non-finite values > 10 % of input: ``warning``.
* Single most frequent value > 5 % of valid values: ``warning`` (Nigrini's
  number-duplication concern: assigned, fixed or threshold amounts).
* Not right-skewed (mean <= median): ``warning``.
* For two-digit tests, > 5 % round numbers, i.e. values with a single
  significant digit (5, 300, 0.02), which inflate second-digit 0: ``warning``.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

import numpy as np

from src.forensics.benford import TestName, digit_support, expected_proportions

Severity = Literal["error", "warning"]
Status = Literal["applicable", "applicable_with_warnings", "not_applicable"]


def cochran_min_n(test: TestName, min_expected: float = 5.0) -> int:
    return math.ceil(min_expected / float(expected_proportions(test).min()))


@dataclass(frozen=True)
class ApplicabilityConfig:
    recommended_n: dict[str, int] = field(
        default_factory=lambda: {"first": 1000, "second": 1000, "first_two": 3000}
    )
    min_orders_of_magnitude_error: float = 1.0
    min_orders_of_magnitude_warning: float = 3.0
    max_excluded_fraction: float = 0.10
    max_top_value_share: float = 0.05
    max_single_digit_share: float = 0.05


@dataclass
class Check:
    name: str
    passed: bool
    severity: Severity
    value: Any
    threshold: Any
    message: str

    def __post_init__(self) -> None:
        # Normalise numpy scalars to built-ins so reports are JSON-serialisable.
        self.passed = bool(self.passed)
        if isinstance(self.value, np.generic):
            self.value = self.value.item()

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class ApplicabilityReport:
    test: TestName
    status: Status
    n_input: int
    n_valid: int
    checks: list[Check]
    descriptive: dict[str, Any]

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "test": self.test,
            "status": self.status,
            "n_input": self.n_input,
            "n_valid": self.n_valid,
            "checks": [c.to_dict() for c in self.checks],
            "descriptive": self.descriptive,
        }


def _valid_array(values: Iterable[Any]) -> tuple[np.ndarray, int]:
    vals: list[float] = []
    n_input = 0
    for v in values:
        n_input += 1
        if v is None or isinstance(v, (bool, np.bool_)):
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f) and f > 0:
            vals.append(f)
    return np.asarray(vals, dtype=float), n_input


def assess_applicability(
    values: Iterable[Any],
    test: TestName = "first",
    config: ApplicabilityConfig | None = None,
) -> ApplicabilityReport:
    digit_support(test)  # validates test name
    cfg = config or ApplicabilityConfig()
    raw = list(values)
    arr, n_input = _valid_array(raw)
    n = int(arr.size)
    checks: list[Check] = []

    hard_min = cochran_min_n(test)
    checks.append(Check(
        "minimum_sample_size", n >= hard_min, "error", n, hard_min,
        f"n={n}; Cochran rule requires >= {hard_min} for every expected cell count >= 5",
    ))
    rec = cfg.recommended_n[test]
    checks.append(Check(
        "recommended_sample_size", n >= rec, "warning", n, rec,
        f"n={n}; >= {rec} recommended for stable MAD conformity assessment",
    ))

    excluded = n_input - n
    frac_excl = excluded / n_input if n_input else 1.0
    checks.append(Check(
        "excluded_values_fraction", frac_excl <= cfg.max_excluded_fraction, "warning",
        round(frac_excl, 6), cfg.max_excluded_fraction,
        f"{excluded} of {n_input} values were zero, negative, non-finite or non-numeric",
    ))

    descriptive: dict[str, Any] = {"n_excluded": excluded}
    if n == 0:
        checks.append(Check("orders_of_magnitude", False, "error", None,
                            cfg.min_orders_of_magnitude_error, "no valid values"))
        return ApplicabilityReport(test, "not_applicable", n_input, 0, checks, descriptive)

    p01, p50, p99 = np.percentile(arr, [1, 50, 99])
    mean = float(arr.mean())
    oom = float(math.log10(p99 / p01)) if p01 > 0 else float("inf")
    descriptive.update({
        "min": float(arr.min()), "p01": float(p01), "median": float(p50),
        "mean": mean, "p99": float(p99), "max": float(arr.max()),
        "orders_of_magnitude_p01_p99": round(oom, 4),
    })
    checks.append(Check(
        "orders_of_magnitude", oom >= cfg.min_orders_of_magnitude_error, "error",
        round(oom, 4), cfg.min_orders_of_magnitude_error,
        f"log10(P99/P1) = {oom:.2f}; data spanning < 1 order of magnitude cannot follow Benford",
    ))
    checks.append(Check(
        "orders_of_magnitude_recommended", oom >= cfg.min_orders_of_magnitude_warning,
        "warning", round(oom, 4), cfg.min_orders_of_magnitude_warning,
        f"log10(P99/P1) = {oom:.2f}; >= 3 orders of magnitude recommended",
    ))

    checks.append(Check(
        "right_skew", mean > p50, "warning", round(mean / p50, 6) if p50 else None, "> 1",
        "mean/median ratio; Benford-like data are typically strongly right-skewed",
    ))

    counts = Counter(arr.tolist())
    top = counts.most_common(5)
    top_share = top[0][1] / n
    descriptive["top_values"] = [
        {"value": v, "count": c, "share": round(c / n, 6)} for v, c in top
    ]
    checks.append(Check(
        "value_duplication", top_share <= cfg.max_top_value_share, "warning",
        round(top_share, 6), cfg.max_top_value_share,
        f"most frequent value {top[0][0]:g} accounts for {top_share:.1%} of values "
        "(fixed, assigned or threshold amounts distort digit frequencies)",
    ))

    if test in ("second", "first_two"):
        exps = np.floor(np.log10(arr))
        single = float(np.mean(np.isclose(arr / 10.0 ** exps, np.round(arr / 10.0 ** exps))))
        checks.append(Check(
            "round_number_share", single <= cfg.max_single_digit_share, "warning",
            round(single, 6), cfg.max_single_digit_share,
            "share of values with a single significant digit (e.g. 5, 300, 0.02); "
            "round numbers inflate second-digit 0",
        ))

    if any(not c.passed and c.severity == "error" for c in checks):
        status: Status = "not_applicable"
    elif any(not c.passed for c in checks):
        status = "applicable_with_warnings"
    else:
        status = "applicable"
    return ApplicabilityReport(test, status, n_input, n, checks, descriptive)
