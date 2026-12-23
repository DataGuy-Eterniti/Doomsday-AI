"""Evidence-aware checks for assertions in case-note prose (added in Phase 7).

The older checks (``allegation_sentences``, ``overclaim_sentences``) look for words. These checks classify each clause
by the *kind* of assertion it makes, then ask whether the verified evidence for this case can support that kind of
assertion at all, and for whom:

* criminal allegation   (laundering, theft, darknet, "washing funds", ...) never supportable from this evidence
* ownership or control  ("owned by", "belongs to", "operated by") never supportable: an SDN listing publishes an
                        address under an entry; it does not establish who controls the address now
* affiliation           ("linked to", "associated with") supportable only for an entity named in a *verified*
                        SDN listing, and only for addresses that listing covers
* intent or typology    ("to evade", "deliberately", "structuring", "layering", "mixing") never supportable from
                        on-chain values
* speculative inference ("consistent with", "pattern matches known ... usage", "likely") supportable only when the
                        comparison is statistical (a baseline, threshold or reference window) and a verified signal
                        backs it
* sanctions exposure    ("sanctioned", "on the SDN list", "OFAC hit") supportable only for addresses with a verified
                        listing; never for a transaction or block as such

A clause that explicitly negates or limits the assertion ("no evidence of laundering", "ownership cannot be
determined") passes. Every flag carries the reason, so an analyst can see why prose was rejected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.agents.verification import ADDRESS_IN_TEXT, VERIFIED

SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n+")
CLAUSES = re.compile(r",?\s+\b(?:but|however|although|though|whereas|while|yet)\b\s*|;\s*|\s+[-–—]\s+", re.I)

# Words that limit or negate an assertion inside the same clause.
LIMITING = re.compile(
    r"\b(no|not|never|cannot|can't|could not|does not|do not|did not|isn't|aren't|wasn't|without|unknown|"
    r"unverified|unconfirmed|undetermined|unclear|insufficient|neither|nor|whether)\b", re.I)

ALLEGATION = re.compile(
    r"\b(launder\w*|money[- ]laundering|ransom\w*|terroris\w*|terror financ\w*|fraud\w*|criminal\w*|crime\w*|"
    r"scam\w*|ponzi|stolen|theft|thie(?:f|ves)|hack(?:er|ers|ed|ing)?|exploit(?:er|ers|ed)|illicit\w*|illegal\w*|"
    r"unlawful\w*|ill[- ]gotten|dirty money|tainted (?:funds|coins|money)|proceeds of (?:crime|fraud|theft)|"
    r"(?:wash|clean)(?:s|ed|ing)? (?:the )?(?:funds|money|proceeds|coins|bitcoin)|"
    r"(?:funds|money|proceeds|coins|bitcoin) (?:were|was|are|is|being|been|got) (?:\w+ )?(?:washed|cleaned)|darknet|dark ?web|black market|"
    r"drugs?(?: market| trafficking| sales| dealers?)?|narcotics?|cartel\w*|traffick\w*|smuggl\w*|extort\w*|"
    r"money mules?|bad actors?|guilty|perpetrator\w*|sanctions? evasion|evad\w* sanctions|sanctions? violat\w*|"
    r"violat\w* (?:of )?sanctions|bribe\w*|corrupt\w*)\b", re.I)

OWNERSHIP = re.compile(
    r"\b((?:owned|controlled|operated|run|managed|held)\s+by|belong(?:s|ed|ing)?\s+to|"
    r"(?:owner|controller|operator|beneficial owner)s?\s+of|under the control of|in the custody of)\b", re.I)

AFFILIATION = re.compile(
    r"\b(linked|connected|tied|affiliated|associated|related)\s+(?:to|with)\b|"
    r"\b(on behalf of|acting for|working for|part of|member of|a front for)\b", re.I)
NAMED_PARTY = re.compile(
    r"(?:linked|connected|tied|affiliated|associated|related)\s+(?:to|with)\s+(?:the\s+|an?\s+)?"
    r"([A-Z][\w.&'-]*(?:\s+[A-Z][\w.&'-]*){0,4})|"
    r"(?:on behalf of|acting for|working for|part of|member of|a front for)\s+(?:the\s+|an?\s+)?"
    r"([A-Z][\w.&'-]*(?:\s+[A-Z][\w.&'-]*){0,4})")

INTENT = re.compile(
    r"\b(in order to|so as to|intend\w*|intention\w*|deliberate\w*|purposeful\w*|on purpose|knowingly|"
    r"attempt\w* to|tr(?:y|ies|ied|ying) to|designed to|meant to|aim(?:s|ed|ing)? to|motiv\w*|"
    r"to (?:evade|avoid|conceal|hide|obscure|obfuscate|disguise|launder|bypass|circumvent|break up|cash out)|"
    r"structur(?:ing|ed) (?:payments|transactions|deposits|funds)|structuring|layering|smurf\w*|peel(?:ing)? chains?|"
    r"chain[- ]hopping|coin ?joins?|mix(?:ing|ed|er|ers)\b|tumbl\w*|obfuscat\w*|conceal\w*)", re.I)
SYSTEM_SUBJECT = re.compile(r"^\s*(?:this|the)\s+(?:system|screening|tool|signal|check|verifier|alert|review|case|"
                            r"note|agent|test|list)\b", re.I)

SPECULATION = re.compile(
    r"\b(likely|probabl[ey]|presumabl[ey]|possibl[ey] (?:linked|controlled|owned|used)|appears? to (?:be|have)|"
    r"seems? to (?:be|have)|consistent with|typical of|characteristic of|reminiscent of|hallmarks? of|"
    r"indicative of|pattern (?:matches|consistent|typical|of)|matches (?:a |the )?known|"
    r"known (?:\w+ ){0,3}(?:usage|use|pattern|patterns|behaviou?r|activity|typolog\w*|modus operandi)|"
    r"points? (?:to|toward)|(?:suggest|indicate|impl(?:y|ie))s?\s+(?:that|the (?:sender|recipient|owner|operator|"
    r"entity|user|wallet)s?|(?:illicit|criminal|suspicious|coordinated|deliberate)))", re.I)
STATISTICAL_OBJECT = re.compile(
    r"\b(benford|expected (?:distribution|frequenc\w*|count|counts)|reference (?:blocks?|window|period|cohort)|"
    r"baseline|threshold|null hypothesis|chance|random variation|sampling (?:error|variation)|digit distribution)\b",
    re.I)

SANCTIONS = re.compile(
    r"\b(sanctioned|designated|blacklisted|blocked persons?|SDN[- ]listed|(?:on|in) the (?:\w+ ){0,3}SDN list|"
    r"OFAC[- ](?:listed|designated|match\w*|hits?)|sanctions? (?:exposure|hits?|match\w*|list\w*)|"
    r"exposure to (?:a |the )?sanction\w*|listed (?:by|on|in) (?:the )?(?:OFAC|SDN)|SDN (?:entry|match\w*|hits?))\b",
    re.I)
NONADDRESS_SANCTIONED = re.compile(
    r"\b(?:transactions?|blocks?|txs?|txids?|payments?)\b(?:\s+\S+){0,3}?\s+(?:is|are|was|were)\s+"
    r"(?:\w+\s+)?(?:sanctioned|designated|blacklisted)\b", re.I)


@dataclass
class EvidenceContext:
    """What the *verified* references establish for this note (or claim)."""
    listed_addresses: set = field(default_factory=set)
    sdn_names: set = field(default_factory=set)        # upper-cased
    has_signal: bool = False

    @classmethod
    def from_refs(cls, refs) -> "EvidenceContext":
        ctx = cls()
        for r in refs:
            get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
            if get("outcome") != VERIFIED:
                continue
            value = get("actual") if get("actual") is not None else get("claimed")
            if get("type") == "sanctions" and get("field") == "listed" and value is True:
                ctx.listed_addresses.add(str(get("id")))
            elif get("type") == "sanctions" and get("field") == "sdn_name" and value:
                ctx.sdn_names.add(str(value).upper())
            elif get("type") == "signal":
                ctx.has_signal = True
        return ctx


def _limited_before(clause: str, start: int) -> bool:
    return bool(LIMITING.search(clause[:start]))


def _limited(clause: str) -> bool:
    return bool(LIMITING.search(clause))


def _known_name(party: str, ctx: EvidenceContext, clause: str = "") -> bool:
    p = party.strip().upper()
    if p.split()[:1] in (["OFAC"], ["SDN"]):   # "the OFAC SDN entry for X": a reference to the listing itself
        return any(n in clause.upper() for n in ctx.sdn_names)
    return any(p == n or p.startswith(n) or n.startswith(p) for n in ctx.sdn_names) if p else False


def assess_assertions(text: str, ctx: EvidenceContext) -> list[dict]:
    """Return one flag per unsupported assertion: {"issue", "text", "reason"}."""
    flags: list[dict] = []

    def flag(issue, clause, reason):
        flags.append({"issue": issue, "text": clause.strip()[:200], "reason": reason})

    for sentence in SENTENCES.split(text or ""):
        if not sentence.strip():
            continue
        for clause in CLAUSES.split(sentence):
            if not clause or not clause.strip():
                continue
            m = ALLEGATION.search(clause)
            if m and not _limited(clause):
                flag("unsupported_allegation", clause,
                     f"'{m.group(0)}' alleges criminal conduct; on-chain values and list matches cannot establish it")
                continue
            m = OWNERSHIP.search(clause)
            if m and not _limited(clause):
                flag("unsupported_ownership", clause,
                     f"'{m.group(0)}' asserts ownership or control; an SDN listing does not establish who controls an address")
                continue
            m = INTENT.search(clause)
            if m and not _limited_before(clause, m.start()) and not SYSTEM_SUBJECT.search(clause):
                flag("unsupported_intent", clause,
                     f"'{m.group(0)}' asserts intent or a laundering typology; transaction values cannot establish it")
                continue
            m = SPECULATION.search(clause)
            if m and not _limited_before(clause, m.start()):
                if not (STATISTICAL_OBJECT.search(clause) and ctx.has_signal):
                    flag("speculative_inference", clause,
                         f"'{m.group(0)}' infers behaviour that no verified claim establishes")
                    continue
            m = AFFILIATION.search(clause)
            if m and not _limited(clause):
                parties = [p for g in NAMED_PARTY.findall(clause) for p in g if p]
                if not ctx.sdn_names:
                    flag("unsupported_affiliation", clause,
                         f"'{m.group(0)}' asserts an affiliation, but no verified SDN listing names any entity")
                    continue
                unknown = [p for p in parties if not _known_name(p, ctx, clause)]
                if unknown:
                    flag("unsupported_affiliation", clause,
                         f"affiliation with '{unknown[0]}' is not established by a verified SDN listing")
                    continue
                if not parties and not re.search(r"\b(SDN|OFAC)\b", clause):
                    flag("unsupported_affiliation", clause,
                         f"'{m.group(0)}' asserts an affiliation without naming a verified SDN entry")
                    continue
            m = SANCTIONS.search(clause)
            if m and not _limited(clause):
                if NONADDRESS_SANCTIONED.search(clause):
                    flag("unsupported_sanctions_exposure", clause,
                         "sanctions status attributed to a transaction or block; SDN listings name addresses and entities")
                    continue
                if not ctx.listed_addresses:
                    flag("unsupported_sanctions_exposure", clause,
                         f"'{m.group(0)}' asserts sanctions exposure, but no verified claim shows a listed address")
                    continue
                named = [a for a in ADDRESS_IN_TEXT.findall(clause) if a not in ctx.listed_addresses]
                if named:
                    flag("unsupported_sanctions_exposure", clause,
                         f"address {named[0]} is described in sanctions terms but has no verified listing")
                    continue
    return flags
