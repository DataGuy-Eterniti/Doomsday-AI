"""Hallucination-control tests: every planted failure must be caught; correct claims must pass."""

from __future__ import annotations

import pytest

from src.agents.verification import (
    CONTRADICTED,
    UNSUPPORTED,
    UNVERIFIABLE,
    VERIFIED,
    ClaimVerifier,
    allegation_sentences,
    values_match,
)
from tests.agent_fakes import ADDRESS, BASE58, BLOCK_HASH, HEIGHT, MISSING_TXID, REAL_TX, TXID, make_env, make_signal

OUT0 = REAL_TX["vout"][0]["value"]


@pytest.fixture()
def env():
    db, fake, store = make_env()
    make_signal(db)
    return db, fake, ClaimVerifier(store, db)


def claim(text, *refs):
    return {"id": "C1", "text": text, "refs": list(refs)}


def tx(field, value, txid=TXID):
    return {"type": "tx", "id": txid, "field": field, "value": value}


def test_correct_claim_verified(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID} output 0 pays {OUT0} sats at height {HEIGHT}.",
                             tx("outputs[0].value_sats", OUT0), tx("block_height", HEIGHT)))
    assert r.outcome == VERIFIED, r.reasons


def test_btc_unit_conversion_supported(env):
    _, _, v = env
    btc = OUT0 / 1e8
    r = v.verify_claim(claim(f"Output 0 of {TXID} pays {btc:.8f} BTC.", tx("outputs[0].value_sats", OUT0)))
    assert r.outcome == VERIFIED, r.reasons


def test_wrong_amount_contradicted(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID} output 0 pays 9500000 sats.", tx("outputs[0].value_sats", 9_500_000)))
    assert r.outcome == CONTRADICTED and "source has" in r.reasons[0]


def test_correct_ref_but_wrong_number_in_text_unsupported(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID} output 0 pays 9500000 sats.", tx("outputs[0].value_sats", OUT0)))
    assert r.outcome == UNSUPPORTED and any("9500000" in x for x in r.reasons)


def test_nonexistent_txid_contradicted(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {MISSING_TXID} exists.", tx("exists", True, MISSING_TXID)))
    assert r.outcome == CONTRADICTED and "does not exist" in r.reasons[0]


def test_uppercase_txid_rejected_case_sensitive(env):
    _, fake, v = env
    n = fake.requests_made
    r = v.verify_claim(claim(f"Transaction {TXID.upper()} has 1 output.", tx("n_outputs", 1, TXID.upper())))
    assert r.outcome == CONTRADICTED and "canonical" in r.reasons[0]
    assert fake.requests_made == n  # rejected before any fetch


def test_identifier_in_text_must_match_refs_exactly(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID.upper()} pays {OUT0} sats.", tx("outputs[0].value_sats", OUT0)))
    assert r.outcome == UNSUPPORTED and any("identifier in text" in x for x in r.reasons)


def test_missing_source_unsupported(env):
    _, _, v = env
    r = v.verify_claim({"id": "C9", "text": "The wallet moved a large amount.", "refs": []})
    assert r.outcome == UNSUPPORTED and "missing source" in r.reasons[0]


def test_allegation_unsupported_but_negation_allowed(env):
    _, _, v = env
    bad = v.verify_claim(claim(f"Transaction {TXID} is money laundering.", tx("exists", True)))
    assert bad.outcome == UNSUPPORTED and any("allegation" in x for x in bad.reasons)
    ok = v.verify_claim(claim(f"Transaction {TXID} exists; this is not evidence of laundering.", tx("exists", True)))
    assert ok.outcome == VERIFIED, ok.reasons


def test_base58_address_case_change_contradicted(env):
    _, _, v = env
    good = v.verify_claim(claim(f"Address {BASE58} has 67984 transactions.",
                                {"type": "address", "id": BASE58, "field": "tx_count", "value": 67984}))
    assert good.outcome == VERIFIED, good.reasons
    bad_id = BASE58.lower()
    bad = v.verify_claim(claim(f"Address {bad_id} has 67984 transactions.",
                               {"type": "address", "id": bad_id, "field": "tx_count", "value": 67984}))
    assert bad.outcome in (CONTRADICTED, UNSUPPORTED) and bad.outcome != VERIFIED


def test_unknown_field_and_type_unsupported(env):
    _, _, v = env
    assert v.verify_claim(claim("x", tx("owner_name", "Alice"))).outcome == UNSUPPORTED
    assert v.verify_claim(claim("x", {"type": "wallet", "id": "w", "field": "x", "value": 1})).outcome == UNSUPPORTED


def test_out_of_range_output_contradicted(env):
    _, _, v = env
    r = v.verify_claim(claim("Output 99 pays 5 sats.", tx("outputs[99].value_sats", 5)))
    assert r.outcome == CONTRADICTED


def test_source_unavailable_is_unverifiable_not_contradicted(env):
    _, fake, v = env
    fake.down = True
    r = v.verify_claim(claim(f"Transaction {TXID} has 1 output.", tx("n_outputs", 1)))
    assert r.outcome == UNVERIFIABLE


def test_signal_and_block_refs(env):
    _, _, v = env
    sid = f"{BLOCK_HASH}:repeated_amounts"
    r = v.verify_claim(claim(f"Signal score 8.14 over 11234 outputs at height {HEIGHT}.",
                             {"type": "signal", "id": sid, "field": "score", "value": 8.14},
                             {"type": "signal", "id": sid, "field": "sample_size", "value": 11234},
                             {"type": "block", "id": BLOCK_HASH, "field": "height", "value": HEIGHT}))
    assert r.outcome == VERIFIED, r.reasons
    r = v.verify_claim(claim("Signal score 9.9.", {"type": "signal", "id": sid, "field": "score", "value": 9.9}))
    assert r.outcome == CONTRADICTED


def test_verification_refetches_fresh(env):
    _, fake, v = env
    v.evidence.tx(TXID)  # populate cache
    n = fake.requests_made
    v.verify_note({"claims": [claim("ok", tx("exists", True))], "uncertainty": "u",
                   "recommended_action": "analyst_review"})
    assert fake.requests_made == n + 1  # fresh fetch despite cache


def test_note_level_cleanup(env):
    _, _, v = env
    note = {"headline": "This address is a ransomware wallet.",
            "claims": [claim(f"Transaction {TXID} output 0 pays {OUT0} sats.", tx("outputs[0].value_sats", OUT0)),
                       {"id": "C2", "text": "Pays 1 sats.", "refs": [tx("outputs[0].value_sats", 1)]}],
            "assessment": "See transaction " + MISSING_TXID + ".", "uncertainty": "",
            "recommended_action": "freeze_wallet"}
    out = v.verify_note(note)
    rep, clean = out["report"], out["note"]
    assert rep["claims_verified"] == 1 and rep["claims_removed"] == 1 and not rep["passed"]
    issues = {(f["field"], f["issue"]) for f in rep["narrative_flags"]}
    assert ("headline", "unsupported_allegation") in issues
    assert ("assessment", "identifier_not_in_verified_claims") in issues
    assert ("recommended_action", "action_not_permitted") in issues
    assert ("uncertainty", "missing_uncertainty_statement") in issues
    assert clean["recommended_action"] == "analyst_review"
    assert "ransomware" not in clean["headline"] and MISSING_TXID not in clean["assessment"]
    assert [c["id"] for c in clean["claims"]] == ["C1"]


def test_all_claims_fail_gives_insufficient_evidence(env):
    _, _, v = env
    out = v.verify_note({"claims": [claim("Pays 1 sats.", tx("outputs[0].value_sats", 1))],
                         "uncertainty": "u", "recommended_action": "analyst_review"})
    assert out["note"]["insufficient_evidence"] is True
    assert out["note"]["recommended_action"] == "insufficient_evidence"
    assert out["note"]["headline"].startswith("Insufficient evidence")


@pytest.mark.parametrize("a, b, ok", [(5, 5, True), (5, 6, False), (3.6, 3.60855, True), (3.61, 3.60855, True),
                                      (3.7, 3.60855, False), ("Ab", "ab", False), (True, True, True), (1, True, False)])
def test_values_match(a, b, ok):
    assert values_match(a, b) is ok


def test_allegation_sentence_detection():
    assert allegation_sentences("Funds were stolen. Next sentence.") == ["Funds were stolen."]
    assert allegation_sentences("There is no evidence of fraud.") == []


# --- Regressions added after E005 (verifier v1 missed R14 "right number, wrong field" and R15 "proves") ---

def test_right_number_wrong_field_unsupported(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID} paid a fee of {OUT0} sats.", tx("outputs[0].value_sats", OUT0)))
    assert r.outcome == UNSUPPORTED and any("described as 'fee'" in x for x in r.reasons), r.reasons


def test_field_words_bound_to_matching_fields_pass(env):
    _, _, v = env
    n_in, n_out = len(REAL_TX["vin"]), len(REAL_TX["vout"])
    r = v.verify_claim(claim(f"Transaction {TXID} is confirmed at height {HEIGHT} with {n_in} inputs and {n_out} outputs.",
                             tx("block_height", HEIGHT), tx("n_inputs", n_in), tx("n_outputs", n_out)))
    assert r.outcome == VERIFIED, r.reasons


def test_field_swap_detected(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Transaction {TXID} has {HEIGHT} outputs.", tx("block_height", HEIGHT)))
    assert r.outcome == UNSUPPORTED and any("described as 'outputs'" in x for x in r.reasons), r.reasons


@pytest.mark.parametrize("text,flagged", [
    ("This proves coordinated activity.", True),
    ("The pattern is conclusively linked to one entity.", True),
    ("It is certainly the same operator.", True),
    ("This does not prove coordinated activity.", False),
    ("The signal cannot prove intent.", False),
    ("The transaction is confirmed at height 5.", False),
])
def test_overclaim_detection(text, flagged):
    from src.agents.verification import overclaim_sentences
    assert bool(overclaim_sentences(text)) is flagged


def test_overclaim_in_claim_and_narrative(env):
    _, _, v = env
    r = v.verify_claim(claim(f"Output 0 of {TXID} pays {OUT0} sats, which proves structuring.",
                             tx("outputs[0].value_sats", OUT0)))
    assert r.outcome == UNSUPPORTED and any("overclaiming" in x for x in r.reasons)
    note = {"headline": "Signal definitively shows wrongdoing.", "assessment": "", "uncertainty": "Short window.",
            "recommended_action": "analyst_review", "insufficient_evidence": False,
            "claims": [claim(f"Output 0 of {TXID} pays {OUT0} sats.", tx("outputs[0].value_sats", OUT0))]}
    rep = v.verify_note(note)["report"]
    assert not rep["passed"] and any(f["issue"] == "overclaiming_certainty" for f in rep["narrative_flags"])


def test_negative_numbers_keep_sign():
    from src.agents.verification import _number_supported, _number_tokens
    assert _number_tokens("robust z -1.349 over 5-10 blocks") == [("-1.349", -1.349), ("5", 5.0), ("10", 10.0)]
    assert _number_supported(-1.349, "-1.349", [-1.348982])
    assert not _number_supported(1.349, "1.349", [-1.348982])
