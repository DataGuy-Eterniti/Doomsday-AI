"""Follow stolen money through accounts, and account for every kobo.

Once stolen money is mixed with other money in an account, no one can see which naira is which. A counting rule decides.
Three standard rules are run side by side:
  fifo    first money in is the first money out
  lifo    last money in is the first money out
  shares  every payment out carries the same share of stolen money as the account holds
What all three agree on is safe to act on. Where they differ, the officer is told, not left to guess.

For every rule: held + left for other banks + cash + spent + fees + returned + unexplained = stolen. Always, to the kobo.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from src.payments.ledger import Ledger, LedgerError, Txn

RULES = ("fifo", "lifo", "shares")
RULE_NAMES = {"fifo": "First in, first out", "lifo": "Last in, first out", "shares": "Equal shares"}
ENDS = ("bank", "cash", "spent", "fees", "returned", "unrecorded", "unknown")
Piece = tuple[int, bool]  # amount, stolen?


class Pot:
    """The money in one account under one rule."""

    def __init__(self, rule: str):
        self.rule, self.q, self.total, self.stolen = rule, deque(), 0, 0

    def add(self, pieces: list[Piece], first: bool = False) -> None:
        for amount, bad in reversed(pieces) if first else pieces:
            if not amount:
                continue
            self.total += amount
            self.stolen += amount if bad else 0
            if self.rule != "shares":
                (self.q.appendleft if first else self.q.append)((amount, bad))

    def take(self, amount: int) -> list[Piece]:
        amount = min(amount, self.total)
        if self.rule == "shares":
            bad = amount * self.stolen // self.total if self.total else 0
            out = [(bad, True), (amount - bad, False)]
        else:
            out, need = [], amount
            while need:
                a, bad = self.q.popleft() if self.rule == "fifo" else self.q.pop()
                use = min(a, need)
                if use < a:
                    (self.q.appendleft if self.rule == "fifo" else self.q.append)((a - use, bad))
                out.append((use, bad))
                need -= use
        self.total -= amount
        self.stolen -= sum(a for a, bad in out if bad)
        return [p for p in out if p[0]]


def stolen_in(pieces: list[Piece]) -> int:
    return sum(a for a, bad in pieces if bad)


@dataclass
class Trace:
    rule: str
    total: int
    held: dict[str, int] = field(default_factory=dict)
    ends: dict[str, int] = field(default_factory=lambda: dict.fromkeys(ENDS, 0))
    moves: list[dict] = field(default_factory=list)  # every payment that carried stolen money
    gaps: list[dict] = field(default_factory=list)

    @property
    def counted(self) -> int:
        return sum(self.held.values()) + sum(self.ends.values())

    @property
    def balances(self) -> bool:
        return self.counted == self.total


def _openings(ledger: Ledger) -> dict[str, int]:
    """Each account's balance before the file starts: its first known balance less what the file had already paid in."""
    paid, out = defaultdict(int), {}
    for t in ledger.txns:
        if t.debit in ledger.inside and t.debit not in out and t.kind != "inward":
            if t.before is not None:
                out[t.debit] = max(0, t.before - paid[t.debit])
            else:
                paid[t.debit] -= t.amount + t.fee
        if t.kind in ("internal", "inward"):
            paid[t.credit] += t.amount
    return out


def follow(ledger: Ledger, stolen: list[str], rule: str) -> Trace:
    """Run one counting rule over the whole file. ``stolen`` are the reported transactions."""
    ids = set(stolen)
    victims = {ledger.by_id[i].debit for i in ids}
    pots: dict[str, Pot] = defaultdict(lambda: Pot(rule))
    for account, amount in _openings(ledger).items():
        pots[account].add([(amount, False)])
    tr = Trace(rule, sum(ledger.by_id[i].amount for i in ids))

    def end(where: str, amount: int, t: Txn) -> None:
        if amount:
            tr.ends[where] += amount

    for t in ledger.txns:
        if t.kind == "inward":
            pots[t.credit].add([(t.amount, False)])
            continue
        pot = pots[t.debit]
        if t.before is not None and t.before != pot.total:
            # The file is missing a payment on this account. Say so; never guess where the money went.
            if t.before > pot.total:
                pot.add([(t.before - pot.total, False)])
            else:
                lost = pot.total - t.before
                bad = stolen_in(pot.take(lost))
                end("unrecorded", bad, t)
                if bad:
                    tr.gaps.append({"account": t.debit, "before": t.id, "amount": lost, "stolen": bad})
        if pot.total < t.amount + t.fee:
            pot.add([(t.amount + t.fee - pot.total, False)])  # balance not in the file: treat the rest as ordinary money
        pieces = pot.take(t.amount)
        if t.id in ids:
            if (extra := stolen_in(pieces)):  # already-stolen money from another reported payment: count it once
                tr.total -= extra
            pieces = [(t.amount, True)]
        bad = stolen_in(pieces)
        end("fees", stolen_in(pot.take(t.fee)), t)
        to = {"internal": "account", "bank": "bank", "cash": "cash", "spent": "spent"}.get(t.kind, "unknown")
        if to == "account" and t.credit in victims:
            to = "returned" if t.id not in ids else to
        if bad:
            tr.moves.append({"txn": t.id, "from": t.debit, "to": t.credit, "end": None if to == "account" else to, "stolen": bad})
        if to == "account":
            pots[t.credit].add(pieces)
        else:
            end(to, bad, t)
            if to == "returned":
                pots[t.credit].add([(t.amount, False)])
    tr.held = {a: p.stolen for a, p in pots.items() if p.stolen}
    if not tr.balances:
        raise LedgerError("The trace does not add up, so nothing is shown.")  # the promise of this page
    return tr


def check_reported(ledger: Ledger, ids: list[str]) -> list[Txn]:
    if not ids:
        raise LedgerError("Choose at least one stolen payment.")
    out = []
    for i in dict.fromkeys(ids):
        t = ledger.by_id.get(i)
        if t is None:
            raise LedgerError(f"Transaction {i} is not a successful payment in this file.")
        if t.kind == "inward":
            raise LedgerError(f"Transaction {i} brought money in. Choose a payment that left the customer's account.")
        out.append(t)
    if len({t.debit for t in out}) != 1:
        raise LedgerError("The reported payments left different accounts. Report one customer at a time.")
    return out


def follow_all(ledger: Ledger, ids: list[str]) -> dict[str, Trace]:
    check_reported(ledger, ids)
    return {r: follow(ledger, ids, r) for r in RULES}


def agreed(traces: dict[str, Trace]) -> dict[str, tuple[int, int]]:
    """Per account: the least and the most stolen money still there, across the three rules."""
    accounts = {a for t in traces.values() for a in t.held}
    return {a: (min(t.held.get(a, 0) for t in traces.values()), max(t.held.get(a, 0) for t in traces.values()))
            for a in accounts}
