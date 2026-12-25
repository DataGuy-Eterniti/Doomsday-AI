"""Accessible case titles and status tones: display only, never stronger than the evidence."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.ui.terminology import (card_view, case_description, case_title, evidence_status, narrative_status,
                                screening_status)

CRIME_WORDS = re.compile(r"\b(fraud|fraudulent|launder\w*|impersonat\w*|criminal|crime|illicit|guilty)\b", re.I)


@pytest.mark.parametrize("name,status,title", [
    ("repeated_amounts", "ALERT", "Suspicious Transaction Pattern"),
    ("empirical_digit_profile", "ALERT", "Unusual Transaction Distribution"),
    ("empirical_digit_profile", "NORMAL", "Routine Transaction Screening"),
    ("sanctions_screening", "SCREENING_HIT", "Sanctions Exposure Alert"),
    ("amount_outliers", "ALERT", "Unusual Transaction Amounts"),
])
def test_requested_titles(name, status, title):
    assert case_title({"name": name, "status": status}) == title


@pytest.mark.parametrize("name", ["repeated_amounts", "empirical_digit_profile", "amount_outliers",
                                  "sanctions_screening"])
def test_normal_results_are_never_shown_as_suspicious(name):
    sig = {"name": name, "status": "NORMAL"}
    assert case_title(sig) == "Routine Transaction Screening"
    s = screening_status(sig)
    assert s["key"] == "normal" and s["tone"] == "ok" and "alert" not in s["label"].replace("no alert", "")
    assert "exceeded" not in case_description(sig, 980780)
    ins = {"name": name, "status": "INSUFFICIENT_EVIDENCE"}
    assert case_title(ins) == "Screening with Insufficient Data" and screening_status(ins)["tone"] == "neutral"


def test_descriptions_never_assert_crime():
    for name in ("repeated_amounts", "empirical_digit_profile", "amount_outliers", "sanctions_screening"):
        for status in ("ALERT", "SCREENING_HIT", "NORMAL", "INSUFFICIENT_EVIDENCE"):
            sig = {"name": name, "status": status}
            assert not CRIME_WORDS.search(case_title(sig) + " " + case_description(sig, 1, 3))
    assert "not evidence of wrongdoing" in case_description({"name": "repeated_amounts", "status": "ALERT"}, 1)
    assert "not a finding" in case_description({"name": "sanctions_screening", "status": "SCREENING_HIT"}, 1, 2)


def test_evidence_tone_is_independent_of_the_narrative():
    ver = {"claims_total": 5, "claims_verified": 5, "passed": False,
           "narrative_flags": [{"issue": "speculative_inference"}], "results": [{"outcome": "VERIFIED"}] * 5}
    assert evidence_status(ver)["tone"] == "ok"  # 5/5 stays green
    assert narrative_status(ver)["tone"] == "bad"
    partial = {"claims_total": 4, "claims_verified": 3, "results": [{"outcome": "VERIFIED"}] * 3 +
               [{"outcome": "UNVERIFIABLE"}]}
    assert evidence_status(partial)["tone"] == "warn"
    rejected = {"claims_total": 5, "claims_verified": 0, "results": [{"outcome": "CONTRADICTED"}] * 5}
    assert evidence_status(rejected)["tone"] == "bad"


E024 = Path("demo-site/cases/CASE-980780-repeated_amounts-f8d5f4/export.json")


@pytest.mark.skipif(not E024.exists(), reason="E024 demo export not present")
def test_e024_card_keeps_ids_and_shows_green_evidence_with_rejected_narrative():
    case = json.loads(E024.read_text(encoding="utf-8"))["case"]
    sig = {"name": "repeated_amounts", "status": "ALERT", "signal_id": case["signal_id"]}
    c = card_view(case, sig, "/x")
    assert c["title"] == "Suspicious Transaction Pattern"
    assert c["evidence"]["tone"] == "ok" and c["evidence"]["verified"] == c["evidence"]["total"] == 5
    assert c["narrative"]["tone"] == "bad" and c["review"]["tone"] == "warn"
    assert c["ids"]["case_id"] == case["case_id"] and c["ids"]["signal_id"] == case["signal_id"]
    assert c["ids"]["block_hash"] == case["block_hash"]
