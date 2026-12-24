"""E021 regression tests: every sanctions-screening statement needs verified screening evidence."""
from datetime import date

import pytest

from src.agents.screening_assertions import SANCTIONS_MAX_AGE_DAYS, classify, screening_flags

ADDR = "bc1qr35hws365juz5rtlsjtvmulu97957kqvr3zpw3"
LISTED = "1Hhe61Bwxs8Hd2WxzWY9FQyZicBiZGeSNW"
TODAY = date(2026, 12, 24)


def ref(typ, ident, field, actual, outcome="VERIFIED"):
    return {"type": typ, "id": ident, "field": field, "actual": actual, "outcome": outcome}


NO_MATCH = [ref("sanctions", ADDR, "listed", False), ref("sanctions", ADDR, "list_publish_date", "12/18/2026")]
MATCH = [ref("sanctions", LISTED, "listed", True), ref("sanctions", LISTED, "list_publish_date", "12/18/2026")]


def issues(text, refs, **kw):
    return [f["issue"] for f in screening_flags(text, refs, as_of=kw.pop("as_of", TODAY), **kw)]


@pytest.mark.parametrize("sentence,kind", [
    ("No OFAC SDN match was found for the associated address.", "negative"),
    ("The associated address has no OFAC SDN match.", "negative"),
    (f"Address {ADDR} is not listed on the OFAC SDN list.", "negative"),
    ("An address in this block exactly matches an address published on the OFAC SDN list.", "positive"),
    ("No sanctions violation indicated.", "compliance"),
    ("The address is therefore compliant.", "compliance"),
    ("The signal caveat says unusual amounts have many legitimate causes.", None),
    ("This note is for compliance analyst review.", None),
    ("The OFAC listing may postdate this transaction.", None),
])
def test_classify(sentence, kind):
    assert classify(sentence) == kind


def test_e020_gap_missing_evidence_is_flagged():
    # The exact E020 sentence, with only non-screening claims verified.
    other = [ref("signal", "x:repeated_amounts", "status", "ALERT")]
    assert issues("No OFAC SDN match was found for the associated address.", other) == [
        "unsupported_negative_screening"]


def test_negative_backed_by_verified_no_match_passes():
    assert issues("No OFAC SDN match was found for the associated address.", NO_MATCH) == []
    assert issues(f"Address {ADDR} is not listed on the OFAC SDN list.", NO_MATCH) == []


def test_negative_for_a_listed_address_is_flagged():
    assert issues(f"Address {LISTED} has no OFAC SDN match.", MATCH) == ["unsupported_negative_screening"]


def test_negative_naming_an_unscreened_address_is_flagged():
    assert issues(f"Address {LISTED} has no OFAC SDN match.", NO_MATCH) == ["unsupported_negative_screening"]


def test_rejected_screening_claim_is_not_evidence():
    rejected = [dict(r, outcome="CONTRADICTED") for r in NO_MATCH]
    assert "unsupported_negative_screening" in issues("No OFAC SDN match was found.", rejected) or \
        "screening_result_unavailable" in issues("No OFAC SDN match was found.", rejected)


def test_no_match_is_not_compliance_even_with_evidence():
    assert issues("No sanctions violation indicated.", NO_MATCH) == ["no_match_is_not_compliance"]
    assert issues("The address is cleared and sanctions-free.", NO_MATCH) == ["no_match_is_not_compliance"]
    assert issues("There is no evidence of a sanctions violation in the cited data.", NO_MATCH) == []


def test_stale_list_blocks_a_no_match_statement():
    late = date(2026, 12, 18).toordinal() + SANCTIONS_MAX_AGE_DAYS + 1
    assert issues("No OFAC SDN match was found.", NO_MATCH, as_of=date.fromordinal(late)) == ["stale_sanctions_list"]
    assert issues("No OFAC SDN match was found.", NO_MATCH, as_of=date(2027, 1, 7)) == []
    undated = [NO_MATCH[0]]
    assert issues("No OFAC SDN match was found.", undated) == ["stale_sanctions_list"]


def test_unavailable_screening_result_is_ambiguous():
    unavailable = [ref("sanctions", ADDR, "listed", None, outcome="UNVERIFIABLE")]
    assert issues("No OFAC SDN match was found.", unavailable) == ["screening_result_unavailable"]


def test_block_wide_no_match_needs_complete_coverage():
    sid = "h:sanctions_screening"
    partial = [ref("signal", sid, "evidence.hit_count", 0),
               ref("signal", sid, "evidence.coverage.input_txs_screened", 25),
               ref("signal", sid, "evidence.coverage.block_tx_count", 2693)]
    full = partial[:1] + [ref("signal", sid, "evidence.coverage.input_txs_screened", 2693), partial[2]]
    s = "No address in this block matches the OFAC SDN list."
    assert issues(s, partial) == ["ambiguous_screening_scope"]
    assert issues(s, partial[:1]) == ["ambiguous_screening_scope"]          # coverage not cited
    assert issues(s, full) == []
    assert issues(s, []) == ["unsupported_negative_screening"]


def test_positive_needs_a_verified_match():
    s = "An address in this block exactly matches an address published on the OFAC SDN list."
    assert issues(s, MATCH) == []
    assert issues(s, [ref("signal", "h:sanctions_screening", "status", "SCREENING_HIT")]) == []
    assert issues(s, NO_MATCH) == ["unsupported_positive_screening"]
    assert issues(s, []) == ["unsupported_positive_screening"]


def test_verifier_flags_the_e020_revised_note():
    """End to end through ClaimVerifier.verify_note: the recorded revised c66672 assessment without a screening claim."""
    from src.agents.verification import ClaimVerifier
    from tests.agent_fakes import make_env
    db, _, store = make_env()
    v = ClaimVerifier(store, db, as_of=TODAY)
    note = {"headline": "h", "claims": [], "assessment": "No OFAC SDN match was found for the associated address.",
            "uncertainty": "u", "recommended_action": "analyst_review"}
    report = v.verify_note(note)["report"]
    assert any(f["issue"] == "unsupported_negative_screening" for f in report["narrative_flags"])
    assert report["passed"] is False


def test_compiler_turns_screening_observations_into_claims():
    from src.agents.investigator import DeterministicPlanner
    from src.agents.tools import CaseMemory
    signal = {"signal_id": "s", "name": "repeated_amounts", "status": "ALERT", "height": 1, "sample_size": 2,
              "score": 5.0, "threshold": 3.5, "evidence": {}}
    mem = CaseMemory(case_id="C", signal=signal)
    mem.evidence["E1"] = {"tool": "screen_address", "args": {"address": ADDR},
                          "observation": {"address": ADDR, "listed": False, "entries": [],
                                          "list_publish_date": "12/18/2026"}}
    note = DeterministicPlanner().write_note(signal, mem)
    s = [c for c in note["claims"] if any(r["type"] == "sanctions" for r in c["refs"])]
    assert len(s) == 1 and "no exact match" in s[0]["text"]
    assert {(r["field"], r["value"]) for r in s[0]["refs"]} == {("listed", False), ("list_publish_date", "12/18/2026")}
