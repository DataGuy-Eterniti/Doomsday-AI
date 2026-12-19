"""Benford's Law statistical forensics.

Implements the first-digit, second-digit and first-two-digits tests with:

* exact expected proportions (Benford 1938; Hill 1995);
* Pearson chi-square goodness-of-fit with closed-form p-values;
* Mean Absolute Deviation (MAD) with Nigrini's conformity ranges
  (Nigrini, *Benford's Law*, Wiley 2012, Table 7.1);
* per-digit Z statistics with continuity correction (Nigrini 2012, eq. 7.1);
* sum of squared deviations (SSD; Kossovsky 2014) as a supplementary measure;
* an applicability assessment (see :mod:`src.forensics.applicability`).

**Interpretation rule (project-wide):** a Benford deviation is an *anomaly
indicator*, never proof of fraud. Many legitimate processes (fixed fees,
protocol dust limits, price points, assigned numbers) violate Benford's Law.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

import numpy as np

from src.forensics.stats import chi2_sf, normal_sf_two_sided

TestName = Literal["first", "second", "first_two"]
TESTS: tuple[TestName, ...] = ("first", "second", "first_two")

CAVEAT = (
    "Benford's Law deviations are statistical anomaly indicators, not proof of fraud. "
    "Legitimate structural effects (fixed amounts, thresholds, rounding, protocol "
    "limits) commonly cause nonconformity; findings require corroborating evidence."
)

# Nigrini (2012), Table 7.1: MAD conformity range upper bounds.
MAD_THRESHOLDS: dict[TestName, tuple[float, float, float]] = {
    "first": (0.006, 0.012, 0.015),
    "second": (0.008, 0.010, 0.012),
    "first_two": (0.0012, 0.0018, 0.0022),
}
# Below this n, MAD bands mislabel exactly-Benford samples (E003 calibration evidence).
SMALL_N_MAD_UNRELIABLE = 1000

MAD_LABELS = ("close_conformity", "acceptable_conformity", "marginally_acceptable", "nonconformity")


def digit_support(test: TestName) -> np.ndarray:
    if test == "first":
        return np.arange(1, 10)
    if test == "second":
        return np.arange(0, 10)
    if test == "first_two":
        return np.arange(10, 100)
    raise ValueError(f"unknown test {test!r}; expected one of {TESTS}")


def expected_proportions(test: TestName) -> np.ndarray:
    """Benford expected proportions aligned with :func:`digit_support`."""
    d = digit_support(test).astype(float)
    if test in ("first", "first_two"):
        return np.log10(1.0 + 1.0 / d)
    d1 = np.arange(1, 10, dtype=float)[:, None]
    return np.log10(1.0 + 1.0 / (10.0 * d1 + d[None, :])).sum(axis=0)


def _significant_digits(x: float | int, k: int) -> str | None:
    """First ``k`` significant digits of a positive finite number as a string.

    Integers are handled exactly via their decimal representation. Floats are
    rounded to 15 significant digits first, which removes binary representation
    noise (e.g. 0.1 + 0.2 -> '3'). Values with fewer than ``k`` significant
    digits are right-padded with zeros (5 -> '50'), i.e. the significand
    convention 5 = 5.0 x 10^0 used in Benford's Law.
    """
    if isinstance(x, (bool, np.bool_)):
        return None
    if isinstance(x, (int, np.integer)):
        if x <= 0:
            return None
        s = str(int(x))
    else:
        xf = float(x)
        if not math.isfinite(xf) or xf <= 0:
            return None
        mant = f"{xf:.14e}"  # 'd.dddddddddddddde+XX'
        s = mant[0] + mant[2:16]
    return (s + "0" * k)[:k]


@dataclass(frozen=True)
class DigitExtraction:
    digits: np.ndarray
    n_input: int
    n_nonpositive: int
    n_nonfinite: int

    @property
    def n_valid(self) -> int:
        return int(self.digits.size)


def extract_digits(values: Iterable[Any], test: TestName = "first") -> DigitExtraction:
    """Extract the digit(s) examined by ``test`` from each positive finite value."""
    digit_support(test)  # validates test name
    k = 1 if test == "first" else 2
    out: list[int] = []
    n_input = n_nonpos = n_nonfinite = 0
    for v in values:
        n_input += 1
        if isinstance(v, (bool, np.bool_)) or v is None:
            n_nonfinite += 1
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            n_nonfinite += 1
            continue
        if not math.isfinite(fv):
            n_nonfinite += 1
            continue
        if fv <= 0:
            n_nonpos += 1
            continue
        s = _significant_digits(v if isinstance(v, (int, np.integer)) else fv, k)
        if s is None:  # pragma: no cover - guarded above
            n_nonfinite += 1
            continue
        out.append(int(s[1]) if test == "second" else int(s))
    return DigitExtraction(np.asarray(out, dtype=np.int64), n_input, n_nonpos, n_nonfinite)


def classify_mad(mad: float, test: TestName) -> str:
    t1, t2, t3 = MAD_THRESHOLDS[test]
    if mad <= t1:
        return MAD_LABELS[0]
    if mad <= t2:
        return MAD_LABELS[1]
    if mad <= t3:
        return MAD_LABELS[2]
    return MAD_LABELS[3]


@dataclass
class BenfordResult:
    test: TestName
    n: int
    n_input: int
    n_nonpositive: int
    n_nonfinite: int
    digits: list[int]
    observed_counts: list[int]
    observed_proportions: list[float]
    expected_proportions: list[float]
    chi2: float
    chi2_df: int
    chi2_p_value: float
    mad: float
    mad_conformity: str
    ssd: float
    z_scores: list[float]
    z_p_values: list[float]
    flagged_digits: list[int]
    applicability: dict[str, Any] | None = None
    caveat: str = CAVEAT
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def benford_test(
    values: Iterable[Any],
    test: TestName = "first",
    *,
    z_alpha: float = 0.05,
    assess: bool = True,
) -> BenfordResult:
    """Run a Benford digit test on positive numeric ``values``.

    Raises ``ValueError`` if no valid values remain. Whether the result *should*
    be trusted is reported in ``result.applicability`` (status ``applicable``,
    ``applicable_with_warnings`` or ``not_applicable``); callers must check it.
    """
    values = list(values)
    ext = extract_digits(values, test)
    n = ext.n_valid
    if n == 0:
        raise ValueError("no positive finite values to test")
    support = digit_support(test)
    expected = expected_proportions(test)
    counts = np.array([(ext.digits == d).sum() for d in support], dtype=np.int64)
    observed = counts / n

    exp_counts = expected * n
    chi2 = float(((counts - exp_counts) ** 2 / exp_counts).sum())
    df = support.size - 1
    p_chi2 = chi2_sf(chi2, df)

    abs_dev = np.abs(observed - expected)
    mad = float(abs_dev.mean())
    ssd = float((((observed - expected) * 100.0) ** 2).sum())

    # Nigrini (2012) eq. 7.1: continuity correction applied only when smaller than |dev|.
    cc = 1.0 / (2.0 * n)
    numer = np.where(cc < abs_dev, abs_dev - cc, abs_dev)
    z = numer / np.sqrt(expected * (1.0 - expected) / n)
    z_p = np.array([normal_sf_two_sided(float(zi)) for zi in z])
    flagged = [int(d) for d, p in zip(support, z_p) if p < z_alpha]

    result = BenfordResult(
        test=test,
        n=n,
        n_input=ext.n_input,
        n_nonpositive=ext.n_nonpositive,
        n_nonfinite=ext.n_nonfinite,
        digits=[int(d) for d in support],
        observed_counts=[int(c) for c in counts],
        observed_proportions=[float(o) for o in observed],
        expected_proportions=[float(e) for e in expected],
        chi2=chi2,
        chi2_df=int(df),
        chi2_p_value=p_chi2,
        mad=mad,
        mad_conformity=classify_mad(mad, test),
        ssd=ssd,
        z_scores=[float(v) for v in z],
        z_p_values=[float(v) for v in z_p],
        flagged_digits=flagged,
    )
    if n < SMALL_N_MAD_UNRELIABLE:
        result.notes.append(
            f"Small sample (n < {SMALL_N_MAD_UNRELIABLE}): MAD conformity bands are biased "
            "toward 'nonconformity' (E003 calibration: 91% of exactly-Benford samples at "
            "n=100 and 32.5% at n=300 were labelled nonconformity). Rely on the chi-square "
            "p-value and do not report the MAD label as a finding."
        )
    if n > 10_000:
        result.notes.append(
            "Large sample: chi-square and Z tests have excess power and will flag "
            "trivial deviations; treat MAD conformity as the primary measure (Nigrini 2012)."
        )
    if flagged:
        result.notes.append(
            f"Per-digit Z tests are not corrected for multiple comparisons "
            f"({support.size} digits tested at alpha={z_alpha})."
        )
    if assess:
        from src.forensics.applicability import assess_applicability

        result.applicability = assess_applicability(values, test).to_dict()
    return result
