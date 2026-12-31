"""Facts about each account on the trail, and the check on every claim an agent makes about one."""
from __future__ import annotations

from datetime import timedelta

from src.payments.ledger import Ledger, Txn, naira
from src.payments.trace import RULE_NAMES, RULES, Trace, agreed

FAST = timedelta(minutes=60)
AGAINST = ("fast_out", "fan_out", "first_use", "collects")
FOR = ("regular_receiver", "long_use", "untouched", "narration")


class Trail:
    """The accounts the stolen money reached, under short labels. C is the customer. Only labels are given to the AI."""

    def __init__(self, ledger: Ledger, ids: list[str], traces: dict[str, Trace]):
        self.ledger, self.ids, self.traces = ledger, ids, traces
        self.victim = ledger.by_id[ids[0]].debit
        order: dict[str, Txn] = {}
        for t in ledger.txns:  # first time any rule brings stolen money to an account
            if any(m["txn"] == t.id and m["end"] is None for tr in traces.values() for m in tr.moves):
                order.setdefault(t.credit, t)
        self.first = order
        self.label = {self.victim: "C"} | {a: f"A{i}" for i, a in enumerate(order, 1)}
        self.account = {v: k for k, v in self.label.items()}
        self.range = {self.label[a]: v for a, v in agreed(traces).items()}
        self.tx: dict[str, str] = {}  # short transaction label -> transaction ID
        self.txlabel: dict[str, str] = {}
        for t in ledger.txns:
            if t.debit in self.label or t.credit in self.label:
                self.tx[f"T{len(self.tx) + 1}"] = t.id
                self.txlabel[t.id] = f"T{len(self.tx)}"

    @property
    def accounts(self) -> list[str]:
        return [x for x in self.account if x != "C"]

    def rows(self, label: str) -> list[Txn]:
        a = self.account[label]
        return [t for t in self.ledger.txns if a in (t.debit, t.credit)]

    def arrived(self, label: str) -> Txn:
        return self.first[self.account[label]]

    def tainted(self, txn: str) -> bool:
        return any(m["txn"] == txn for tr in self.traces.values() for m in tr.moves)

    def who(self, account: str) -> str:
        return self.label.get(account, "another customer" if account in self.ledger.inside else "outside")

    # ---- what code can establish by itself
    def established(self, label: str) -> list[dict]:
        a, came, rows = self.account[label], self.arrived(label), self.rows(label)
        before = [t for t in rows if t.at < came.at]
        outs = [t for t in rows if t.debit == a and t.at >= came.at and t.kind != "inward"]
        quick = [t for t in outs if t.at - came.at <= FAST and self.tainted(t.id)]
        found = []
        if quick:
            found.append({"type": "fast_out", "account": label, "in": self.txlabel[came.id], "out": self.txlabel[quick[0].id]})
        if len({t.credit for t in quick}) >= 3:
            found.append({"type": "fan_out", "account": label, "outs": [self.txlabel[t.id] for t in quick]})
        if not before:
            found.append({"type": "first_use", "account": label})
        ins = {}
        for t in rows:
            if t.credit == a and t.debit in self.label and t.debit != self.victim and self.tainted(t.id):
                ins.setdefault(t.debit, t)
        if len(ins) >= 2:
            found.append({"type": "collects", "account": label, "ins": [self.txlabel[t.id] for t in ins.values()]})
        paid = [t for t in before if t.credit == a]
        if len(paid) >= 5 and len({t.debit for t in paid}) >= 4:
            found.append({"type": "regular_receiver", "account": label})
        if before and came.at - before[0].at >= timedelta(days=14):
            found.append({"type": "long_use", "account": label})
        if not outs:
            found.append({"type": "untouched", "account": label})
        return found

    # ---- the gate: a claim is accepted only if the file proves it
    def check(self, c: dict) -> tuple[bool, str, list[str]]:
        kind, label = c.get("type"), str(c.get("account"))
        if label not in self.account or label == "C":
            return False, f"{label} is not an account on the trail.", []
        if kind not in AGAINST + FOR:
            return False, f"“{kind}” is not a kind of claim this check allows.", []
        a, came, rows = self.account[label], self.arrived(label), self.rows(label)
        before = [t for t in rows if t.at < came.at]
        get = lambda k: self.ledger.by_id.get(self.tx.get(str(k), ""))  # noqa: E731
        if kind == "fast_out":
            i, o = get(c.get("in")), get(c.get("out"))
            for t, name in ((i, "in"), (o, "out")):
                if not t:
                    return False, f"The “{name}” transaction for {label} does not exist.", []
                if (t.credit if name == "in" else t.debit) != a:
                    return False, f"The “{name}” transaction did not {'pay' if name == 'in' else 'come from'} {label}.", []
                if not self.tainted(t.id):
                    return False, f"The “{name}” transaction for {label} carried no stolen money.", []
            gap = o.at - i.at
            if not timedelta(0) <= gap <= FAST:
                return False, f"The money did not leave {label} within 60 minutes of arriving.", []
            return True, f"Stolen money left {label} {minutes(gap)} after it arrived.", [i.id, o.id]
        if kind == "fan_out":
            outs = [get(x) for x in c.get("outs") or []] if isinstance(c.get("outs"), list) else []
            if not outs or any(not o or o.debit != a or not self.tainted(o.id) or not timedelta(0) <= o.at - came.at <= FAST for o in outs):
                return False, f"Those transactions do not all carry stolen money out of {label} within 60 minutes.", []
            n = len({o.credit for o in outs})
            if n < 3:
                return False, f"{label} sent the money to {n} receiver{'s' if n != 1 else ''}, not three or more.", []
            return True, f"{label} split the money between {n} receivers within {minutes(max(o.at for o in outs) - came.at)}.", [o.id for o in outs]
        if kind == "first_use":
            if before:
                return False, f"{label} has {len(before)} earlier transactions in this file.", []
            return True, f"{label} has no activity in this file before the stolen money arrived.", [came.id]
        if kind == "collects":
            ins = [get(x) for x in c.get("ins") or []] if isinstance(c.get("ins"), list) else []
            if any(not t or t.credit != a or t.debit not in self.label or not self.tainted(t.id) for t in ins) or len({t.debit for t in ins if t}) < 2:
                return False, f"Those transactions do not show two accounts on the trail paying {label}.", []
            return True, f"{label} collected stolen money from {len({t.debit for t in ins})} accounts on the trail.", [t.id for t in ins]
        paid = [t for t in before if t.credit == a]
        if kind == "regular_receiver":
            n, m = len(paid), len({t.debit for t in paid})
            if n == 0:
                return False, f"{label} received no payments before this.", []
            if n < 5 or m < 4:
                return False, f"{label} received only {n} payment{'s' if n != 1 else ''} from {m} payer{'s' if m != 1 else ''} before this.", []
            return True, f"{label} received {n} payments from {m} different payers before this.", [t.id for t in paid[-3:]]
        if kind == "long_use":
            days = (came.at - before[0].at).days if before else 0
            if days < 14:
                return False, f"{label} has {days} days of earlier activity in this file, fewer than 14.", []
            return True, f"{label} was already in use {days} days before the stolen money arrived.", [before[0].id]
        if kind == "untouched":
            if any(t.debit == a and t.at >= came.at and t.kind != "inward" for t in rows):
                return False, f"Money has left {label} since the stolen money arrived.", []
            return True, f"Nothing has left {label} since the stolen money arrived.", [came.id]
        t, quote = get(c.get("txn")), " ".join(str(c.get("quote") or "").split())
        if not t or t.credit != a:
            return False, f"That transaction did not pay {label}.", []
        if len(quote) < 4 or quote.lower() not in self.ledger.scrub(t.narration).lower():
            return False, "Those words are not in the narration of that transaction.", []
        return True, f"A payment to {label} says “{quote}”. Anyone can type a narration, so this is a question to ask, not proof.", [t.id]

    # ---- decisions are made by code, from checked claims only
    def action(self, label: str, kinds: set[str]) -> dict:
        least, most = self.range.get(label, (0, 0))
        base = {"account": label, "least": least, "most": most}
        if not most:
            return base | {"action": "none", "title": "No stolen money left here", "why": "It has all moved on. Keep this account in the case file."}
        extra = "" if least == most else (f" Up to {naira(most)} is possible, but the three counting rules do not agree on the rest."
                                          if least else " The three counting rules do not agree, so ask before holding.")
        if "regular_receiver" in kinds and not kinds & {"fan_out", "collects"}:
            return base | {"action": "call", "title": f"Call the owner. Hold no more than {naira(least or most)}",
                           "why": "This looks like someone who is paid regularly, such as a shop. Do not block the whole account." + extra}
        if kinds & {"fast_out", "fan_out", "collects"}:
            return base | {"action": "hold", "title": f"Hold {naira(least or most)} now", "why": "It behaves like an account used to pass stolen money on." + extra}
        return base | {"action": "hold", "title": f"Hold {naira(least or most)}", "why": "Stolen money is still here." + (" The account is new in this file, which is not proof of anything." if "first_use" in kinds else "") + extra}

    # ---- what an agent sees
    def overview(self) -> str:
        out = []
        for x in self.accounts:
            lo, hi = self.range.get(x, (0, 0))
            rows = self.rows(x)
            out.append(f"{x}: stolen money arrived {self.arrived(x).at:%d %b %H:%M}; {len(rows)} transactions in the file; "
                       f"stolen money still there {naira(lo) if lo == hi else naira(lo) + ' to ' + naira(hi)}")
        return "\n".join(out)

    def history(self, label: str, limit: int = 14) -> str:
        a, came, rows = self.account[label], self.arrived(label), self.rows(label)
        before, after = [t for t in rows if t.at < came.at], [t for t in rows if t.at >= came.at]
        paid = [t for t in before if t.credit == a]
        head = (f"{label}: before the stolen money, {len(before)} transactions" + (f" since {before[0].at:%d %b}" if before else "")
                + f", {len(paid)} payments received from {len({t.debit for t in paid})} payers.")
        lines = []
        for t in before[-max(4, limit - len(after)):] + after[:limit]:
            way = f"received from {self.who(t.debit)}" if t.credit == a else f"paid {self.who(t.credit)} ({t.kind})"
            lines.append(f"{self.txlabel[t.id]} {t.at:%d %b %H:%M} {way} {naira(t.amount)}"
                         + (" [carries stolen money]" if self.tainted(t.id) else "") + f" narration: {self.ledger.scrub(t.narration, 70)!r}")
        return head + "\n" + "\n".join(lines)

    def view(self) -> dict:
        """The map and totals for the page. Account numbers are cut to their last four digits."""
        hop = {"C": 0}
        for t in self.ledger.txns:
            if t.debit in self.label and t.credit in self.label and self.tainted(t.id) and self.label[t.debit] in hop:
                hop.setdefault(self.label[t.credit], hop[self.label[t.debit]] + 1)
        return {"accounts": [{"id": x, "last4": a[-4:], "hop": hop.get(x, 1), "least": self.range.get(x, (0, 0))[0], "most": self.range.get(x, (0, 0))[1]}
                             for x, a in self.account.items()],
                "rules": [{"key": r, "name": RULE_NAMES[r], "total": self.traces[r].total, "ends": self.traces[r].ends,
                           "held": {self.label[a]: v for a, v in self.traces[r].held.items()},
                           "moves": [{"txn": m["txn"], "at": self.ledger.by_id[m["txn"]].at.isoformat(), "from": self.label[m["from"]],
                                      "to": self.label.get(m["to"]) if not m["end"] else m["end"], "end": bool(m["end"]), "stolen": m["stolen"]}
                                     for m in self.traces[r].moves],
                           "gaps": [{"account": self.label.get(g["account"], "?"), "stolen": g["stolen"], "before": g["before"]} for g in self.traces[r].gaps]}
                          for r in RULES]}


def minutes(d: timedelta) -> str:
    m = int(d.total_seconds() // 60)
    return "less than a minute" if m < 1 else f"{m} minute{'s' if m != 1 else ''}" if m < 120 else f"{m // 60} hours"
