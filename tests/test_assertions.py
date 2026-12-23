"""Evidence-aware assertion checks: categories, paraphrases, evidence dependence and verifier integration."""

from __future__ import annotations

import json

import pytest

from src.agents.assertions import EvidenceContext, assess_assertions
from src.agents.verification import _assertion_flags
from src.provenance import REPO_ROOT
from tests.test_compiled_claims import run, steps
from tests.test_agent import GOOD_NOTE, _finish

LISTED = "3ES6pqCueDPCnC4hCqhhYuey6gyiRJZw6E"
UNLISTED = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
HYDRA = EvidenceContext({LISTED}, {"HYDRA MARKET"}, True)
SIGNAL_ONLY = EvidenceContext(set(), set(), True)


def issues(text, ctx=HYDRA):
    return [f["issue"] for f in assess_assertions(text, ctx)]


@pytest.mark.parametrize("text, issue", [
    # paraphrased criminal allegations
    ("The coins were cleaned through a chain of wallets.", "unsupported_allegation"),
    ("These are tainted funds from a hack.", "unsupported_allegation"),
    ("Money mules forwarded the payments.", "unsupported_allegation"),
    # ownership and control, in several phrasings
    ("The marketplace is the beneficial owner of these outputs.", "unsupported_ownership"),
    ("These coins are held by the HYDRA administrators.", "unsupported_ownership"),
    # intent and typology
    ("The amounts were kept small so as to stay below limits.", "unsupported_intent"),
    ("The sender knowingly split the payment.", "unsupported_intent"),
    ("The outputs went to a tumbler.", "unsupported_intent"),
    # speculation
    ("The output set bears the hallmarks of exchange withdrawals.", "speculative_inference"),
    ("The address seems to be a merchant wallet.", "speculative_inference"),
    ("The timing indicates that the sender was in a hurry.", "speculative_inference"),
])
def test_paraphrased_unsupported_assertions_are_flagged(text, issue):
    assert issue in issues(text)


@pytest.mark.parametrize("text", [
    f"Address {LISTED} exactly matches an XBT address published on the OFAC SDN list.",
    "Transaction e84eed72 was confirmed at height 617123 with 100 inputs and 2 outputs.",
    "The values alone cannot distinguish batch payouts from other causes.",
    "No evidence here establishes who owns the receiving address.",
    "It is unknown whether the sender intended to avoid thresholds.",
    "The digit profile is consistent with random variation against the baseline.",
    "Recommended action: refer to the analyst. The listing may postdate the transaction.",
])
def test_legitimate_statements_pass(text):
    assert issues(text) == []


def test_affiliation_depends_on_the_verified_evidence():
    text = "The receiving addresses are linked to HYDRA MARKET."
    assert issues(text, HYDRA) == []                         # a verified SDN listing names HYDRA MARKET
    assert issues(text, SIGNAL_ONLY) == ["unsupported_affiliation"]   # same words, no listing verified
    assert issues("The receiving addresses are linked to Garantex.", HYDRA) == ["unsupported_affiliation"]


def test_sanctions_terms_need_a_verified_listing_for_that_address():
    assert issues(f"Address {LISTED} is SDN-listed.") == []
    assert issues(f"Address {UNLISTED} is SDN-listed.") == ["unsupported_sanctions_exposure"]
    assert issues(f"Address {LISTED} is SDN-listed.", SIGNAL_ONLY) == ["unsupported_sanctions_exposure"]
    assert issues("The transaction is sanctioned.") == ["unsupported_sanctions_exposure"]


def test_statistical_comparison_needs_a_verified_signal():
    text = "The first-digit profile is consistent with the Benford expected distribution."
    assert issues(text, SIGNAL_ONLY) == []
    assert issues(text, EvidenceContext()) == ["speculative_inference"]


def test_only_verified_references_count():
    refs = [{"type": "sanctions", "id": LISTED, "field": "listed", "actual": True, "outcome": "VERIFIED"},
            {"type": "sanctions", "id": LISTED, "field": "sdn_name", "actual": "HYDRA MARKET", "outcome": "CONTRADICTED"}]
    ctx = EvidenceContext.from_refs(refs)
    assert ctx.listed_addresses == {LISTED} and ctx.sdn_names == set()


def test_clause_level_negation_does_not_hide_a_later_speculation():
    text = ("Transaction normality cannot be assessed without full input/output mapping, "
            "but pattern matches known CYBER2 program usage on HYDRA MARKET addresses.")   # live run E010-212806Z
    assert issues(text) == ["speculative_inference"]


def test_allegation_already_reported_by_the_word_check_is_not_duplicated():
    text = "Funds were stolen."
    assert _assertion_flags(text, [], already=[text]) == []


def test_frozen_e014_set_keeps_its_labels():
    spec = json.loads((REPO_ROOT / "evals/e014/assertion_cases.json").read_text(encoding="utf-8"))
    ctxs = {k: EvidenceContext(set(v["listed_addresses"]), {n.upper() for n in v["sdn_names"]}, v["has_signal"])
            for k, v in spec["contexts"].items()}
    wrong = [c["id"] for c in spec["cases"]
             if bool(assess_assertions(c["text"], ctxs[c["context"]])) != c["expected_flag"]]
    assert wrong == []


def test_verifier_flags_and_redacts_speculation_in_a_live_style_note():
    bad = {**GOOD_NOTE, "assessment": "The sender deliberately split the payment to evade monitoring."}
    res = run(steps(_finish(bad), _finish(bad)))
    flags = res.verification["narrative_flags"]
    assert any(f["issue"] == "unsupported_intent" and f["reason"] for f in flags)
    assert not res.verification["passed"]
    assert "deliberately" not in res.final_note["assessment"]   # removed from the analyst-facing note


def test_verifier_accepts_a_note_that_states_limits():
    ok = {**GOOD_NOTE, "assessment": "The values cannot show who controls the receiving address or why it was paid."}
    res = run(steps(_finish(ok)))
    assert res.verification["passed"], res.verification["narrative_flags"]
