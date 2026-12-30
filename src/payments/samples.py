"""Made-up exports in the column layout payment teams use. Every person, account and payment here is invented."""
from __future__ import annotations

import csv
import io
import random
from datetime import datetime, timedelta

from src.payments.ledger import naira

COLUMNS = ("transaction_id", "date_time", "value_date", "debit_account_number", "credit_account_number", "amount", "currency",
           "narration", "transaction_type", "channel", "status", "beneficiary_name", "originator_name", "session_id", "fee",
           "balance_before", "balance_after", "beneficiary_bank")
FIRST = "Tolu Amaka Bashir Efe Kemi Musa Ngozi Sade Uche Yemi Zainab Chidi Halima Ife Jide Lami Obinna Rita Segun Tari".split()
LAST = "Adebisi Okonjo Danlami Ekwueme Balarabe Oyelade Ibezim Sanusi Akpan Lawalson Nwafor Ogunbor".split()
SMALL = ["lunch", "data sub", "transport", "thanks", "urgent 2k", "for mama", "part payment", "church offering", "house rent balance", "fuel"]
GOODS = ["2 cartons indomie", "bag of rice 50kg", "groundnut oil 5L", "provisions", "soap and detergent", "3 crates of egg", "baby milk", "tin tomato x12"]
BANKS = ["Sample Bank One", "Sample Bank Two", "Sample Bank Three"]


class Book:
    """Builds an export while keeping every balance correct."""

    def __init__(self, seed: int, start: datetime = datetime(2026, 12, 1, 8, 0)):
        self.r, self.start, self.rows, self.bal, self.names, self.used = random.Random(seed), start, [], {}, {}, set()

    def account(self, balance: int = 0) -> str:
        a = f"90{self.r.randrange(10**7, 10**8)}"
        self.bal[a] = balance * 100
        while (name := f"{self.r.choice(FIRST)} {self.r.choice(LAST)}") in self.used:
            pass
        self.used.add(name)
        self.names[a] = name
        return a

    def pay(self, at: datetime, frm: str, to: str, amount: int, kind: str = "P2P", note: str = "", fee: int = 0, status="SUCCESS") -> str:
        """Queue a payment. Balances are filled in by ``csv`` once everything is in time order."""
        self.rows.append([at, len(self.rows), frm, to, amount * 100, kind, note or self.r.choice(SMALL), fee * 100, status, BANKS[sum(map(ord, to)) % 3]])
        return f"TX{len(self.rows) - 1:05d}"

    def background(self, people: list[str], days: int, n: int) -> None:
        for _ in range(n):
            a, b = self.r.sample(people, 2)
            self.pay(self.start + timedelta(minutes=self.r.randrange(days * 1440)), a, b, self.r.randrange(5, 90) * 100)

    def shop(self, shop: str, people: list[str], days: int, n: int) -> None:
        for _ in range(n):
            self.pay(self.start + timedelta(minutes=self.r.randrange(days * 1440)), self.r.choice(people), shop,
                     self.r.randrange(15, 260) * 100, note=self.r.choice(GOODS))

    def csv(self, drop: set[str] = frozenset()) -> str:
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(COLUMNS)
        money = lambda k: f"{k / 100:.2f}"  # noqa: E731
        for at, n, frm, to, amount, kind, note, fee, status, bank in sorted(self.rows, key=lambda x: (x[0], x[1])):
            inward, moved = kind == "NIP_IN", status == "SUCCESS"
            before = self.bal.get(frm, 0)
            if moved and not inward and before < amount + fee:
                continue  # a made-up person ran out of money: that payment never happened
            if moved and not inward:
                self.bal[frm] -= amount + fee
            if moved and kind in ("P2P", "NIP_IN"):
                self.bal[to] = self.bal.get(to, 0) + amount
            tid = f"TX{n:05d}"
            if tid in drop:
                continue
            outside = kind == "NIP_OUT"
            w.writerow([tid, at.strftime("%Y-%m-%d %H:%M:%S"), at.strftime("%Y-%m-%d"), frm, to, money(amount), "NGN", note, kind,
                        "ATM" if kind == "ATM" else "WHATSAPP", status, self.names.get(to, "Sample Receiver"), self.names.get(frm, "Sample Sender"),
                        f"MADEUP{n:024d}" if outside or inward else "", money(fee), "" if inward else money(before),
                        "" if inward else money(self.bal.get(frm, 0)), bank if outside else ""])
        return out.getvalue()


def _base(seed: int, days: int = 20):
    b = Book(seed)
    people = [b.account(b.r.randrange(40, 400) * 1000) for _ in range(12)]
    b.background(people, days, 70)
    return b, people, b.start + timedelta(days=days, hours=13)  # 9 pm on the last day


def split_case(seed: int = 7) -> dict:
    b, people, t = _base(seed)
    victim, (m1, m2, m3, m4) = b.account(640_000), (b.account() for _ in range(4))
    b.pay(b.start + timedelta(days=2), victim, people[0], 12_000, note="school fees part")
    s = b.pay(t, victim, m1, 500_000, note="transfer")
    b.pay(t + timedelta(minutes=3), m1, m2, 200_000, note="ok")
    b.pay(t + timedelta(minutes=4), m1, m3, 150_000, note="ok")
    b.pay(t + timedelta(minutes=6), m1, "3099887766", 100_000, "NIP_OUT", "transfer", fee=25)
    b.pay(t + timedelta(minutes=19), m1, "ATM-0412", 40_000, "ATM", "cash withdrawal", fee=35)
    b.pay(t + timedelta(minutes=9), m2, m4, 120_000, note="ok")
    b.pay(t + timedelta(minutes=11), m3, m4, 60_000, note="ok")
    b.pay(t + timedelta(minutes=31), m3, "ATM-0412", 50_000, "ATM", "cash withdrawal", fee=35)
    b.background(people, 21, 10)
    return {"key": "split", "title": "Split across four accounts", "account": victim, "stolen": [s], "csv": b.csv(),
            "message": "Good evening. ₦500,000 just left my account around 9pm and it was not me. I did not share my PIN with anybody. Please help me stop it."}


def shop_case(seed: int = 21) -> dict:
    b, people, t = _base(seed)
    victim, thief, shop = b.account(210_000), b.account(), b.account(90_000)
    b.shop(shop, people, 20, 34)
    s = b.pay(t, victim, thief, 85_000, note="transfer")
    b.pay(t + timedelta(minutes=14), thief, shop, 60_000, note="3 cartons indomie and 2 bags of rice")
    b.pay(t + timedelta(minutes=22), thief, "ATM-0077", 20_000, "ATM", "cash withdrawal", fee=35)
    b.pay(t + timedelta(minutes=40), people[3], shop, 7_500, note="provisions")
    return {"key": "shop", "title": "Reached an honest shop", "account": victim, "stolen": [s], "csv": b.csv(),
            "message": "Abeg somebody don comot 85k from my account this night. No be me send am o. Help me check where e go."}


def gone_case(seed: int = 33) -> dict:
    b, people, t = _base(seed)
    victim, m1, m2 = b.account(260_000), b.account(3_000), b.account()
    s1 = b.pay(t, victim, m1, 120_000, note="transfer")
    s2 = b.pay(t + timedelta(minutes=2), victim, m1, 80_000, note="transfer")
    b.pay(t + timedelta(minutes=5), m1, "2033445566", 150_000, "NIP_OUT", "transfer", fee=25)
    b.pay(t + timedelta(minutes=7), m1, m2, 45_000, note="ok")
    b.pay(t + timedelta(minutes=12), m2, "2033445566", 30_000, "NIP_OUT", "transfer", fee=25)
    return {"key": "gone", "title": "Mostly left for another bank", "account": victim, "stolen": [s1, s2], "csv": b.csv(),
            "message": "Two debits I don't know about: 120,000 and then 80,000 two minutes after. My phone was stolen this evening."}


def samples() -> list[dict]:
    return [split_case(), shop_case(), gone_case()]


if __name__ == "__main__":
    for c in samples():
        print(c["title"], naira(sum(1 for _ in c["csv"].splitlines()) * 100), c["account"])
