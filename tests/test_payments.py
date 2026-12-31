"""Stolen-payment trace: the money always adds up, claims need proof, and private data stays private."""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.llm.providers import ScriptedProvider
from src.observability.tracing import Tracer
from src.payments import evals
from src.payments.agents import MAX_BAD, MAX_CALLS, MAX_HISTORIES, Case, amounts_in
from src.payments.ledger import KIND, Ledger, LedgerError, Txn, kobo, naira, read_csv
from src.payments.messages import drafts
from src.payments.samples import samples
from src.payments.trace import RULES, follow_all
from src.withdrawal.store import CheckStore
from src.withdrawal.web import create_app

S = {s["key"]: s for s in samples()}
HEAD = "transaction_id,date_time,debit_account_number,credit_account_number,amount,status,transaction_type,balance_before\n"


def case(key, replies=None, reviewer=None, **kw):
    s, prov = S[key], ScriptedProvider(responses=replies, max_calls=MAX_CALLS) if replies is not None else None
    c = Case(read_csv(s["csv"]), s["account"], kw.pop("message", s["message"]), provider=prov, reviewer=reviewer, **kw)
    return c, prov


def label_of(c, txn_kind):
    return next(k for k, v in c.trail.tx.items() if c.ledger.by_id[v].kind == txn_kind and c.trail.tainted(v))


# ---- the money
def test_every_kobo_is_accounted_for_on_random_ledgers():
    for seed in range(150):
        r, acc = random.Random(seed), [f"{i:010d}" for i in range(8)]
        bal, rows, t0 = {a: r.randrange(5_000_000) for a in acc}, [], datetime(2026, 12, 1)
        for i in range(90):
            k, (a, b), fee = r.choice(["P2P"] * 6 + ["NIP_OUT", "ATM", "BILL", "ODD_CODE"]), r.sample(acc, 2), r.choice([0, 2500])
            if bal[a] <= fee + 1:
                continue
            amt, before = r.randrange(1, bal[a] - fee), bal[a]
            bal[a] -= amt + fee
            bal[b] += amt if k == "P2P" else 0
            rows.append(Txn(i, f"T{i}", t0 + timedelta(minutes=i), a, b if k == "P2P" else "x", amt, fee, k, KIND.get(k, "unknown"), "SUCCESS", before=before))
        for _ in range(seed % 3):
            rows.pop(r.randrange(len(rows)))
        led = Ledger(rows)
        for tr in follow_all(led, [r.choice(rows[:30]).id]).values():
            assert tr.counted == tr.total
            if seed % 3 == 0:
                assert all(v <= bal[a] for a, v in tr.held.items())


def test_counting_rules_differ_only_when_money_is_mixed():
    csv = HEAD + ("1,2026-12-01 10:00,V,M,100,SUCCESS,P2P,100\n" "2,2026-12-01 10:05,M,Z,100,SUCCESS,NIP_OUT,200\n")
    t = follow_all(read_csv(csv), ["1"])  # M had 100 of its own, got 100 stolen, sent 100
    assert [t[r].ends["bank"] for r in RULES] == [0, 10000, 5000]
    assert [sum(t[r].held.values()) for r in RULES] == [10000, 0, 5000]


def test_missing_payments_are_reported_not_guessed():
    csv = HEAD + ("1,2026-12-01 10:00,V,M,100,SUCCESS,P2P,100\n" "2,2026-12-01 10:05,M,Z,10,SUCCESS,NIP_OUT,40\n")
    t = follow_all(read_csv(csv), ["1"])["fifo"]
    assert t.ends["unrecorded"] == 6000 and t.gaps[0]["account"] == "M" and t.balances


def test_money_sent_back_and_unknown_types_have_their_own_line():
    csv = HEAD + ("1,2026-12-01 10:00,V,M,100,SUCCESS,P2P,100\n" "2,2026-12-01 10:05,M,V,30,SUCCESS,P2P,100\n" "3,2026-12-01 10:06,M,Q,20,SUCCESS,ZZZ,70\n"
                  "4,2026-12-01 10:07,M,Q,50,FAILED,P2P,50\n")
    t = follow_all(read_csv(csv), ["1"])["fifo"]
    assert (t.ends["returned"], t.ends["unknown"], t.held) == (3000, 2000, {"M": 5000})


# ---- the file
@pytest.mark.parametrize("text,why", [
    ("", "empty"), ("a,b\n1,2\n", "no column for: transaction_id"), (HEAD, "no successful"),
    (HEAD + "1,2026-12-01 10:00,V,M,1.005,SUCCESS,P2P,\n", "not a valid naira"), (HEAD + "1,yesterday,V,M,1,SUCCESS,P2P,\n", "date and time"),
    (HEAD + "1,2026-12-01 10:00,V,M,1,SUCCESS,P2P,\n1,2026-12-01 10:00,V,M,1,SUCCESS,P2P,\n", "appears twice"),
    (HEAD + "1,2026-12-01 10:00,V,M,-5,SUCCESS,P2P,\n", "not a valid naira")])
def test_bad_files_are_refused_in_plain_words(text, why):
    with pytest.raises(LedgerError, match=why):
        read_csv(text)


def test_amounts():
    assert kobo("₦1,234.50", 1, "x") == 123450 and naira(123450) == "₦1,234.50" and naira(500_00) == "₦500"
    assert amounts_in("45k, ₦1,200,000 and 1.5m at 9pm on 21/12") == {4_500_000, 120_000_000, 150_000_000}


# ---- the agents
def test_full_case_with_all_agents():
    c, prov = case("split", [
        {"payments": ["D2"], "why": "only payment of that amount"},
        {"action": "open", "account": "A4", "why": "holds the most"}, {"action": "file", "claims": [{"type": "collects", "account": "A4", "ins": ["T6", "T7"]}, {"type": "first_use", "account": "A9"}]},
        {"action": "file", "claims": []},
        {"summary": "The customer lost ₦500,000. A4 still holds ₦180,000 of it and needs the most care, and ₦100,000 left for other banks."}],
        reviewer=lambda text, facts: {"status": "passed", "eval_id": "e", "reason": "ok"})
    r = c.run()
    assert r["status"] == "done" and r["advice"] == "hold" and r["stolen"] == S["split"]["stolen"]
    assert r["summary"]["status"] == "shown" and r["calls"] == {"used": 5, "rejected": 0}
    assert [x["text"] for x in r["claims"] if not x["ok"]] == ["A9 is not an account on the trail."]
    assert {a["account"]: a["least"] for a in r["actions"]}["A4"] == 180_000_00


def test_an_agent_cannot_pick_an_amount_the_customer_never_said():
    c, prov = case("shop", [{"payments": ["D1"]}, {"payments": ["D1"]}, {"action": "file", "claims": []}, {"action": "file", "claims": []}, {"summary": "x"}, {"summary": "x"}])
    s = read_csv(S["shop"]["csv"])
    c.ledger = Ledger(s.txns + [Txn(9999, "OWN", s.txns[0].at, S["shop"]["account"], "Q", 1_000_00, 0, "P2P", "internal", "SUCCESS")])
    c.ledger.txns.sort(key=lambda t: t.at)
    r = c.run()
    assert "did not mention ₦1,000" in prov.prompts[1][1]["content"]
    assert r["stolen"] == S["shop"]["stolen"]  # code found the one payment that fits


def test_two_payments_that_fit_are_a_question_not_a_guess():
    k = evals.make_case("unsure", 101)
    r = Case(read_csv(k["csv"]), k["account"], k["message"], provider=ScriptedProvider(responses=[{"payments": ["D4"]}], max_calls=MAX_CALLS)).run()
    assert r["status"] == "choose" and "more than one payment" in r["question"] and set(k["stolen"]) < {x["id"] for x in r["choices"]}


def test_every_claim_needs_proof_from_the_file():
    c, _ = case("shop")
    c.run()
    t, own = c.trail, next(k for k, v in c.trail.tx.items() if "indomie and 2 bags" in c.ledger.by_id[v].narration)
    bad = [{"type": "first_use", "account": "A2"}, {"type": "fan_out", "account": "A1", "outs": ["T1"]}, {"type": "collects", "account": "A2", "ins": [own, own]},
           {"type": "regular_receiver", "account": "A1"}, {"type": "long_use", "account": "A1"}, {"type": "untouched", "account": "A1"}, {"type": "guilty", "account": "A1"},
           {"type": "narration", "account": "A2", "txn": own, "quote": "salary for December"}, {"type": "fast_out", "account": "A1", "in": None, "out": ["x"]}, {"type": "fan_out", "account": "A1", "outs": 5}, {}]
    assert not any(t.check(b)[0] for b in bad)
    ok, text, cites = t.check({"type": "narration", "account": "A2", "txn": own, "quote": "bags of rice"})
    assert ok and "not proof" in text and cites
    for a in t.accounts:
        assert all(t.check(x)[0] for x in t.established(a))


def test_an_honest_shop_is_not_blocked():
    c, _ = case("shop")
    r = c.run()
    shop = next(a for a in r["actions"] if a["account"] == "A2")
    assert shop["action"] == "call" and "Do not block the whole account" in shop["why"] and "no more than ₦60,000" in shop["title"]


def test_summary_with_a_made_up_number_or_accusation_is_not_used():
    end = [{"payments": ["D1"]}, {"action": "file", "claims": []}, {"action": "file", "claims": []}]
    c, prov = case("shop", end + [{"summary": "The customer lost ₦85,000 and A2 now holds ₦61,000 of the stolen money."}, {"summary": "The customer lost ₦85,000 and the thief is A1, who took it out as cash."}])
    r = c.run()
    assert r["summary"]["status"] == "withheld" and "₦" not in r["summary"]["reason"]
    assert "61,000” is not in the facts" in prov.prompts[-1][1]["content"] and r["calls"]["rejected"] == 2


def test_writer_and_future_agi_are_told_who_received_how_much():
    """Regression, 30 Dec 2026: the payments were not in the facts, so the Writer guessed and Future AGI failed 5 of 17 summaries."""
    sent = []
    c, prov = case("split", [{"payments": ["D2"]}, {"action": "file", "claims": []}, {"action": "file", "claims": []},
                             {"summary": "The customer lost ₦500,000 at 21:07 and A4 still holds ₦180,000 of it."}, {"summary": "The customer lost ₦500,000 at 21:00 and A4 still holds ₦180,000 of it."}],
                   reviewer=lambda text, facts: sent.append(facts) or {"status": "passed", "eval_id": "e"})
    r = c.run()
    assert "A1 paid A2 ₦200,000, all of it stolen money." in sent[0] and "A1 sent to another bank ₦100,000" in sent[0] and "the customer paid A1 ₦500,000" in sent[0]
    assert "“21:07” is not in the facts" in prov.prompts[-1][1]["content"] and r["calls"]["rejected"] == 1
    assert r["summary"]["text"].count("21:00") == 1


def test_summary_that_fails_future_agi_is_withheld():
    c, _ = case("shop", [{"payments": ["D1"]}, {"action": "file", "claims": []}, {"action": "file", "claims": []}, {"summary": "The customer lost ₦85,000 and ₦60,000 of it is still in A2."}],
                reviewer=lambda *_: {"status": "failed", "eval_id": "e", "reason": "no"})
    r = c.run()
    assert r["summary"]["status"] == "withheld" and "text" not in r["summary"]


def test_agents_fit_inside_the_nvidia_call_limit():
    """Regression, 30 Dec 2026: the limit was set to 16, so the live app and the scored test could not start on NVIDIA."""
    from src.llm.providers import get_provider
    from src.llm.settings import Settings
    s = Settings(llm_provider="nvidia", llm_max_calls=MAX_CALLS, nvidia_free_endpoint_confirmed=True, _keys={"NVIDIA_API_KEY": "nvapi-placeholder-test-not-a-credential"})
    assert get_provider(s).max_calls == MAX_CALLS
    assert 1 + 2 * (MAX_HISTORIES + 1) + 1 + MAX_BAD <= MAX_CALLS
    opens = [{"action": "open", "account": "A1"}, {"action": "open", "account": "A4"}, {"action": "file", "claims": []}]
    c, prov = case("split", [{"payments": ["D2"]}, *opens, *opens, {"summary": "The customer lost ₦500,000 and A4 still holds ₦180,000 of it now."}])
    assert c.run()["calls"] == {"used": 8, "rejected": 0} and prov.calls_made == 8


def test_a_dead_model_still_leaves_a_full_trace():
    c, _ = case("split", [])
    r = c.run()
    assert r["status"] == "done" and r["ai_off"] and len(r["actions"]) == 4 and any(x["by"] == "code" for x in r["claims"])


# ---- privacy
def test_no_account_number_or_name_reaches_the_ai_the_traces_or_the_database():
    s, t = S["split"], Tracer()
    led = read_csv(s["csv"])
    c, prov = case("split", [{"payments": ["D2"]}, {"action": "open", "account": "A1"}, {"action": "file", "claims": []}, {"action": "open", "account": "A1"}, {"action": "file", "claims": []},
                             {"summary": "The customer lost ₦500,000 and A4 still holds ₦180,000 of it now."}], tracer=t, message=f"₦500,000 left account {s['account']}, I am {next(iter(led.names))}")
    r = c.run()
    accounts, names = {x for y in led.txns for x in (y.debit, y.credit) if x.isdigit()}, led._name_words()
    for where in (json.dumps(prov.prompts, ensure_ascii=False), json.dumps(t.spans, ensure_ascii=False), json.dumps(r, ensure_ascii=False)):
        assert not [a for a in accounts if a in where]
    said = json.dumps(prov.prompts, ensure_ascii=False) + json.dumps(t.spans, ensure_ascii=False)
    assert not [n for n in names if re.search(rf"\b{n}\b", said)]
    full = json.dumps(drafts(c.trail, r["actions"]), ensure_ascii=False)
    assert s["account"] in full and "MADEUP" in full  # the officer's own drafts do carry them


def app():
    store = CheckStore(":memory:")
    a = create_app(make=lambda _: {}, store=CheckStore(":memory:"), sample=True, planner="x", tracing="disabled", hosted_eval=False,
                   payments={"make": lambda: {"provider": None, "reviewer": None, "tracer": Tracer()}, "store": store})
    c = TestClient(a, base_url="http://127.0.0.1")
    return c, {"x-doomsday-token": c.get("/payment").text.split('name="token" content="')[1].split('"')[0]}, store


def wait(c, cid):
    for _ in range(200):
        d = c.get(f"/api/payments/{cid}").json()
        if d["state"] != "running":
            return d
        time.sleep(0.02)
    raise AssertionError("still running")


def test_page_flow_decision_and_drafts():
    c, tok, store = app()
    assert c.post("/api/payments", json={"sample": "split"}).status_code == 403
    assert c.post("/api/payments", json={"csv": "x", "account": ""}, headers=tok).status_code == 422
    cid = c.post("/api/payments", json={"sample": "split"}, headers=tok).json()["id"]
    d = wait(c, cid)
    assert d["saved"]["result"]["made_up"] and d["saved"]["result"]["advice"] == "hold"
    assert c.post(f"/api/payments/{cid}/drafts").status_code == 403
    assert len(c.post(f"/api/payments/{cid}/drafts", headers=tok).json()) == 3
    r = c.post(f"/api/payments/{cid}/decision", json={"officer": "Test Officer", "decision": "hold", "reason": "Trail checked."}, headers=tok)
    assert r.json()["decision"]["decision"] == "hold" and c.get("/api/payments/recent").json()[0]["officer"] == "Test Officer"
    assert S["split"]["account"] not in "".join(map(str, store.db.iterdump()))


def test_page_asks_when_the_message_is_not_clear():
    c, tok, _ = app()
    d = wait(c, c.post("/api/payments", json={"sample": "split", "message": "money don go"}, headers=tok).json()["id"])
    assert d["state"] == "choose" and d["choose"]["choices"]
    pick = d["choose"]["choices"][0]["id"]
    assert wait(c, c.post("/api/payments", json={"sample": "split", "stolen": [pick]}, headers=tok).json()["id"])["state"] == "done"


def test_front_page_is_the_stolen_payment_page():
    c, _, _ = app()
    for path in ("/", "/index.html", "/payment", "/payment.html"):
        r = c.get(path)
        assert r.status_code == 200 and 'alt="DOOMSDAY AI" width="1306" height="172"> follows stolen money <span>and proves every step.</span>' in r.text, path
    assert 'href="/address">Bitcoin address' in c.get("/").text
    for path in ("/address", "/address.html"):
        assert "Check address" in c.get(path).text and '<a href="/">Stolen payment' in c.get(path).text, path


def test_scored_cases_are_fair():
    assert not {c["csv"] for c in evals.cases("first")} & {c["csv"] for c in evals.cases("second")}
    cs = evals.cases()
    assert len(cs) == 21 and len({c["id"] for c in cs}) == 21 and evals.in_words(145) == "one hundred and forty-five"
    rows = [evals.run_case(c) for c in cs]
    assert sum(r["acted_on_wrong_payment"] for r in rows) == 0
    assert {r["kind"] for r in rows if not r["solved"]} == {"time", "words"}  # what plain code cannot read


def test_public_page_replays_the_live_run_and_ignores_it_when_the_case_changes(tmp_path, monkeypatch):
    from src.withdrawal import site
    end = [{"action": "open", "account": "A1", "why": "a hub in a laundering network"}, {"action": "file", "claims": []}, {"action": "open", "account": "A1", "why": "to see who pays it"}, {"action": "file", "claims": []}]
    replies = iter([[{"payments": [d]}, *end, {"summary": f"The customer lost {lost}, and this file shows where that money went next."}]
                    for d, lost in (("D2", "₦500,000"), ("D1", "₦85,000"))] + [[]])
    path = tmp_path / "runs.json"
    make = lambda: {"provider": ScriptedProvider(responses=next(replies), max_calls=MAX_CALLS), "reviewer": lambda t, f: {"status": "failed", "eval_id": "e"}, "tracer": Tracer()}  # noqa: E731
    assert site.record(make, path) == 1  # the third had no model replies, so it is not kept
    text = path.read_text(encoding="utf-8")
    assert set(json.loads(text)) == {"split", "shop"} and not any(a in text for s in S.values() for a in re.findall(r"\b\d{10}\b", s["csv"]))
    monkeypatch.setattr(site, "RUNS", path)
    split, shop, gone = site.payment_checks()
    assert split["result"]["model"] and shop["result"]["model"] and not gone["result"]["model"]
    assert [e["who"] for e in shop["result"]["events"][:2]] == ["customer", "reader"] and "85k" in shop["result"]["events"][0]["text"]
    assert [e["n"] for e in shop["result"]["events"]] == list(range(len(shop["result"]["events"])))
    assert "to see who pays it" in text and "laundering" not in text  # nobody on the trail has been found guilty
    d = json.loads(text)
    d["shop"]["case_sha256"] = "0"
    path.write_text(json.dumps(d), encoding="utf-8")
    assert not site.payment_checks()[1]["result"]["model"]


def test_styles_ask_for_fonts_beside_them():
    """Regression, 31 Dec 2026: /static/geist.woff2 does not exist on the public page, which lives under /Doomsday-AI/."""
    from src.withdrawal.web import STATIC
    for f in STATIC.glob("*.css"):
        assert "url(/" not in f.read_text(encoding="utf-8"), f.name
