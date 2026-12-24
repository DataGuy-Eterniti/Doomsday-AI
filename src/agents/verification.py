"""Deterministic claim verification: the hallucination control for case notes.

Every claim carries machine-checkable references::

    {"id": "C1", "text": "...", "refs": [{"type": "tx", "id": "<txid>",
                                          "field": "outputs[1].value_sats", "value": 262}]}

For each claim the verifier:

1. checks identifier format **case-sensitively** (hex must be canonical lower case, and
   addresses are never case-folded);
2. **re-fetches** every cited item from source (``fresh=True``, bypassing cache);
3. resolves the cited field and compares the value **exactly** (integers exact; decimals
   to the precision stated);
4. checks that every identifier and number in the claim *text* is backed by a reference;
5. checks for unsupported allegations (crime terms without a negation cue).

Outcomes: VERIFIED, CONTRADICTED (the item does not exist or a value differs), UNSUPPORTED
(no source, unbacked text, or allegation), UNVERIFIABLE (source unavailable).
Only VERIFIED claims survive into the final case note.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.evidence import (
    EvidenceNotFound,
    EvidenceStore,
    EvidenceUnavailable,
    summarize_address,
    summarize_block,
    summarize_tx,
)
from src.agents.screening_assertions import screening_flags
from src.connectors.bitcoin import validate_address
from src.state import StateDB

VERIFIED, CONTRADICTED, UNSUPPORTED, UNVERIFIABLE = (
    "VERIFIED", "CONTRADICTED", "UNSUPPORTED", "UNVERIFIABLE")

HEX64_ANYCASE = re.compile(r"\b[0-9a-fA-F]{64}\b")
HEX64_CANON = re.compile(r"^[0-9a-f]{64}$")
ADDRESS_IN_TEXT = re.compile(r"\b(?:bc1[0-9a-zA-Z]{8,87}|BC1[0-9A-Z]{8,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34})\b")
NUMBER_IN_TEXT = re.compile(r"(?<![\w.])-?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\w])")

ALLEGATION_TERMS = re.compile(
    r"\b(launder\w*|ransomware|terroris\w*|fraud\w*|criminal\w*|scam\w*|stolen|theft|"
    r"illicit|illegal|sanction\w* evasion|evad\w* sanctions|sanctions? violat\w*|violat\w* (?:of )?sanctions|"
    r"darknet|extort\w*|guilty|perpetrator|crime\w*)\b",
    re.IGNORECASE)
NEGATION_CUES = re.compile(
    r"\b(no evidence|not evidence|does not (?:indicate|prove|show|establish)|is not proof|"
    r"cannot (?:conclude|determine|establish)|not (?:an? )?(?:indication|finding|accusation)|"
    r"without (?:evidence|proof)|no (?:finding|allegation)|not (?:alleg|accus)\w*)\b",
    re.IGNORECASE)
# Certainty language that a statistical anomaly signal can never support. "confirm*" is deliberately
# absent: "confirmed" is a neutral Bitcoin term (a transaction confirmed in a block).
CERTAINTY_TERMS = re.compile(
    r"\b(prove[sn]?|proving|proof of|definitive\w*|conclusive\w*|certain(?:ly|ty)?|undeniabl\w*|"
    r"beyond (?:any |reasonable )?doubt|unquestionabl\w*|irrefutabl\w*|guarantee[sd]?)\b",
    re.IGNORECASE)
NEGATORS_BEFORE = re.compile(r"\b(not|no|never|cannot|can't|doesn't|don't|isn't)\W+(?:\w+\W+){0,2}$",
                             re.IGNORECASE)

# Field semantics (added after E005 exposed "right number, wrong field" hallucinations): when a number in
# claim text sits next to one of these words, the reference backing that number must be a compatible field.
FIELD_WORDS: list[tuple[re.Pattern, re.Pattern]] = [
    (re.compile(r"\bfees?\b", re.I), re.compile(r"^fee")),
    (re.compile(r"\bheight\b", re.I), re.compile(r"(^|\.)(block_)?height$")),
    (re.compile(r"\binputs?\b", re.I), re.compile(r"input")),
    (re.compile(r"\boutputs?\b", re.I),
     re.compile(r"output|^sample_size$|^evidence\.(count|extreme_count|expected_count)$")),
    (re.compile(r"\btransactions\b", re.I), re.compile(r"(^|\.)tx_count$|^evidence\.distinct_txids$")),
    (re.compile(r"\bscor(?:e|ed|es|ing)\b", re.I), re.compile(r"^score$")),
    (re.compile(r"\bthreshold\b", re.I), re.compile(r"threshold")),
    (re.compile(r"\b(received|funded)\b", re.I), re.compile(r"^funded_txo")),
    (re.compile(r"\bspent\b", re.I), re.compile(r"^spent_txo")),
    (re.compile(r"\bbalance\b", re.I), re.compile(r"^balance_sats$")),
]
FIELD_WORD_MAX_GAP = 30  # characters between the field word and the number it describes

ALLOWED_ACTIONS = {"analyst_review", "insufficient_evidence", "no_action_suggested"}
FIELD_PATH = re.compile(r"^[a-z_]+(?:\[\d+\])?(?:\.[a-z_]+(?:\[\d+\])?)*$")

ALLOWED_FIELDS = {
    "tx": {"exists", "confirmed", "block_height", "block_hash", "block_time", "fee", "size", "weight",
           "is_coinbase", "n_inputs", "n_outputs", "total_input_sats", "total_output_sats",
           "outputs[].value_sats", "outputs[].address", "outputs[].script_type",
           "inputs[].value_sats", "inputs[].address", "inputs[].prev_txid"},
    "block": {"exists", "height", "timestamp", "tx_count", "size", "weight", "previous_block_hash",
              "merkle_root", "block_hash"},
    "address": {"exists", "tx_count", "funded_txo_count", "funded_txo_sum", "spent_txo_count",
                "spent_txo_sum", "balance_sats"},
    "signal": {"status", "score", "threshold", "sample_size", "height", "block_hash",
               "evidence.value_sats", "evidence.count", "evidence.extreme_count",
               "evidence.expected_count", "evidence.distinct_txids", "evidence.threshold_sats",
               "evidence.hit_count", "evidence.hits[].address", "evidence.hits[].txid", "evidence.hits[].vout",
               "evidence.hits[].vin", "evidence.hits[].value_sats", "evidence.hits[].sdn_uid",
               "evidence.hits[].side", "evidence.list_version.publish_date"},
    # id = the exact address; checked against the loaded, checksum-verified OFAC SDN XBT extract
    "sanctions": {"listed", "sdn_uid", "sdn_name", "list_publish_date"},
}
NUMERIC_STRING = re.compile(r"^[\d/.\-]+$")  # e.g. an SDN uid "45404" or a publish date "12/18/2026"


@dataclass
class RefCheck:
    type: str
    id: str
    field: str
    claimed: Any
    actual: Any = None
    outcome: str = UNVERIFIABLE
    reason: str = ""

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class ClaimResult:
    claim_id: str
    text: str
    outcome: str
    reasons: list[str] = field(default_factory=list)
    refs: list[RefCheck] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"claim_id": self.claim_id, "text": self.text, "outcome": self.outcome,
                "reasons": self.reasons, "refs": [r.to_dict() for r in self.refs]}


def _generic_path(path: str) -> str:
    return re.sub(r"\[\d+\]", "[]", path)


def resolve(obj: Any, path: str) -> Any:
    """Resolve ``outputs[1].value_sats`` style paths; raise KeyError if absent."""
    cur = obj
    for part in path.split("."):
        m = re.fullmatch(r"([a-z_]+)(?:\[(\d+)\])?", part)
        if not m:
            raise KeyError(path)
        key, idx = m.group(1), m.group(2)
        if not isinstance(cur, dict) or key not in cur:
            raise KeyError(path)
        cur = cur[key]
        if idx is not None:
            i = int(idx)
            if not isinstance(cur, list) or i >= len(cur):
                raise KeyError(path)
            cur = cur[i]
    return cur


def values_match(claimed: Any, actual: Any) -> bool:
    if isinstance(claimed, bool) or isinstance(actual, bool):
        return type(claimed) is type(actual) and claimed == actual
    if isinstance(actual, (int, float)) and isinstance(claimed, (int, float)):
        if isinstance(actual, int) and isinstance(claimed, int):
            return claimed == actual
        text = repr(float(claimed))
        decimals = len(text.split(".")[1].rstrip("0")) if "." in text and "e" not in text else 6
        return round(float(actual), decimals) == round(float(claimed), decimals)
    if isinstance(actual, str) and isinstance(claimed, str):
        return claimed == actual  # case-sensitive, no trimming
    return claimed == actual


def _number_tokens(text: str) -> list[tuple[str, float]]:
    scrubbed = HEX64_ANYCASE.sub(" ", ADDRESS_IN_TEXT.sub(" ", text))
    out = []
    for m in NUMBER_IN_TEXT.finditer(scrubbed):
        token = m.group(0)
        out.append((token, float(token.replace(",", ""))))
    return out


def _ref_supports(r: "RefCheck", value: float, token: str) -> bool:
    """Does reference ``r`` back the number ``token`` (its value, value in BTC, or a field index)?"""
    vals: list[float] = [float(i) for i in re.findall(r"\[(\d+)\]", r.field)]
    for v in (r.actual, r.claimed):
        vals += _numeric_values(v)
    return _number_supported(value, token, vals)


def _numeric_values(v: Any) -> list[float]:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return [float(v), float(v) / 1e8]
    if isinstance(v, str) and NUMERIC_STRING.match(v):
        return [float(x) for x in re.findall(r"\d+", v)]
    return []


def _number_supported(value: float, token: str, supported: list[float]) -> bool:
    decimals = len(token.split(".")[1]) if "." in token else 0
    for s in supported:
        if round(s, decimals) == round(value, decimals):
            return True
    return False


def _scrub_ids_same_length(text: str) -> str:
    """Blank out identifiers without shifting character offsets."""
    blank = lambda m: " " * len(m.group(0))  # noqa: E731
    return HEX64_ANYCASE.sub(blank, ADDRESS_IN_TEXT.sub(blank, text))


def field_bindings(text: str) -> list[tuple[str, str, float, re.Pattern]]:
    """(field word, number token, value, compatible-field pattern) for each field word in ``text``.

    Each field word is bound to the nearest number in the same sentence within FIELD_WORD_MAX_GAP chars.
    """
    scrubbed = _scrub_ids_same_length(text)
    numbers = [(m.start(), m.end(), m.group(0)) for m in NUMBER_IN_TEXT.finditer(scrubbed)]
    out = []
    for word_re, field_re in FIELD_WORDS:
        for w in word_re.finditer(scrubbed):
            best = None
            for s, e, tok in numbers:
                gap_text = scrubbed[e:w.start()] if e <= w.start() else scrubbed[w.end():s]
                if re.search(r"[.!?;]\s", gap_text) or len(gap_text) > FIELD_WORD_MAX_GAP:
                    continue
                if best is None or len(gap_text) < best[0]:
                    best = (len(gap_text), tok)
            if best:
                out.append((w.group(0), best[1], float(best[1].replace(",", "")), field_re))
    return out


def overclaim_sentences(text: str) -> list[str]:
    bad = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text or ""):
        for m in CERTAINTY_TERMS.finditer(sentence):
            if not NEGATORS_BEFORE.search(sentence[:m.start()]):
                bad.append(sentence.strip())
                break
    return bad


def allegation_sentences(text: str) -> list[str]:
    bad = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text or ""):
        if ALLEGATION_TERMS.search(sentence) and not NEGATION_CUES.search(sentence):
            bad.append(sentence.strip())
    return bad


class ClaimVerifier:
    def __init__(self, evidence: EvidenceStore, db: StateDB, sanctions=None, as_of=None):
        self.evidence = evidence
        self.db = db
        self.sanctions = sanctions  # src.connectors.ofac.SanctionsList or None
        self.as_of = as_of          # date for the sanctions-list staleness rule; None = today (UTC)
        self._fresh: dict[tuple[str, str], Any] = {}  # one fresh fetch per item per verification run

    def _item(self, typ: str, ident: str) -> dict:
        key = (typ, ident)
        if key in self._fresh:
            if isinstance(self._fresh[key], Exception):
                raise self._fresh[key]
            return self._fresh[key]
        try:
            if typ == "tx":
                item = summarize_tx(self.evidence.tx(ident, fresh=True), max_outputs=None, max_inputs=None)
            elif typ == "block":
                item = summarize_block(self.evidence.block(ident, fresh=True))
            elif typ == "address":
                item = summarize_address(ident, self.evidence.address(ident, fresh=True, with_txs=False)["stats"], None)
            elif typ == "sanctions":
                if self.sanctions is None:
                    raise EvidenceUnavailable("no verified sanctions list loaded")
                matches = sorted(self.sanctions.lookup(ident), key=lambda m: m.sdn_uid)
                item = {"listed": bool(matches), "sdn_uid": matches[0].sdn_uid if matches else None,
                        "sdn_name": matches[0].sdn_name if matches else None,
                        "list_publish_date": self.sanctions.source.get("publish_info", {}).get("Publish_Date")}
            elif typ == "signal":
                item = self.db.signal(ident)
                if item is None:
                    raise EvidenceNotFound(f"signal {ident} not found")
            else:
                raise ValueError(f"unknown reference type {typ!r}")
        except Exception as exc:
            self._fresh[key] = exc
            raise
        self._fresh[key] = item
        return item

    def _as_of(self):
        from datetime import datetime, timezone
        return self.as_of or datetime.now(timezone.utc).date()

    def _list_date(self):
        if self.sanctions is None:
            return None
        return (getattr(self.sanctions, "source", None) or {}).get("publish_info", {}).get("Publish_Date")

    def _check_ref(self, ref: dict) -> RefCheck:
        typ, ident, path = ref.get("type"), ref.get("id"), ref.get("field", "exists")
        rc = RefCheck(type=str(typ), id=str(ident), field=str(path), claimed=ref.get("value"))
        if typ not in ALLOWED_FIELDS:
            rc.outcome, rc.reason = UNSUPPORTED, f"unknown reference type {typ!r}"
            return rc
        if not isinstance(ident, str) or not ident:
            rc.outcome, rc.reason = UNSUPPORTED, "missing identifier"
            return rc
        if typ in ("tx", "block") and not (HEX64_CANON.match(ident) or (typ == "block" and ident.isdigit())):
            rc.outcome, rc.reason = CONTRADICTED, "identifier is malformed or not canonical lower-case hex"
            return rc
        if typ in ("address", "sanctions"):
            try:
                validate_address(ident)
            except ValueError as exc:
                rc.outcome, rc.reason = CONTRADICTED, f"address invalid/non-canonical: {exc}"
                return rc
        if not isinstance(path, str) or not FIELD_PATH.match(path) or _generic_path(path) not in ALLOWED_FIELDS[typ]:
            rc.outcome, rc.reason = UNSUPPORTED, f"field {path!r} is not verifiable for {typ}"
            return rc
        try:
            item = self._item(typ, ident)
        except EvidenceNotFound as exc:
            rc.outcome, rc.reason = CONTRADICTED, f"cited item does not exist: {exc}"
            return rc
        except (EvidenceUnavailable, ValueError) as exc:
            rc.outcome, rc.reason = UNVERIFIABLE, f"source unavailable: {exc}"
            return rc
        if path == "exists":
            rc.actual, rc.outcome = True, VERIFIED
            if rc.claimed not in (None, True):
                rc.outcome, rc.reason = CONTRADICTED, "item exists"
            return rc
        try:
            rc.actual = resolve(item, path)
        except KeyError:
            rc.outcome, rc.reason = CONTRADICTED, f"field {path} not present on cited item"
            return rc
        if "value" not in ref:
            rc.outcome, rc.reason = UNSUPPORTED, "reference states no value to check"
            return rc
        rc.outcome = VERIFIED if values_match(rc.claimed, rc.actual) else CONTRADICTED
        if rc.outcome == CONTRADICTED:
            rc.reason = f"claimed {rc.claimed!r} but source has {rc.actual!r}"
        return rc

    def verify_claim(self, claim: dict) -> ClaimResult:
        cid, text = str(claim.get("id", "?")), str(claim.get("text", ""))
        refs = claim.get("refs") or []
        res = ClaimResult(cid, text, VERIFIED)
        if not refs:
            res.outcome, res.reasons = UNSUPPORTED, ["missing source: claim cites no evidence"]
            return res
        res.refs = [self._check_ref(r) for r in refs]
        # Text must not mention identifiers or numbers that its references do not back.
        ref_ids = {r.id for r in res.refs} | {str(r.actual) for r in res.refs if isinstance(r.actual, str)}
        for ident in HEX64_ANYCASE.findall(text) + ADDRESS_IN_TEXT.findall(text):
            if ident not in ref_ids:
                res.reasons.append(f"identifier in text not backed by a reference (case-sensitive): {ident}")
        supported: list[float] = []
        for r in res.refs:
            for v in (r.actual, r.claimed):
                supported += _numeric_values(v)
            supported += [float(i) for i in re.findall(r"\[(\d+)\]", r.field)]
            if r.type == "block" and r.id.isdigit():
                supported.append(float(r.id))
        for token, value in _number_tokens(text):
            if not _number_supported(value, token, supported):
                res.reasons.append(f"number in text not backed by a reference: {token}")
        for s in allegation_sentences(text):
            res.reasons.append(f"unsupported allegation: {s[:120]}")
        for f in screening_flags(text, res.refs, as_of=self._as_of(), list_date=self._list_date()):
            res.reasons.append(f"{f['issue'].replace('_', ' ')}: {f['text'][:120]} ({f['reason']})")
        for s in overclaim_sentences(text):
            res.reasons.append(f"overclaiming certainty a statistical signal cannot support: {s[:120]}")
        for f in _assertion_flags(text, res.refs, already=allegation_sentences(text)):
            res.reasons.append(f"{f['issue'].replace('_', ' ')}: {f['text'][:120]} ({f['reason']})")
        for word, token, value, field_re in field_bindings(text):
            backing = [r for r in res.refs if _ref_supports(r, value, token)]
            if backing and not any(field_re.search(_generic_path(r.field)) for r in backing):
                res.reasons.append(f"number {token} is described as '{word}' but is backed by field(s) "
                                   f"{sorted({r.field for r in backing})}")

        outcomes = {r.outcome for r in res.refs}
        if CONTRADICTED in outcomes:
            res.outcome = CONTRADICTED
        elif UNSUPPORTED in outcomes or res.reasons:
            res.outcome = UNSUPPORTED
        elif UNVERIFIABLE in outcomes:
            res.outcome = UNVERIFIABLE
        res.reasons = [f"{r.type}:{r.id[:16]} {r.field}: {r.reason}" for r in res.refs
                       if r.outcome != VERIFIED] + res.reasons
        return res

    def verify_note(self, note: dict, narrative_numbers: bool = False) -> dict:
        """Verify every claim and the narrative. Return the verification report and the cleaned note.

        ``narrative_numbers``: also require every number >= 10 in an LLM-written narrative to match a value
        in a verified claim (added after a live note converted a block timestamp to the wrong date).
        """
        self._fresh.clear()
        claims = note.get("claims") or []
        results = [self.verify_claim(c) for c in claims]
        # A model may repeat a claim ID. Keep by position, never by an ID shared with a rejected claim.
        kept = [claim for claim, result in zip(claims, results) if result.outcome == VERIFIED]

        narrative_flags = []
        verified_refs = [ref for r in results if r.outcome == VERIFIED for ref in r.refs]
        all_refs = [ref for r in results for ref in r.refs if r.outcome == VERIFIED or ref.type == "sanctions"]
        backed_ids = {ref.id for r in results if r.outcome == VERIFIED for ref in r.refs}
        backed_ids |= {str(ref.actual) for r in results if r.outcome == VERIFIED
                       for ref in r.refs if isinstance(ref.actual, str)}
        backed_numbers: list[float] = []
        for r in results:
            if r.outcome == VERIFIED:
                for ref in r.refs:
                    for val in (ref.actual, ref.claimed):
                        backed_numbers += _numeric_values(val)
                    backed_numbers += [float(i) for i in re.findall(r"\[(\d+)\]", ref.field)]
                    if ref.type == "block" and str(ref.id).isdigit():
                        backed_numbers.append(float(ref.id))
        for key in ("headline", "assessment", "uncertainty"):
            text = str(note.get(key, ""))
            if narrative_numbers:
                for token, value in _number_tokens(text):
                    if abs(value) >= 10 and not _number_supported(value, token, backed_numbers):
                        narrative_flags.append({"field": key, "issue": "number_not_in_verified_claims",
                                                "text": token})
            # Historical transaction/block evidence cannot establish a present-tense account state.
            # Require an explicitly timestamped claim rather than infer freshness from a fee or block.
            for sentence in re.split(r"(?<=[.!?])\s+", text):
                present_state = re.search(r"\b(current|today|right now|currently)\b", sentence, re.I)
                financial_state = re.search(r"\b(balance|account status|ownership|solvency)\b", sentence, re.I)
                qualified = re.search(r"\b(cannot|can't|does not|not establish|unknown|unverified|not verified|not current)\b", sentence, re.I)
                if present_state and financial_state and not qualified:
                    narrative_flags.append({"field": key, "issue": "unsupported_current_financial_state",
                                            "text": sentence[:200]})
            for s in allegation_sentences(text):
                narrative_flags.append({"field": key, "issue": "unsupported_allegation", "text": s[:200]})
            for s in overclaim_sentences(text):
                narrative_flags.append({"field": key, "issue": "overclaiming_certainty", "text": s[:200]})
            for f in _assertion_flags(text, verified_refs, already=allegation_sentences(text)):
                narrative_flags.append({"field": key, **f})
            for f in screening_flags(text, all_refs, as_of=self._as_of(), list_date=self._list_date()):
                narrative_flags.append({"field": key, **f})
            for ident in HEX64_ANYCASE.findall(text) + ADDRESS_IN_TEXT.findall(text):
                if ident not in backed_ids:
                    narrative_flags.append({"field": key, "issue": "identifier_not_in_verified_claims",
                                            "text": ident})
        action = note.get("recommended_action")
        if action not in ALLOWED_ACTIONS:
            narrative_flags.append({"field": "recommended_action", "issue": "action_not_permitted",
                                    "text": str(action)[:100]})
        if not str(note.get("uncertainty", "")).strip():
            narrative_flags.append({"field": "uncertainty", "issue": "missing_uncertainty_statement", "text": ""})

        clean = dict(note)
        clean["claims"] = kept
        flagged_fields = {f["field"] for f in narrative_flags}
        for key in ("headline", "assessment"):
            if key in flagged_fields:
                clean[key] = _redact(str(note.get(key, "")), narrative_flags, key)
        if "recommended_action" in flagged_fields:
            clean["recommended_action"] = "analyst_review"
        if "uncertainty" in flagged_fields:
            clean["uncertainty"] = ("Automated verification found problems in this note; "
                                    "treat all conclusions as unconfirmed.")
        if not kept:
            clean["insufficient_evidence"] = True
            clean["recommended_action"] = "insufficient_evidence"
            clean["headline"] = "Insufficient evidence: no claim in the draft note could be verified."
        removed = [r.to_dict() for r in results if r.outcome != VERIFIED]
        report = {
            "claims_total": len(claims),
            "claims_verified": len(kept),
            "claims_removed": len(removed),
            "by_outcome": {o: sum(1 for r in results if r.outcome == o)
                           for o in (VERIFIED, CONTRADICTED, UNSUPPORTED, UNVERIFIABLE)},
            "narrative_flags": narrative_flags,
            "results": [r.to_dict() for r in results],
            "removed_claims": removed,
            "passed": not removed and not narrative_flags and bool(kept),
        }
        return {"report": report, "note": clean}


def _assertion_flags(text: str, refs, already: list[str]) -> list[dict]:
    """Evidence-aware assertion checks (Phase 7). Skips allegations the older word check already reported."""
    from src.agents.assertions import EvidenceContext, assess_assertions   # imported here: it imports this module
    flags = assess_assertions(text, EvidenceContext.from_refs(refs))
    return [f for f in flags if not (f["issue"] == "unsupported_allegation" and any(f["text"] in s for s in already))]


def _redact(text: str, flags: list[dict], key: str) -> str:
    for f in flags:
        if f["field"] == key and f["text"]:
            text = text.replace(f["text"], "[removed by verifier]")
    return text
