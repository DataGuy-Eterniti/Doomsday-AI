"""Read a payment company's transaction export. Money is counted in kobo (whole numbers), never in floats.

Nothing is written to disk. Account numbers and names stay in this process; the AI only ever sees short labels (A1, A2).
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

MAX_ROWS = 20_000
ALIASES = {
    "id": ("transaction_id", "txn_id", "trans_id", "reference", "id"),
    "at": ("date_time", "datetime", "transaction_date", "timestamp", "date"),
    "debit": ("debit_account_number", "debit_account", "from_account", "source_account"),
    "credit": ("credit_account_number", "credit_account", "to_account", "destination_account"),
    "amount": ("amount",), "status": ("status",), "type": ("transaction_type", "type", "code", "transaction_code"),
    "currency": ("currency",), "narration": ("narration", "description", "remarks"), "channel": ("channel",),
    "beneficiary": ("beneficiary_name", "credit_account_name"), "originator": ("originator_name", "debit_account_name"),
    "session": ("session_id", "nibss_session_id", "nip_session_id"), "fee": ("fee", "fees", "charge"),
    "before": ("balance_before", "opening_balance"), "after": ("balance_after", "closing_balance"),
    "bank": ("beneficiary_bank", "destination_bank", "receiving_bank"),
}
REQUIRED = ("id", "at", "debit", "credit", "amount", "status", "type")
KINDS = {  # what a transaction type means for the money. Anything not listed is "unknown" and is reported as such.
    "internal": ("P2P", "INTERNAL", "INTRA", "BOOK", "TRANSFER", "WALLET", "MERCHANT_PAY", "PAYMENT"),
    "bank": ("NIP_OUT", "NIP", "INTERBANK", "OUTWARD", "RTGS", "NEFT"),
    "inward": ("NIP_IN", "INWARD", "DEPOSIT", "CASH_IN", "SALARY_IN", "CARD_IN"),
    "cash": ("ATM", "CASH_OUT", "POS_CASH", "WITHDRAWAL", "AGENT_CASHOUT"),
    "spent": ("BILL", "AIRTIME", "DATA", "CARD", "POS", "BETTING", "ELECTRICITY"),
}
KIND = {code: kind for kind, codes in KINDS.items() for code in codes}
OK = {"SUCCESS", "SUCCESSFUL", "COMPLETED", "APPROVED", "00"}
WAITING = {"PENDING", "PROCESSING", "IN_PROGRESS"}
DATES = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M")


class LedgerError(ValueError):
    """The file cannot be used. The message is safe to show."""


@dataclass(frozen=True)
class Txn:
    n: int
    id: str
    at: datetime
    debit: str
    credit: str
    amount: int
    fee: int
    type: str
    kind: str
    status: str
    narration: str = ""
    channel: str = ""
    beneficiary: str = ""
    originator: str = ""
    session: str = ""
    bank: str = ""
    before: int | None = None
    after: int | None = None


@dataclass
class Ledger:
    txns: list[Txn]
    pending: list[Txn] = field(default_factory=list)
    skipped: int = 0  # failed or reversed rows: no money moved
    names: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.by_id = {t.id: t for t in self.txns}
        self.inside = {t.debit for t in self.txns if t.kind != "inward"} | {
            t.credit for t in self.txns if t.kind in ("internal", "inward")}

    @property
    def last(self) -> datetime:
        return max(t.at for t in self.txns)

    def scrub(self, text: str, limit: int = 140) -> str:
        """Narration without names, account numbers, phone numbers or e-mail addresses, for the AI."""
        for name in self._name_words():
            text = re.sub(rf"\b{re.escape(name)}\b", "[name]", text, flags=re.I)
        text = re.sub(r"\S+@\S+", "[email]", text)
        return re.sub(r"\+?\d[\d \-]{6,}\d", "[number]", text)[:limit]

    def _name_words(self) -> list[str]:
        if not hasattr(self, "_words"):
            self._words = sorted({w for n in self.names for w in re.findall(r"[^\W\d_]{3,}", n)}, key=len, reverse=True)
        return self._words


def kobo(text: str, row: int, what: str) -> int:
    t = re.sub(r"[₦,\s]|NGN", "", text or "")
    try:
        d = Decimal(t)
    except InvalidOperation as exc:
        raise LedgerError(f"Row {row}: {what} is not a number.") from exc
    if not d.is_finite() or d < 0 or d * 100 != (d * 100).to_integral_value() or d > 10**13:
        raise LedgerError(f"Row {row}: {what} is not a valid naira amount.")
    return int(d * 100)


def naira(k: int) -> str:
    whole, part = divmod(abs(k), 100)
    return f"{'-' if k < 0 else ''}₦{whole:,}" + (f".{part:02d}" if part else "")


def _when(text: str, row: int) -> datetime:
    t = (text or "").strip().rstrip("Z").split(".")[0]
    for f in DATES:
        try:
            return datetime.strptime(t, f)
        except ValueError:
            continue
    raise LedgerError(f"Row {row}: the date and time could not be read. Use a format like 2026-12-30 14:05:00.")


def read_csv(text: str) -> Ledger:
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    try:
        head = [re.sub(r"[^a-z0-9]+", "_", h.strip().lower()).strip("_") for h in next(rows)]
    except (StopIteration, csv.Error) as exc:
        raise LedgerError("The file is empty or is not a CSV.") from exc
    col = {k: next((head.index(a) for a in names if a in head), None) for k, names in ALIASES.items()}
    if missing := [ALIASES[k][0] for k in REQUIRED if col[k] is None]:
        raise LedgerError(f"The file has no column for: {', '.join(missing)}.")
    good, pending, names, seen, skipped = [], [], set(), set(), 0
    try:
        for n, r in enumerate(rows, start=2):
            if not any(c.strip() for c in r):
                continue
            if n > MAX_ROWS + 1:
                raise LedgerError(f"The file has more than {MAX_ROWS:,} rows. Export only the days you need.")
            g = lambda k: r[col[k]].strip() if col[k] is not None and col[k] < len(r) else ""  # noqa: B023,E731
            if g("currency") and g("currency").upper() not in ("NGN", "566"):
                raise LedgerError(f"Row {n}: only naira (NGN) is supported.")
            if not g("id") or not g("debit") or not g("credit"):
                raise LedgerError(f"Row {n}: the transaction ID or an account number is missing.")
            if g("id") in seen:
                raise LedgerError(f"Row {n}: transaction {g('id')} appears twice.")
            seen.add(g("id"))
            typ = re.sub(r"[^A-Z0-9]+", "_", g("type").upper()).strip("_")
            t = Txn(n=n, id=g("id"), at=_when(g("at"), n), debit=g("debit"), credit=g("credit"),
                    amount=kobo(g("amount"), n, "the amount"), fee=kobo(g("fee") or "0", n, "the fee"), type=typ,
                    kind=KIND.get(typ, "unknown"), status=g("status").upper(), narration=g("narration")[:200],
                    channel=g("channel")[:40], beneficiary=g("beneficiary")[:80], originator=g("originator")[:80],
                    session=g("session")[:60], bank=g("bank")[:60],
                    before=kobo(g("before"), n, "the balance before") if g("before") else None,
                    after=kobo(g("after"), n, "the balance after") if g("after") else None)
            names |= {x for x in (t.beneficiary, t.originator) if x}
            if t.status in OK:
                good.append(t)
            elif t.status in WAITING:
                pending.append(t)
            else:
                skipped += 1
    except csv.Error as exc:
        raise LedgerError("The file is not a valid CSV.") from exc
    if not good:
        raise LedgerError("The file has no successful transactions.")
    good.sort(key=lambda t: (t.at, t.n))
    return Ledger(good, pending, skipped, names)
