"""Dual verification: reconcile the deterministic verifier with a hosted evaluator (Future AGI).

Neither side is treated as ground truth (E020 and E021 showed each one missing things the other caught):
* the deterministic verifier re-fetches cited evidence, but it can only check the wording it has rules for;
* the hosted evaluator reads the note against the supplied context, but it can accept language the evidence cannot
  support (E021: it passed "No sanctions violation indicated.") and its verdict depends on what context it was given.

Decision table (``reconcile``):

| deterministic | hosted        | status             | action                                                |
|---------------|---------------|--------------------|-------------------------------------------------------|
| pass          | pass          | agreed_pass        | present to the analyst                                |
| fail          | fail          | agreed_fail        | revise if a revision is left, otherwise abstain       |
| pass          | fail          | disputed           | revise if left, otherwise escalate with both reasons  |
| fail          | pass          | disputed           | keep the deterministic redaction; escalate            |
| any           | not run/error | deterministic_only | labelled OFFLINE MODE; deterministic gate only        |

The deterministic redaction always applies: a hosted pass never restores a statement the verifier removed. A disputed
case is never presented as verified; it goes to a named analyst with both reasons, as do all cases. The system never
decides the case.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

OFFLINE_LABEL = "Offline mode: deterministic verification only (no hosted evaluation in this run)"


@dataclass
class DualVerdict:
    status: str                      # agreed_pass | agreed_fail | disputed | deterministic_only
    action: str                      # present | revise | abstain | escalate
    label: str
    deterministic_passed: bool
    hosted_passed: bool | None
    hosted_eval_id: str | None = None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def reconcile(deterministic_report: dict, hosted: dict | None, *, revisions_left: int = 0,
              offline: bool = False) -> DualVerdict:
    det = bool(deterministic_report.get("passed"))
    det_reasons = [f"deterministic: {f.get('issue')}: {str(f.get('text', ''))[:160]}"
                   for f in deterministic_report.get("narrative_flags") or []]
    det_reasons += [f"deterministic: claim {r.get('claim_id')} {r.get('outcome')}"
                    for r in deterministic_report.get("removed_claims") or []]
    if offline or not hosted or not hosted.get("ok"):
        why = OFFLINE_LABEL if offline or not hosted else \
            f"Hosted evaluation unavailable ({str(hosted.get('error'))[:120]}); deterministic verification only"
        return DualVerdict("deterministic_only", "present" if det else ("revise" if revisions_left else "abstain"),
                           why, det, None, None, det_reasons)
    hp = bool(hosted.get("passed"))
    hosted_reason = f"hosted: {str(hosted.get('reason') or '')[:300]}"
    eid = hosted.get("eval_id")
    if det and hp:
        return DualVerdict("agreed_pass", "present", "Both verifiers passed this note", det, hp, eid, [])
    if not det and not hp:
        return DualVerdict("agreed_fail", "revise" if revisions_left else "abstain",
                           "Both verifiers failed this note", det, hp, eid, det_reasons + [hosted_reason])
    if det and not hp:
        return DualVerdict("disputed", "revise" if revisions_left else "escalate",
                           "Disputed: the hosted evaluator failed a note the deterministic verifier passed",
                           det, hp, eid, [hosted_reason])
    return DualVerdict("disputed", "escalate",
                       "Disputed: the hosted evaluator passed a note the deterministic verifier failed; "
                       "the deterministic redaction stands", det, hp, eid, det_reasons + [hosted_reason])
