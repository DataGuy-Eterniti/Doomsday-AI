"""Dependency-free distribution tail functions used by the forensic tests.

Implemented in closed form so the core library does not depend on SciPy; the
test suite cross-validates them against ``scipy.stats`` to 1e-10 relative error.
"""

from __future__ import annotations

import math


def normal_sf_two_sided(z: float) -> float:
    """P(|Z| >= z) for a standard normal variable."""
    return math.erfc(abs(z) / math.sqrt(2.0))


def chi2_sf(x: float, df: int) -> float:
    """Survival function P(X >= x) of a chi-square variable with integer ``df``.

    Uses the closed forms for integer degrees of freedom:
      even df = 2m: Q = exp(-x/2) * sum_{i=0}^{m-1} (x/2)^i / i!
      odd  df:      Q = erfc(sqrt(x/2)) + sum_{i=1}^{(df-1)/2} exp(-x/2) (x/2)^(i-1/2) / Gamma(i+1/2)
    Terms are evaluated in log space to avoid overflow for large x.
    """
    if isinstance(df, bool) or not isinstance(df, int) or df < 1:
        raise ValueError("df must be a positive integer")
    if math.isnan(x):
        raise ValueError("x must not be NaN")
    if x <= 0:
        return 1.0
    if math.isinf(x):
        return 0.0
    half = x / 2.0
    log_half = math.log(half)
    if df % 2 == 0:
        total = sum(
            math.exp(-half + i * log_half - math.lgamma(i + 1)) for i in range(df // 2)
        )
    else:
        total = math.erfc(math.sqrt(half)) + sum(
            math.exp(-half + (i - 0.5) * log_half - math.lgamma(i + 0.5))
            for i in range(1, (df - 1) // 2 + 1)
        )
    return min(1.0, max(0.0, total))
