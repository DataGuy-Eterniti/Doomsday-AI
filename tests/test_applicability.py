"""Tests for Benford sample-size and applicability validation."""

from __future__ import annotations

import numpy as np
import pytest

from src.forensics.applicability import ApplicabilityConfig, assess_applicability, cochran_min_n


def _checks(report):
    return {c.name: c for c in report.checks}


def test_cochran_minimums():
    assert cochran_min_n("first") == 110
    assert cochran_min_n("second") == 59
    assert cochran_min_n("first_two") == 1146


def test_benford_like_data_is_applicable():
    vals = 10 ** np.random.default_rng(0).uniform(0, 6, 5000)
    rep = assess_applicability(vals, "first")
    assert rep.status == "applicable", [c.to_dict() for c in rep.failed]
    assert rep.n_valid == 5000


@pytest.mark.parametrize("test, n", [("first", 109), ("first_two", 1145)])
def test_below_cochran_minimum_is_not_applicable(test, n):
    vals = 10 ** np.random.default_rng(1).uniform(0, 6, n)
    rep = assess_applicability(vals, test)
    assert rep.status == "not_applicable"
    assert not _checks(rep)["minimum_sample_size"].passed


def test_between_minimum_and_recommended_is_warning():
    vals = 10 ** np.random.default_rng(2).uniform(0, 6, 500)
    rep = assess_applicability(vals, "first")
    assert rep.status == "applicable_with_warnings"
    assert not _checks(rep)["recommended_sample_size"].passed
    assert _checks(rep)["minimum_sample_size"].passed


def test_narrow_range_is_not_applicable():
    vals = np.random.default_rng(3).normal(500, 30, 5000)  # < 1 order of magnitude
    rep = assess_applicability(vals, "first")
    assert rep.status == "not_applicable"
    assert not _checks(rep)["orders_of_magnitude"].passed


def test_moderate_range_warns():
    vals = 10 ** np.random.default_rng(4).uniform(0, 2, 5000)  # ~2 orders
    rep = assess_applicability(vals, "first")
    c = _checks(rep)
    assert c["orders_of_magnitude"].passed
    assert not c["orders_of_magnitude_recommended"].passed


def test_value_duplication_warning_reports_top_values():
    vals = list(10 ** np.random.default_rng(5).uniform(0, 6, 4000)) + [546.0] * 600
    rep = assess_applicability(vals, "first")
    c = _checks(rep)["value_duplication"]
    assert not c.passed and c.severity == "warning"
    assert rep.descriptive["top_values"][0]["value"] == 546.0


def test_excluded_fraction_warning():
    vals = list(10 ** np.random.default_rng(6).uniform(0, 6, 2000)) + [0] * 500 + [-3] * 10
    rep = assess_applicability(vals, "first")
    c = _checks(rep)["excluded_values_fraction"]
    assert not c.passed
    assert rep.descriptive["n_excluded"] == 510


def test_round_number_share_only_for_two_digit_tests():
    vals = list(10 ** np.random.default_rng(7).uniform(0, 6, 4000)) + [100000.0, 2000.0] * 300
    assert "round_number_share" not in _checks(assess_applicability(vals, "first"))
    c = _checks(assess_applicability(vals, "first_two"))["round_number_share"]
    assert not c.passed


def test_left_skew_warns():
    rng = np.random.default_rng(8)
    vals = 10 ** (6 - rng.exponential(0.3, 5000))  # mass near the top of the range
    rep = assess_applicability(vals, "first")
    assert not _checks(rep)["right_skew"].passed


def test_empty_input():
    rep = assess_applicability([], "first")
    assert rep.status == "not_applicable"
    assert rep.n_valid == 0


def test_config_is_respected():
    vals = 10 ** np.random.default_rng(9).uniform(0, 6, 1500)
    strict = ApplicabilityConfig(recommended_n={"first": 2000, "second": 2000, "first_two": 5000})
    assert assess_applicability(vals, "first").status == "applicable"
    assert assess_applicability(vals, "first", strict).status == "applicable_with_warnings"


def test_report_is_serialisable():
    import json

    rep = assess_applicability(10 ** np.random.default_rng(10).uniform(0, 6, 1200), "first_two")
    json.dumps(rep.to_dict())
