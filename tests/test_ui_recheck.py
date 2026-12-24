from src.ui.app import current_assertion_flags

REFS = [{"outcome": "VERIFIED", "refs": [{"outcome": "VERIFIED", "type": "signal", "id": "s", "field": "status",
                                         "claimed": "SCREENING_HIT", "actual": "SCREENING_HIT"}]}]


def test_older_case_speculation_is_surfaced():
    note = {"assessment": "5 OFAC SDN screening hits detected on block 617123.",
            "uncertainty": "Pattern matches known CYBER2 program usage on HYDRA MARKET addresses."}
    flags = current_assertion_flags(note, REFS, [])
    assert flags and all(f["field"] == "uncertainty" for f in flags)


def test_already_stored_flags_are_not_repeated():
    note = {"assessment": "", "uncertainty": "Pattern matches known CYBER2 program usage on HYDRA MARKET addresses."}
    first = current_assertion_flags(note, REFS, [])
    assert current_assertion_flags(note, REFS, first) == []


def test_limitation_wording_is_not_flagged():
    note = {"assessment": "The values alone cannot distinguish batch payouts from other causes.", "uncertainty": ""}
    assert current_assertion_flags(note, REFS, []) == []
