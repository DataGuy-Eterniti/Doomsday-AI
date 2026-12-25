"""Accessible case titles, descriptions and status tones for investigation cards.

Display only: signal identifiers, statuses and thresholds in the engine are unchanged, and the original identifiers
stay available under "Evidence details". Titles describe what the signal measured; none of them asserts fraud,
impersonation, money laundering or any other criminal activity. A result that is not an alert never gets an alert
title or an alert colour.
"""
from __future__ import annotations

ALERT_STATUSES = ("ALERT", "SCREENING_HIT")

# (signal name, status) -> title. Only ALERT / SCREENING_HIT map to a review-style title.
ALERT_TITLES = {
    "repeated_amounts": "Suspicious Transaction Pattern",
    "empirical_digit_profile": "Unusual Transaction Distribution",
    "amount_outliers": "Unusual Transaction Amounts",
    "sanctions_screening": "Sanctions Exposure Alert",
}
ROUTINE_TITLE = "Routine Transaction Screening"
INSUFFICIENT_TITLE = "Screening with Insufficient Data"

MEASURES = {
    "repeated_amounts": "how often the same payment amount recurs, compared with recent reference blocks",
    "empirical_digit_profile": "the leading-digit distribution of payment amounts, compared with recent reference blocks",
    "amount_outliers": "how far payment amounts sit from the recent reference distribution",
    "sanctions_screening": "input and output addresses against addresses published on the OFAC SDN list",
}


def case_title(signal: dict) -> str:
    name, status = (signal or {}).get("name", ""), (signal or {}).get("status", "")
    if status in ALERT_STATUSES:
        return ALERT_TITLES.get(name, "Transaction Alert for Review")
    if status == "INSUFFICIENT_EVIDENCE":
        return INSUFFICIENT_TITLE
    return ROUTINE_TITLE


def screening_status(signal: dict) -> dict:
    status = (signal or {}).get("status", "")
    if status == "SCREENING_HIT":
        return {"key": "alert", "tone": "warn", "label": "Screening match · needs review"}
    if status == "ALERT":
        return {"key": "alert", "tone": "warn", "label": "Alert · needs review"}
    if status == "INSUFFICIENT_EVIDENCE":
        return {"key": "insufficient", "tone": "neutral", "label": "Insufficient data · no assessment"}
    return {"key": "normal", "tone": "ok", "label": "Routine screening · no alert"}


def case_description(signal: dict, height=None, sdn_matches: int | None = None) -> str:
    name, status = (signal or {}).get("name", ""), (signal or {}).get("status", "")
    block = f"block {height:,}" if isinstance(height, int) else "this block"
    measure = MEASURES.get(name, "a statistical property of the block's payments")
    if status == "SCREENING_HIT":
        n = f"{sdn_matches} address{'es' if sdn_matches != 1 else ''}" if sdn_matches else "Addresses"
        return (f"{n} in {block} exactly match addresses published on the OFAC SDN list. A match is for analyst "
                "review; the listing may postdate the transaction and it is not a finding of wrongdoing.")
    if status == "ALERT":
        return (f"Screening of {block} measured {measure}, and the result exceeded the alert threshold. This is an "
                "anomaly indicator for analyst review, not evidence of wrongdoing.")
    if status == "INSUFFICIENT_EVIDENCE":
        return f"Screening of {block} could not assess {measure}: there was not enough reference data."
    return f"Screening of {block} measured {measure} and found nothing above the alert threshold."


def evidence_status(ver: dict) -> dict:
    """Tone of the claim-evidence count alone (green all verified, amber partly unverifiable, red any rejected)."""
    total, ok = ver.get("claims_total") or 0, ver.get("claims_verified") or 0
    outcomes = {r.get("outcome") for r in ver.get("results") or []}
    rejected = bool(outcomes & {"CONTRADICTED", "UNSUPPORTED"}) or bool(ver.get("claims_removed"))
    if total and ok == total:
        tone, label = "ok", "all evidence verified"
    elif rejected:
        tone, label = "bad", "some evidence rejected"
    elif total:
        tone, label = "warn", "some evidence unverifiable"
    else:
        tone, label = "neutral", "no claims"
    return {"verified": ok, "total": total, "tone": tone, "label": label}


def narrative_status(ver: dict, note: dict | None = None) -> dict:
    flags = ver.get("narrative_flags") or []
    dv = (note or {}).get("dual_verification") or {}
    if flags:
        return {"tone": "bad", "label": f"Narrative rejected · {len(flags)} statement{'s' if len(flags) != 1 else ''}"}
    if not ver.get("passed"):
        return {"tone": "bad", "label": "Narrative not verified"}
    if dv.get("status") in ("disputed", "agreed_fail"):
        return {"tone": "warn", "label": f"Narrative {dv['status'].replace('_', ' ')} (dual check)"}
    return {"tone": "ok", "label": "Narrative verified"}


def review_status(status: str) -> dict:
    if status == "pending":
        return {"tone": "warn", "label": "Awaiting analyst review"}
    if status in ("approved", "dismissed"):
        return {"tone": "neutral", "label": f"Analyst decision: {status}"}
    return {"tone": "neutral", "label": str(status)}


def referenced_ids(ver: dict, limit: int = 8) -> dict:
    txs, addrs = [], []
    for r in ver.get("results") or []:
        for ref in r.get("refs") or []:
            bucket = txs if ref.get("type") == "tx" else addrs if ref.get("type") == "address" else None
            if bucket is not None and ref.get("id") and ref["id"] not in bucket:
                bucket.append(str(ref["id"]))
    return {"txids": txs[:limit], "txids_more": max(0, len(txs) - limit),
            "addresses": addrs[:limit], "addresses_more": max(0, len(addrs) - limit)}


def card_view(case: dict, signal: dict, href: str, graph: dict | None = None, description: str | None = None,
              title: str | None = None) -> dict:
    note, ver = case.get("note") or {}, case.get("verification") or {}
    height = note.get("height") if note.get("height") is not None else (signal or {}).get("height")
    sdn = ((graph or {}).get("counts") or {}).get("sdn_matches")
    return {
        "case_id": case["case_id"], "href": href,
        "title": title or case_title(signal),
        "description": description or case_description(signal, height, sdn),
        "screening": screening_status(signal), "evidence": evidence_status(ver),
        "narrative": narrative_status(ver, note), "review": review_status(case.get("status", "")),
        "date": str(case.get("created_at") or "")[:10], "chain": "Bitcoin", "height": height,
        "demo": bool(note.get("demonstration")), "hosted": bool(note.get("dual_verification")),
        "ids": {"case_id": case["case_id"], "signal_id": case.get("signal_id") or (signal or {}).get("signal_id"),
                "signal": (signal or {}).get("name"), "signal_status": (signal or {}).get("status"),
                "block_hash": case.get("block_hash") or note.get("block_hash"), **referenced_ids(ver)},
    }
