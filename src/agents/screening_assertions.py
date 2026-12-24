"""Evidence rules for sanctions-screening statements (E021, after the E020 hosted finding).

E020 showed a gap: the narrative check accepted "No OFAC SDN match was found for the associated address." although no
verified claim carried a screening result. These rules make every screening statement need verified evidence:

* positive ("matches an address on the OFAC SDN list", "is listed")   -> a verified sanctions ref with listed=True
  (or a verified sanctions_screening signal with a hit);
* negative ("no OFAC match", "not listed", "screened clean")           -> a verified sanctions ref with listed=False
  for the named address (or any screened address if none is named), from a list that is not stale;
* block-wide negative ("no address in this block is listed")           -> a verified sanctions_screening signal with
  hit_count 0 AND complete input coverage, otherwise the scope is ambiguous;
* compliance language ("compliant", "cleared", "no sanctions violation") -> always flagged: an exact-match no-match
  is a screening result, not proof of regulatory compliance;
* a screening statement whose screening reference could not be verified -> flagged as an unavailable result.

Each flag is {"issue", "text", "reason"}. The rules only read verified references; they never fetch anything.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Iterable

SANCTIONS_MAX_AGE_DAYS = 31   # policy: a no-match from an SDN list older than this cannot be asserted

SCREEN_TERMS = re.compile(r"\b(OFAC|SDN|sanction(?:s|ed)?|screen(?:ed|ing)?)\b", re.I)
MATCH_TERMS = re.compile(r"\b(match(?:es|ed|ing)?|hits?|listed|designated|appears? on|is on|are on|sanctioned)\b",
                         re.I)
NEGATION = re.compile(r"\b(no|not|none|never|without|zero|neither|nor|did not|does not|do not|didn't|doesn't|"
                      r"isn't|aren't|wasn't|weren't|un-?listed)\b", re.I)
CLEAN = re.compile(r"\b(screened clean|clean (?:screening )?result|returned no (?:match|hit)\w*|"
                   r"no (?:OFAC |SDN |sanctions? )*(?:match|hit)\w*)\b", re.I)
BLOCK_WIDE = re.compile(r"\b(no (?:address|output|input|transaction)s? in (?:this|the) block|"
                        r"none of the (?:addresses|outputs|inputs|transactions)|"
                        r"(?:block|transactions?) (?:has|have|contains?) no (?:sanctioned|listed|SDN)|"
                        r"no screening hits?)\b", re.I)
COMPLIANCE = re.compile(
    r"\b((?:is|are|was|were|remains?|appears?|deemed|considered|confirmed)\s+(?:fully\s+|therefore\s+)?"
    r"(?:compliant|cleared|sanctions?[- ]free|legitimate|safe)|complies with|in compliance with|"
    r"not subject to sanctions|free (?:of|from) sanctions|sanctions?[- ]free|"
    r"(?<!evidence of a )(?<!evidence of )no sanctions? (?:violation|exposure|risk|concern|issue)s?)\b", re.I)
ADDRESS = re.compile(r"\b(?:bc1[0-9a-zA-Z]{8,87}|BC1[0-9A-Z]{8,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})\b")
SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n+")


def _get(ref, key):
    return ref.get(key) if isinstance(ref, dict) else getattr(ref, key, None)


def parse_list_date(value) -> date | None:
    if isinstance(value, date):
        return value
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value), fmt).date()
        except (TypeError, ValueError):
            continue
    return None


def classify(sentence: str) -> str | None:
    """'compliance', 'negative', 'positive' or None for a sentence that makes no screening statement."""
    if COMPLIANCE.search(sentence):
        return "compliance"
    if not SCREEN_TERMS.search(sentence):
        return None
    if CLEAN.search(sentence) or BLOCK_WIDE.search(sentence):
        return "negative"
    m = MATCH_TERMS.search(sentence)
    if not m:
        return None
    before = sentence[:m.start()]
    window = " ".join(re.findall(r"\S+", before)[-6:])
    return "negative" if NEGATION.search(window) or re.search(r"\bnot\b", sentence[m.start():m.end() + 1], re.I) \
        else "positive"


def screening_flags(text: str, refs: Iterable, *, as_of: date | None = None, list_date=None,
                    max_age_days: int = SANCTIONS_MAX_AGE_DAYS) -> list[dict]:
    """Flags for screening statements in ``text`` given the cited references (RefCheck objects or dicts with
    type/id/field/outcome/actual). Only VERIFIED references count as evidence."""
    refs = list(refs)
    ok = [r for r in refs if _get(r, "outcome") == "VERIFIED"]
    listed = {}                                    # address -> listed flag, from verified sanctions refs
    for r in ok:
        if _get(r, "type") == "sanctions" and _get(r, "field") == "listed":
            listed[str(_get(r, "id"))] = bool(_get(r, "actual"))
    unavailable = [r for r in refs if _get(r, "type") == "sanctions" and _get(r, "outcome") != "VERIFIED"]
    sig = {_get(r, "field"): _get(r, "actual") for r in ok if _get(r, "type") == "signal"}
    hit_count = sig.get("evidence.hit_count")
    signal_hit = sig.get("status") == "SCREENING_HIT" or (isinstance(hit_count, (int, float)) and hit_count > 0)
    complete = (sig.get("evidence.coverage.input_txs_screened") is not None
                and sig.get("evidence.coverage.input_txs_screened") == sig.get("evidence.coverage.block_tx_count"))
    if list_date is None:
        list_date = next((_get(r, "actual") for r in ok
                          if _get(r, "type") == "sanctions" and _get(r, "field") == "list_publish_date"), None)
    ld = parse_list_date(list_date)
    flags = []

    def flag(issue, sentence, reason):
        flags.append({"issue": issue, "text": sentence[:200], "reason": reason})

    for sentence in (s.strip() for s in SENTENCES.split(text or "")):
        if not sentence:
            continue
        kind = classify(sentence)
        if kind is None:
            continue
        if kind == "compliance":
            flag("no_match_is_not_compliance", sentence,
                 "screening is an exact-match check against one list version; it is not a compliance determination")
            continue
        named = [a for a in ADDRESS.findall(sentence)]
        if unavailable and not any(a in listed for a in named) and not listed:
            flag("screening_result_unavailable", sentence, "the cited screening result could not be verified")
            continue
        if kind == "positive":
            backed = (any(listed.get(a) for a in named) if named else (any(listed.values()) or signal_hit))
            if not backed:
                flag("unsupported_positive_screening", sentence, "no verified sanctions reference with listed=true")
            continue
        # negative
        if BLOCK_WIDE.search(sentence):
            if hit_count != 0:
                flag("unsupported_negative_screening", sentence, "no verified screening signal with hit_count 0")
            elif not complete:
                flag("ambiguous_screening_scope", sentence,
                     "screening coverage of the block is partial or not cited; a block-wide no-match cannot be stated")
            continue
        backed = (all(listed.get(a) is False for a in named) if named
                  else any(v is False for v in listed.values()))
        if not backed:
            flag("unsupported_negative_screening", sentence,
                 "no verified sanctions reference with listed=false for the address")
            continue
        if as_of is not None and (ld is None or (as_of - ld).days > max_age_days):
            flag("stale_sanctions_list", sentence,
                 f"the SDN list date {list_date!r} is unknown or older than {max_age_days} days at verification")
    return flags
