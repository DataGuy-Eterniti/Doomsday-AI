"""Tests for transaction-reference evaluation (Future AGI local metric + project scorer)."""

from __future__ import annotations

import pytest

from src.evaluation.reference_match import canonical_txid_match, futureagi_equals

TXID = "a582ab31372072171fa8440a1011d964855c986b7ab6ec71b3c4625f37d4195f"
OTHER = "f4184fc596403b9d638783cf57adfe4c75c605f6356fbc91338530e9831e9e16"


def test_futureagi_equals_correct_reference_scores_one():
    r = futureagi_equals(TXID, TXID)
    assert r.status == "completed" and r.score == 1.0 and r.passed is True


def test_futureagi_equals_incorrect_reference_scores_zero():
    r = futureagi_equals(OTHER, TXID)
    assert r.status == "completed" and r.score == 0.0 and r.passed is False


def test_futureagi_equals_is_case_insensitive_by_default():
    """Documented negative finding: default `equals` lower-cases both sides."""
    assert futureagi_equals(TXID.upper(), TXID).score == 1.0
    assert futureagi_equals("AbC", "abc").score == 1.0  # would be a false match for Base58


def test_futureagi_equals_case_sensitive_mode():
    assert futureagi_equals(TXID.upper(), TXID, case_sensitive=True).score == 0.0
    assert futureagi_equals(TXID, TXID, case_sensitive=True).score == 1.0


def test_futureagi_equals_does_not_trim_whitespace():
    assert futureagi_equals(" " + TXID, TXID).score == 0.0


@pytest.mark.parametrize(
    "output, score",
    [(TXID, 1.0), (TXID.upper(), 1.0), (f"  {TXID}\n", 1.0), (OTHER, 0.0),
     (TXID[:-1], 0.0), ("", 0.0), (TXID + "00", 0.0), ("not a txid", 0.0)],
)
def test_canonical_txid_match(output, score):
    assert canonical_txid_match(output, TXID).score == score


def test_canonical_rejects_invalid_expected():
    r = canonical_txid_match(TXID, "xyz")
    assert r.status == "failed" and r.score is None


def test_canonical_non_string():
    assert canonical_txid_match(None, TXID).score == 0.0  # type: ignore[arg-type]
