"""Observable local Future AGI checks after the authoritative deterministic verification gate."""
from __future__ import annotations

import json
import os
from decimal import Decimal


def canonical_value(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(Decimal(str(value)).normalize())
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def evaluate_investigation(note: dict, report: dict) -> dict:
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    try:
        from fi.evals import evaluate
        references, numbers = [], []
        for claim in report["results"]:
            for ref in claim["refs"]:
                score = evaluate("equals", engine="local", output=canonical_value(ref["claimed"]),
                                 expected_output=canonical_value(ref["actual"]), config={"case_sensitive": True})
                row = {"claim_id": claim["claim_id"], "type": ref["type"], "field": ref["field"],
                       "score": score.score, "status": score.status, "source_outcome": ref["outcome"]}
                references.append(row)
                if isinstance(ref["claimed"], (int, float)) and not isinstance(ref["claimed"], bool):
                    numbers.append(row)
        should_abstain = report["claims_verified"] == 0
        abstention = evaluate("equals", engine="local", output=str(bool(note.get("insufficient_evidence"))).lower(),
                              expected_output=str(should_abstain).lower(), config={"case_sensitive": True})
        return {"engine": "Future AGI local", "status": "completed", "hosted_trace_receipt": False,
                "reference_value_checks": references, "numerical_value_checks": numbers,
                "abstention_consistency": abstention.score,
                "unsupported_claims": report["claims_removed"], "narrative_flags": report["narrative_flags"],
                "limitations": "Equality complements source verification; matching null values do not establish source support. Abstention is checked against verified-claim availability, not independent ground truth."}
    except Exception as exc:
        return {"engine": "Future AGI local", "status": "unavailable", "error_type": type(exc).__name__,
                "hosted_trace_receipt": False}
