"""Ready-to-send drafts. Filled by code from the traced payments; no AI wrote or can change a number here.

These hold full account numbers, so they are made on request and never stored or sent to the AI, Future AGI or anyone else."""
from __future__ import annotations

from src.payments.facts import Trail
from src.payments.ledger import naira


def drafts(trail: Trail, actions: list[dict]) -> list[dict]:
    L, out = trail.ledger, []
    stolen = [L.by_id[i] for i in trail.ids]
    report = "; ".join(f"{t.id}, {naira(t.amount)}, {t.at:%d %b %Y %H:%M:%S}" for t in stolen)
    todo = [a for a in actions if a["most"]]
    if todo:
        body = [f"Stolen payment reported by customer {trail.victim}: {report}.", ""]
        for a in todo:
            body.append(f"- {trail.account[a['account']]} ({a['account']}): {a['title']}. {a['why']}")
        out.append({"key": "hold", "title": "Hold request for your operations team", "text": "\n".join(body + ["", "Reviewed by: ____________  Time: ________"])})
    banks: dict[str, list] = {}
    sent: dict[str, int] = {}
    for tr in trail.traces.values():
        for m in tr.moves:
            if m["end"] == "bank":
                sent[m["txn"]] = max(sent.get(m["txn"], 0), m["stolen"])
    for i, most in sent.items():
        banks.setdefault(L.by_id[i].bank or "the receiving bank", []).append((L.by_id[i], most))
    for bank, rows in banks.items():
        body = [f"To the fraud desk, {bank}:", "", "One of our customers has reported stolen money, and part of it was sent to your bank. Please place a hold on the amounts below "
                "while we send the full dispute, and tell us if any of it has already moved.", ""]
        for t, most in rows:
            body.append(f"- Session ID {t.session or 'not in our file'}, account {t.credit}, {t.at:%d %b %Y %H:%M:%S}, payment of {naira(t.amount)}" + (", all of it from the report" if most == t.amount else f", of which up to {naira(most)} is from the report"))
        body += ["", f"Reported payment: {report}.", "The transaction records behind each line are ready to send.", "", "Regards,", "____________"]
        out.append({"key": "bank", "title": f"Recall request to {bank}", "text": "\n".join(body)})
    safe = sum(a["least"] for a in todo)
    out.append({"key": "customer", "title": "Update for the customer", "text":
                f"Hello, thank you for telling us quickly. We are sorry this happened. We have found the payment{'s' if len(stolen) != 1 else ''} you reported "
                f"({', '.join(naira(t.amount) for t in stolen)}) and are following where the money went. "
                + (f"Some of it is still in accounts we can act on, and we are reviewing holds now. " if safe else "Most of it has left our platform, so we are contacting the receiving bank. " if banks else "")
                + "We cannot promise the money will be recovered, but we will update you by ________. Please change your PIN now. We will never ask you for your PIN or an OTP."})
    return out
