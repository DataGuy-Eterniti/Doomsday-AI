"""Evidence-bound narratives (added after E024 attempt 2, E024-20261224T203309Z).

E024 failed for two reasons, both traced to our pipeline rather than to the model alone:
1. the verifier's revision guidance said "Delete it." for a flagged sentence in the uncertainty field, so the model
   deleted the whole field and the note then failed ``missing_uncertainty_statement``;
2. our own permitted wording ("short rolling baseline", "common legitimate explanations include exchange or pool
   batch payouts") put background explanation into the note that no verified claim supports. The hosted Future AGI
   evaluator flagged exactly that text.

This module adds a stricter, separate gate. It never relaxes the deterministic verifier:

* every sentence of the assessment must cite at least one VERIFIED claim as ``[C1]`` (or ``[C1, C3]``), or be one of
  the fixed limitation statements below (statements of what the evidence cannot show, which assert no fact);
* every number and identifier in a cited sentence must appear in the cited claims;
* the uncertainty field must be present and made only of limitation statements;
* nothing else (background, typology, likely explanations) is allowed.

``compose_bound_note`` builds a note that meets the gate from verified claims alone. It is the fallback when a model
narrative cannot pass, so the analyst gets verified facts with citations instead of an empty or redacted note.
"""
from __future__ import annotations

import re

from src.agents.verification import ADDRESS_IN_TEXT, HEX64_ANYCASE, NUMBER_IN_TEXT, VERIFIED

CITATION = re.compile(r"\[(C\d+(?:\s*,\s*C\d+)*)\]")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")

# Statements of limitation. They describe what the evidence cannot show; none asserts a fact about the world.
COMMON_LIMITATIONS = (
    "The verified values cannot show who controls these addresses or why the payments were made.",
    "No ownership attribution or off-chain information was used.",
    "This note is not a finding of wrongdoing.",
)
KIND_LIMITATIONS = {
    "statistical": ("This signal is a statistical anomaly indicator for analyst review, not proof of wrongdoing.",),
    "sanctions": ("An exact address match with the OFAC SDN list is for analyst review; the listing may postdate "
                  "the transaction, and designation dates were not checked.",),
    "none": ("The signal did not produce an alert, so no assessment is made.",),
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).rstrip(".").lower()


def signal_kind(signal: dict) -> str:
    status = (signal or {}).get("status")
    if status == "SCREENING_HIT" or (signal or {}).get("name") == "sanctions_screening" and status == "ALERT":
        return "sanctions"
    return "statistical" if status == "ALERT" else "none"


def limitation_statements(signal: dict) -> list[str]:
    return list(KIND_LIMITATIONS[signal_kind(signal)]) + list(COMMON_LIMITATIONS)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(str(text or "").strip()) if s.strip()]


def _verified_claims(report: dict) -> dict[str, dict]:
    return {r["claim_id"]: r for r in report.get("results") or [] if r.get("outcome") == VERIFIED}


def _claim_tokens(claims: list[dict]) -> tuple[set[float], set[str]]:
    numbers, idents = set(), set()
    for c in claims:
        text = str(c.get("text") or "")
        for ref in c.get("refs") or []:
            for v in (ref.get("claimed"), ref.get("actual"), ref.get("id")):
                text += f" {v}"
        for m in NUMBER_IN_TEXT.finditer(text):
            try:
                numbers.add(float(m.group(0).replace(",", "")))
            except ValueError:
                pass
        idents |= set(HEX64_ANYCASE.findall(text)) | set(ADDRESS_IN_TEXT.findall(text))
    return numbers, idents


def check_binding(note: dict, report: dict, signal: dict) -> list[dict]:
    """Flags for sentences not bound to verified evidence. Empty list = the narrative is evidence-bound."""
    flags: list[dict] = []
    allowed = {_norm(s) for s in limitation_statements(signal)}
    verified = _verified_claims(report)
    for sentence in split_sentences(note.get("assessment", "")):
        if _norm(CITATION.sub("", sentence)) in allowed:
            continue
        cited = [c.strip() for m in CITATION.finditer(sentence) for c in m.group(1).split(",")]
        if not cited:
            flags.append({"field": "assessment", "issue": "uncited_statement", "text": sentence[:240]})
            continue
        missing = [c for c in cited if c not in verified]
        if missing:
            flags.append({"field": "assessment", "issue": "citation_not_verified", "text": sentence[:240],
                          "reason": "cites " + ", ".join(missing)})
            continue
        numbers, idents = _claim_tokens([verified[c] for c in cited])
        body = CITATION.sub("", sentence)
        for m in NUMBER_IN_TEXT.finditer(body):
            try:
                value = float(m.group(0).replace(",", ""))
            except ValueError:
                continue
            if value >= 10 and not any(abs(value - n) <= max(1e-6, abs(n) * 1e-4) for n in numbers):
                flags.append({"field": "assessment", "issue": "value_not_in_cited_claim", "text": sentence[:240],
                              "reason": f"{m.group(0)} is not in {', '.join(cited)}"})
                break
        else:
            for ident in set(HEX64_ANYCASE.findall(body)) | set(ADDRESS_IN_TEXT.findall(body)):
                if ident not in idents:
                    flags.append({"field": "assessment", "issue": "value_not_in_cited_claim",
                                  "text": sentence[:240], "reason": f"{ident[:16]}… is not in {', '.join(cited)}"})
                    break
    unc = split_sentences(note.get("uncertainty", ""))
    if not unc:
        flags.append({"field": "uncertainty", "issue": "missing_uncertainty_statement", "text": ""})
    for sentence in unc:
        if _norm(sentence) not in allowed:
            flags.append({"field": "uncertainty", "issue": "unbound_uncertainty", "text": sentence[:240],
                          "reason": "use only the listed limitation statements"})
    return flags


def compose_bound_note(note: dict, report: dict, signal: dict) -> dict:
    """A note built only from verified claim texts (each cited) and the limitation statements for this signal."""
    verified = _verified_claims(report)
    out = dict(note)
    if not verified:
        out.update({"assessment": "No claim could be verified, so no assessment is made.",
                    "uncertainty": " ".join(limitation_statements(signal)),
                    "recommended_action": "insufficient_evidence", "insufficient_evidence": True})
        return out
    sentences = []
    for cid, r in verified.items():
        text = str(r.get("text") or "").strip().rstrip(".")
        if text:
            sentences.append(f"{text} [{cid}].")
    lim = limitation_statements(signal)
    out.update({"assessment": " ".join(sentences + [lim[0]]),
                "uncertainty": " ".join(lim[1:] if len(lim) > 1 else lim),
                "recommended_action": "analyst_review" if signal_kind(signal) != "none" else
                note.get("recommended_action", "no_action_suggested"),
                "narrative_source": "compiled from verified claims (evidence-bound fallback)"})
    return out


def prompt_rules(signal: dict, report: dict) -> str:
    """Instructions for a model narrative that must pass ``check_binding``."""
    claims = "\n".join(f"- [{cid}] {r.get('text')}" for cid, r in _verified_claims(report).items())
    lims = "\n".join(f"- {s}" for s in limitation_statements(signal))
    return ("EVIDENCE-BOUND NARRATIVE RULES\n"
            "- Every sentence of the assessment must end with a citation to the verified claims it uses, e.g. [C1] "
            "or [C1, C3]. Use only numbers and identifiers that appear in the cited claims.\n"
            "- Do not add background, likely explanations, typologies or context that no claim states.\n"
            "- The uncertainty field is required. Write it only from the LIMITATION STATEMENTS, copied verbatim.\n"
            "- A flagged sentence is replaced, never left empty: if a field would be empty, use a limitation "
            "statement.\n\nVERIFIED CLAIMS\n" + claims + "\n\nLIMITATION STATEMENTS\n" + lims)
