"""Tests for the Benford's Law statistical library."""

from __future__ import annotations

import math

import numpy as np
import pytest
import scipy.stats as st

from src.forensics.benford import (
    CAVEAT,
    MAD_THRESHOLDS,
    benford_test,
    classify_mad,
    digit_support,
    expected_proportions,
    extract_digits,
)
from src.forensics.stats import chi2_sf, normal_sf_two_sided


# ----------------------------------------------------------- expected values
@pytest.mark.parametrize("test", ["first", "second", "first_two"])
def test_expected_proportions_sum_to_one(test):
    p = expected_proportions(test)
    assert p.shape == digit_support(test).shape
    assert math.isclose(p.sum(), 1.0, abs_tol=1e-12)
    assert (p > 0).all()


def test_expected_first_digit_known_values():
    p = expected_proportions("first")
    assert p[0] == pytest.approx(0.30103, abs=1e-5)  # P(1) = log10 2
    assert p[8] == pytest.approx(0.04576, abs=1e-5)  # P(9)
    assert (np.diff(p) < 0).all()


def test_expected_second_digit_known_values():
    p = expected_proportions("second")
    # Nigrini (2012) Table 5.1: second digit 0 = 0.11968, 9 = 0.08500
    assert p[0] == pytest.approx(0.11968, abs=1e-5)
    assert p[9] == pytest.approx(0.08500, abs=1e-5)


def test_first_two_marginalises_to_first_and_second():
    p12 = expected_proportions("first_two").reshape(9, 10)
    np.testing.assert_allclose(p12.sum(axis=1), expected_proportions("first"), atol=1e-12)
    np.testing.assert_allclose(p12.sum(axis=0), expected_proportions("second"), atol=1e-12)


def test_unknown_test_rejected():
    with pytest.raises(ValueError):
        digit_support("third")  # type: ignore[arg-type]


# --------------------------------------------------------- digit extraction
@pytest.mark.parametrize(
    "value, first, first_two, second",
    [
        (1, 1, 10, 0),
        (5, 5, 50, 0),
        (10, 1, 10, 0),
        (1000, 1, 10, 0),
        (123456, 1, 12, 2),
        (987654321012345678, 9, 98, 8),  # exact for large ints
        (0.000123, 1, 12, 2),
        (0.1 + 0.2, 3, 30, 0),  # binary noise removed
        (9.99, 9, 99, 9),
        (2.5e-12, 2, 25, 5),
        (7.0e300, 7, 70, 0),
        (np.int64(546), 5, 54, 4),
        (np.float32(0.25), 2, 25, 5),
        ("33.3", 3, 33, 3),
    ],
)
def test_extract_digits(value, first, first_two, second):
    assert extract_digits([value], "first").digits.tolist() == [first]
    assert extract_digits([value], "first_two").digits.tolist() == [first_two]
    assert extract_digits([value], "second").digits.tolist() == [second]


def test_extract_digits_excludes_invalid_values():
    ext = extract_digits([0, -5, float("nan"), float("inf"), None, True, "abc", 42], "first")
    assert ext.digits.tolist() == [4]
    assert ext.n_input == 8
    assert ext.n_nonpositive == 2
    assert ext.n_nonfinite == 5
    assert ext.n_valid == 1


def test_digits_are_within_support():
    rng = np.random.default_rng(0)
    vals = 10 ** rng.uniform(-8, 12, 5000)
    for test in ("first", "second", "first_two"):
        d = extract_digits(vals, test).digits
        sup = digit_support(test)
        assert d.min() >= sup.min() and d.max() <= sup.max()


# -------------------------------------------------------------- p-values
@pytest.mark.parametrize("df", [1, 2, 3, 8, 9, 89, 90])
@pytest.mark.parametrize("x", [0.01, 0.5, 3.0, 8.0, 15.5, 40.0, 100.0, 250.0])
def test_chi2_sf_matches_scipy(df, x):
    ours, ref = chi2_sf(x, df), st.chi2.sf(x, df)
    assert ours == pytest.approx(ref, rel=1e-9, abs=1e-300)


def test_chi2_sf_edge_cases():
    assert chi2_sf(0.0, 8) == 1.0
    assert chi2_sf(-1.0, 8) == 1.0
    assert chi2_sf(float("inf"), 8) == 0.0
    with pytest.raises(ValueError):
        chi2_sf(1.0, 0)
    with pytest.raises(ValueError):
        chi2_sf(float("nan"), 3)


@pytest.mark.parametrize("z", [0.0, 0.5, 1.96, 2.576, 5.0, -3.0])
def test_normal_sf_matches_scipy(z):
    assert normal_sf_two_sided(z) == pytest.approx(2 * st.norm.sf(abs(z)), rel=1e-12)


# --------------------------------------------------------------- MAD bands
@pytest.mark.parametrize("test", ["first", "second", "first_two"])
def test_mad_classification_boundaries(test):
    t1, t2, t3 = MAD_THRESHOLDS[test]
    assert classify_mad(0.0, test) == "close_conformity"
    assert classify_mad(t1, test) == "close_conformity"
    assert classify_mad(t1 + 1e-9, test) == "acceptable_conformity"
    assert classify_mad(t2 + 1e-9, test) == "marginally_acceptable"
    assert classify_mad(t3 + 1e-9, test) == "nonconformity"


# ------------------------------------------------------ end-to-end behaviour
def _benford_sample(n, seed=0):
    """X = 10^U with U ~ Uniform(0, 6): exactly Benford-distributed significands."""
    return 10 ** np.random.default_rng(seed).uniform(0, 6, n)


def test_benford_data_conforms():
    r = benford_test(_benford_sample(20000), "first")
    assert r.mad_conformity == "close_conformity"
    assert r.chi2_p_value > 0.001
    assert r.applicability["status"] == "applicable"
    assert r.caveat == CAVEAT


def test_benford_data_conforms_first_two():
    r = benford_test(_benford_sample(50000, seed=1), "first_two")
    assert r.mad_conformity in ("close_conformity", "acceptable_conformity")


def test_uniform_data_is_nonconforming():
    vals = np.random.default_rng(0).uniform(1, 1000, 20000)
    r = benford_test(vals, "first")
    assert r.mad_conformity == "nonconformity"
    assert r.chi2_p_value < 1e-10


def test_chi2_statistic_matches_scipy_chisquare():
    vals = _benford_sample(3000, seed=7)
    r = benford_test(vals, "first", assess=False)
    exp = np.array(r.expected_proportions) * r.n
    ref = st.chisquare(r.observed_counts, exp)
    assert r.chi2 == pytest.approx(ref.statistic, rel=1e-10)
    assert r.chi2_p_value == pytest.approx(ref.pvalue, rel=1e-8)


def test_z_score_formula_single_digit():
    # Hand-computed Nigrini Z for digit 1 with 400 of 1000 observed.
    vals = [1] * 400 + [2] * 600
    r = benford_test(vals, "first", assess=False)
    p_e = math.log10(2)
    expected_z = (abs(0.4 - p_e) - 1 / 2000) / math.sqrt(p_e * (1 - p_e) / 1000)
    assert r.z_scores[0] == pytest.approx(expected_z, rel=1e-12)
    assert 1 in r.flagged_digits


def test_injected_manipulation_is_detected():
    """Replace 15% of a Benford sample with amounts just under a 50,000 threshold."""
    rng = np.random.default_rng(3)
    base = _benford_sample(10000, seed=3)
    idx = rng.choice(base.size, 1500, replace=False)
    base[idx] = rng.uniform(45000, 49999, idx.size)
    r = benford_test(base, "first_two")
    assert r.mad_conformity == "nonconformity"
    assert set(range(45, 50)) <= set(r.flagged_digits)


def test_result_is_deterministic_and_serialisable():
    vals = _benford_sample(2000, seed=5)
    a, b = benford_test(vals, "first").to_dict(), benford_test(vals, "first").to_dict()
    assert a == b
    import json

    json.dumps(a)  # must be JSON-serialisable


def test_small_sample_note_warns_mad_unreliable():
    r = benford_test(_benford_sample(300), "first", assess=False)
    assert any("MAD conformity bands are biased" in n for n in r.notes)
    r = benford_test(_benford_sample(1000), "first", assess=False)
    assert not any("MAD conformity bands are biased" in n for n in r.notes)


def test_large_sample_note_and_empty_input():
    r = benford_test(_benford_sample(12000), "first", assess=False)
    assert any("excess power" in n for n in r.notes)
    with pytest.raises(ValueError):
        benford_test([0, -1, None], "first")
