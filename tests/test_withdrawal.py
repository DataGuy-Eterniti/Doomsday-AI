"""Withdrawal check: gate, required findings, cautious floor, fallback, decision log and web app (offline)."""
from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from src.llm.providers import ScriptedProvider
from src.observability.tracing import Tracer
from src.withdrawal.addresses import check_address
from src.withdrawal.agent import Investigation
from src.withdrawal.sources import OFAC_EXTRACT, SAMPLES, SampleSource, _addr, live_sanctions, sample_sanctions
from src.withdrawal.store import CheckStore, DecisionError
from src.withdrawal.web import create_app

A = {s["key"]: s["address"] for s in SAMPLES}


def run(address, replies=None, source=None, reviewer=None, events=None, code_leads=-1):
    """code_leads=-1: the scripted model chooses every step, so each rule can be tested on its own."""
    prov = ScriptedProvider(responses=list(replies), max_calls=12) if replies is not None else None
    emit = (lambda kind, **d: events.append((kind, d))) if events is not None else None
    inv = Investigation(address, source or SampleSource(), sample_sanctions(), prov, emit=emit, reviewer=reviewer,
                        code_leads=code_leads)
    return inv, inv.run()


def node_of(name):
    """The id an address gets once N0 of the 'indirect' sample has been opened."""
    inv, _ = run(A["indirect"])
    return next(n["id"] for n in inv.graph.nodes if n["address"] == _addr(name))


def test_checksum_catches_a_mistyped_address():
    good = A["clean"]
    assert check_address(good) == good
    bad = good[:-1] + ("2" if good[-1] != "2" else "3")
    with pytest.raises(ValueError, match="checksum"):
        check_address(bad)
    assert check_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")  # BIP-173 vector
    with pytest.raises(ValueError):
        check_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5")


def test_every_address_on_the_real_list_passes_the_checksum():
    assert OFAC_EXTRACT.is_file()
    addrs = list(live_sanctions().entries)
    assert len(addrs) > 500 and all(check_address(a) == a for a in addrs)


def test_rules_only_results_for_each_sample():
    for key, advice in (("clean", "release"), ("indirect", "hold"), ("listed", "escalate")):
        _, r = run(A[key])
        assert (r["advice"], r["planner"], r["blocked"]) == (advice, "rules", [])
        assert r["explanation"] is None and r["model"] is None


def test_model_chooses_the_path_and_code_writes_the_note():
    relay = node_of("relay")
    _, r = run(A["indirect"], [{"action": "open", "node": "N0", "why": "start"},
                               {"action": "open", "node": relay, "why": "largest funder"},
                               {"action": "finish", "advice": "hold", "why": "x", "findings": []}])
    assert r["planner"] == "model" and r["advice"] == "hold" and r["model_steps"] == 3
    path = next(f for f in r["findings"] if f["finding"]["type"] == "path")
    assert path["origin"] == "code"  # the model left it out; code did not
    assert "SAMPLE LISTED ENTITY" in path["text"] and len(path["cites"]) == 2


def test_false_findings_are_blocked_and_never_reach_the_note():
    _, r = run(A["clean"], [{"action": "open", "node": "N0"}, {"action": "finish", "advice": "release", "findings": [
        {"type": "listed", "node": "N0"}, {"type": "path", "nodes": ["N0", "N99"]},
        {"type": "activity", "node": "N0", "tx_count": 999}, {"type": "owner", "text": "Owned by a gang"}, "junk"]}])
    assert len(r["blocked"]) == 5
    assert "gang" not in " ".join(f["text"] for f in r["findings"]) and "999" not in str(r["findings"])


def test_code_overrides_an_unsafe_release():
    _, r = run(A["listed"], [{"action": "finish", "advice": "release", "why": "fine", "findings": [
        {"type": "not_listed", "node": "N0"}]}])
    assert r["advice"] == "escalate" and r["advice_overridden"] and len(r["blocked"]) == 1


def test_unsupported_caution_is_reported_but_does_not_change_the_advice():
    _, r = run(A["clean"], [{"action": "open", "node": "N0"}, {"action": "finish", "advice": "hold"}])
    assert r["advice"] == "release" and r["model_more_cautious"] and not r["advice_overridden"]


def test_missing_evidence_is_never_a_release():
    _, r = run(A["clean"], source=SampleSource(fail_on={A["clean"]}))
    assert r["advice"] == "hold" and "incomplete" in r["advice_reason"]
    assert not any(f["finding"]["type"] == "activity" for f in r["findings"])


def test_unusable_or_missing_model_replies_fall_back_and_say_so():
    ev = []
    _, r = run(A["indirect"], ["not json", {"action": "open", "node": "N77"}], events=ev)
    assert r["planner"] == "rules" and r["advice"] == "hold" and r["fallback_reason"]
    assert any(k == "fallback" for k, _ in ev)
    _, r = run(A["indirect"], [{"action": "open", "node": "N0"}])  # provider dies mid-check
    assert r["planner"] == "model+rules" and "stopped answering" in r["fallback_reason"]


def test_open_budget_and_depth_are_enforced():
    inv, r = run(A["indirect"], [{"action": "open", "node": "N0"}, {"action": "open", "node": "N0"},
                                 {"action": "finish", "advice": "release"}])
    assert sum(s["name"] == "tool.open_address" for s in inv.tracer.spans) == 1
    assert all(n["depth"] <= 2 for n in inv.graph.nodes)


@pytest.mark.parametrize("status,shown", [("passed", True), ("failed", False), ("unavailable", False)])
def test_model_wording_needs_the_hosted_check(status, shown):
    seen = []

    def reviewer(text, evidence):
        seen.append(evidence)
        return {"status": status, "eval_id": "ev-1"}
    _, r = run(A["clean"], [{"action": "open", "node": "N0"}, {"action": "finish", "advice": "release", "why": "WORDS"}],
               reviewer=reviewer)
    assert (r["explanation"]["status"] == "shown") is shown and ("WORDS" in str(r["explanation"])) is shown
    assert "does not match any address" in seen[0]


def test_decisions_are_named_final_and_append_only(tmp_path):
    st = CheckStore(tmp_path / "c.sqlite")
    st.save("a", run(A["clean"])[1])
    for args in (("", "release", "looks fine"), ("Ada", "release", "ok"), ("Ada", "burn", "looks fine"),
                 ("system:agent", "release", "looks fine")):
        with pytest.raises(DecisionError):
            st.decide("a", *args)
    assert st.decide("a", "Ada Obi", "release", "Known customer")["decision"]["officer"] == "Ada Obi"
    with pytest.raises(DecisionError, match="already"):
        st.decide("a", "Ada Obi", "hold", "Changed my mind")
    for sql in ("UPDATE decisions SET officer='x'", "DELETE FROM decisions", "DELETE FROM checks"):
        with pytest.raises(sqlite3.IntegrityError):
            st.db.execute(sql)


def test_web_flow_end_to_end():
    app = create_app(make=lambda is_sample: {"source": SampleSource(), "sanctions": sample_sanctions(), "provider": None,
                                   "tracer": Tracer(), "reviewer": None},
                     store=CheckStore(":memory:"), sample=True, planner="fixed rules", tracing="disabled",
                     hosted_eval=False)
    c = TestClient(app, base_url="http://127.0.0.1")
    page = c.get("/")
    tok = {"x-doomsday-token": page.text.split('name="token" content="')[1].split('"')[0]}
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert c.post("/api/checks", json={"address": A["indirect"]}).status_code == 403
    assert c.post("/api/checks", json={"address": "1abc"}, headers=tok).status_code == 422
    real = c.post("/api/checks", json={"address": "123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX"}, headers=tok)
    assert real.status_code == 422 and "cannot check a real address" in real.json()["detail"]
    assert c.get("/static/../web.py").status_code == 404
    assert TestClient(app, base_url="http://evil.example").get("/").status_code == 400
    cid = c.post("/api/checks", json={"address": A["indirect"]}, headers=tok).json()["id"]
    for _ in range(100):
        d = c.get(f"/api/checks/{cid}").json()
        if d["saved"]:
            break
        time.sleep(0.02)
    assert d["saved"]["result"]["advice"] == "hold" and d["events"][0]["kind"] == "screened"
    r = c.post(f"/api/checks/{cid}/decision", headers=tok,
               json={"officer": "Ada Obi", "decision": "hold", "reason": "Linked to a listed address"})
    assert r.json()["decision"]["decision"] == "hold"
    text = c.get("/metrics").text
    assert 'doomsday_decisions_total{decision="hold",followed_advice="true"}' in text
    assert 'doomsday_findings_total{origin="model",outcome="blocked"}' in text


def test_dashboard_and_alerts_only_use_metrics_that_exist():
    import json
    import re

    from prometheus_client import generate_latest

    from src.provenance import REPO_ROOT
    known = set(re.findall(r"^# TYPE (\S+)", generate_latest().decode(), re.MULTILINE))
    text = (REPO_ROOT / "ops/grafana/dashboards/agent.json").read_text(encoding="utf-8")
    json.loads(text)
    text += (REPO_ROOT / "ops/prometheus/alerts.yml").read_text(encoding="utf-8")
    used = {re.sub(r"_(bucket|sum|count)$", "", m) for m in re.findall(r"doomsday_\w+", text)}
    assert used and used <= known, used - known


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._b, self.headers = status, body, {}

    def iter_content(self, chunk_size):
        yield self._b

    def close(self):
        pass


class _Session:
    """Serves the sample ledger through the real Esplora URL layout."""

    def __init__(self, down=False):
        self.headers, self.s, self.down, self.urls = {}, SampleSource(), down, []

    def get(self, url, **_):
        import json
        self.urls.append(url)
        if self.down:
            return _Resp(404, b"no")
        kind, key, *rest = url.split("/api/")[1].split("/")
        body = self.s.tx(key) if kind == "tx" else self.s.address_txs(key) if rest else self.s.address(key)
        return _Resp(200, json.dumps(body).encode())


@pytest.mark.parametrize("down,advice", [(False, "hold"), (True, "hold")])
def test_live_source_uses_the_public_api_and_fails_safe(down, advice):
    from src.connectors.bitcoin import EsploraClient, EsploraConfig
    from src.withdrawal.sources import LiveSource
    ses = _Session(down)
    src = LiveSource(client=EsploraClient(EsploraConfig(min_interval_s=0, max_retries=0), session=ses))
    _, r = run(A["indirect"], source=src)
    assert r["advice"] == advice and r["source"] == "live" and r["requests"] == len(ses.urls)
    assert ("incomplete" in r["advice_reason"]) is down
    assert all(u.startswith("https://blockstream.info/api/") for u in ses.urls)


def test_a_real_listed_address_is_never_judged_with_sample_data():
    """Regression, 25 Dec 2026: sample mode said "release" for an address on the real OFAC list."""
    from src.withdrawal.sources import SAMPLE_ADDRESSES
    listed = "123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX"
    seen = []

    def make(is_sample):
        seen.append(is_sample)
        return {"source": SampleSource(), "sanctions": sample_sanctions() if is_sample else live_sanctions(),
                "provider": None, "tracer": Tracer(), "reviewer": None}
    app = create_app(make=make, store=CheckStore(":memory:"), sample=False, planner="x", tracing="off", hosted_eval=False)
    c = TestClient(app, base_url="http://127.0.0.1")
    tok = {"x-doomsday-token": c.get("/").text.split('name="token" content="')[1].split('"')[0]}
    cid = c.post("/api/checks", json={"address": listed}, headers=tok).json()["id"]
    for _ in range(100):
        d = c.get(f"/api/checks/{cid}").json()
        if d["saved"]:
            break
        time.sleep(0.02)
    assert seen == [False] and d["saved"]["result"]["advice"] == "escalate"
    assert not SAMPLE_ADDRESSES & set(live_sanctions().entries)


def test_model_is_told_to_finish_when_nothing_can_be_opened():
    unused = check_address("1BoatSLRHtKNngkdXEeobR76b53LETtpyT")
    prov = ScriptedProvider(responses=[{"action": "open", "node": "N0"}, {"action": "finish", "advice": "release"}],
                            max_calls=12)
    r = Investigation(unused, SampleSource(), sample_sanctions(), prov, code_leads=-1).run()
    assert "Nothing more can be opened" in prov.prompts[1][1]["content"]
    assert r["planner"] == "model" and "never been used" in r["advice_reason"]


def test_nested_action_replies_are_understood():
    _, r = run(A["clean"], [{"action": {"type": "open", "node": "n0"}}, {"action": {"tool": "finish"}, "advice": "release"}])
    assert r["planner"] == "model" and r["model_steps"] == 2


def test_each_step_keeps_its_own_picture_of_the_map():
    ev = []
    run(A["indirect"], events=ev)
    sizes = [len(d["graph"]["nodes"]) for _, d in ev if "graph" in d]
    assert sizes[0] == 1 and sizes == sorted(sizes) and sizes[-1] > sizes[1]


def test_failed_hosted_check_shows_its_cause_without_keys(monkeypatch):
    import sys
    import types

    from src.withdrawal.__main__ import hosted_reviewer

    class S:
        def key(self, _):
            return "secret-key-123"
    monkeypatch.setattr("src.withdrawal.futureagi.reachable", lambda *_: True)
    bad = types.SimpleNamespace(passed=None, status="completed", metadata={}, reason="quota used for secret-key-123")
    monkeypatch.setitem(sys.modules, "fi.evals", types.SimpleNamespace(evaluate=lambda *a, **k: bad))
    v = hosted_reviewer(S())("a", "b")
    assert v == {"status": "unavailable", "eval_id": None, "error": "quota used for [key]"}
    ev = []
    run(A["clean"], [{"action": "open", "node": "N0", "why": "N0 first"}, {"action": "finish", "advice": "hold", "why": "x"}],
        reviewer=lambda *_: v, events=ev)
    assert next(d for k, d in ev if k == "hosted_eval")["error"] == "quota used for [key]"
    assert next(d for k, d in ev if k == "opened")["why"] == "the destination first"


def test_eval_set_is_fixed_and_every_case_can_be_solved():
    from src.withdrawal import evals
    assert (len(evals.cases("dev")), len(evals.cases("heldout")), len(evals.cases("final")), len(evals.cases("fresh")), len(evals.cases("last"))) == (12, 15, 18, 18, 18)
    assert not {c["root"] for c in evals.cases("dev")} & {c["root"] for c in evals.cases("heldout")}
    for c in evals.cases("dev") + evals.cases("heldout") + evals.cases("final") + evals.cases("fresh") + evals.cases("last"):
        lead = next(o[2][0][0] for o in c["ledger"] if o[1][0][0] == c["listed"]) if c["kind"] != "clean" else None
        inv = Investigation(_addr(c["root"]), SampleSource(ledger=c["ledger"]), sample_sanctions(c["listed"]))
        inv._open(inv.graph.nodes[0], "", "test")
        assert len(inv.graph.nodes) == 12
        if lead:  # the lead is always on offer, one step away
            inv._open(next(n for n in inv.graph.nodes if n["address"] == _addr(lead)), "", "test")
            assert any(n["listed"] for n in inv.graph.nodes)
    rules = [evals.run_case(c, rule=evals.largest_first) for c in evals.cases("dev")]
    assert all(r["correct"] for r in rules if r["kind"] in ("largest", "clean"))


def test_holding_everything_scores_nothing_on_missed_links():
    from src.withdrawal import evals
    c = next(c for c in evals.cases("dev") if c["kind"] == "funder")
    prov = ScriptedProvider(responses=[{"action": "open", "node": "N0"}, {"action": "finish", "advice": "hold"}], max_calls=12)
    r = evals.run_case(c, prov, code_leads=-1)
    assert not r["found"] and not r["correct"]


def test_model_is_corrected_and_stays_in_charge_after_bad_replies():
    from src.withdrawal import evals
    c = next(c for c in evals.cases("dev") if c["kind"] == "funder")
    prov = ScriptedProvider(responses=[{"action": "open", "node": "N0"}, {"action": "open", "node": "N0"}, "nonsense",
                                       {"action": "finish", "advice": "release"}], max_calls=12)
    r = evals.run_case(c, prov, code_leads=-1)
    assert "N0 was already opened. You can open: N1" in prov.prompts[2][1]["content"]
    assert r["opened"][0] == "N0 by model" and r["opened"][1].endswith("by rules") and len(r["opened"]) == 2
    assert r["fallback_reason"] is None and len(r["rejected_replies"]) == 2 and r["found_by"] == "rules"


def test_code_opens_the_obvious_leads_and_the_model_gets_the_rest():
    from src.withdrawal import evals
    c = next(c for c in evals.cases("dev") if c["kind"] == "funder")
    prov = ScriptedProvider(responses=[{"action": "finish", "advice": "release"}], max_calls=12)
    r = evals.run_case(c, prov)  # a model that gives up at once still cannot miss an obvious lead
    assert r["found"] and r["found_by"] == "code" and r["planner"] == "model"
    assert [x.split()[-1] for x in r["opened"]] == ["code"] * 4
    first = prov.prompts[0][1]["content"]
    assert "Opens left: 2" in first and "N0 [already opened, cannot be chosen]" in first


def test_score_table_counts_risky_advice_and_hosted_checks():
    from src.withdrawal import evals
    c = next(c for c in evals.cases("dev") if c["kind"] == "funder")
    rows = []
    for status in ("passed", "failed", "unavailable"):
        prov = ScriptedProvider(responses=[{"action": "finish", "advice": "release", "why": "Looks normal."}], max_calls=12)
        rows.append(evals.run_case(c, prov, reviewer=lambda *_, s=status: {"status": s, "eval_id": None}))
    assert all(r["advice"] == "hold" and r["model_advice"] == "release" for r in rows)
    t = evals.table({"Rules": [evals.run_case(c)], "AI": rows})
    assert "| AI advice too risky, raised by code | - | 3 |" in t
    assert "| AI explanation checked by Future AGI | - | 1 passed, 1 failed, 1 could not run |" in t


def test_model_and_future_agi_both_see_the_whole_chain():
    """Regression, 26 Dec 2026: the link from the opened address back to N0 was missing, and the AI said release 13 times of 13."""
    from src.withdrawal import evals
    c = next(c for c in evals.cases("dev") if c["kind"] == "funder")
    prov, sent = ScriptedProvider(responses=[{"action": "finish", "advice": "hold", "why": "x"}], max_calls=12), []
    evals.run_case(c, prov, reviewer=lambda text, ev: sent.append(ev) or {"status": "passed", "eval_id": "e"})
    view = prov.prompts[0][1]["content"]
    chain = view.split("LISTED ADDRESS\n")[1].split("\n")[0]
    mid = chain.split(" - ")[1]
    assert chain.startswith("N0 - N") and chain.endswith("is LISTED)")
    assert f"{mid} [already opened, cannot be chosen] sent funds TO N0" in view
    assert "links these addresses in order: the destination, " in sent[0] and sent[0].count(" sent funds to ") >= 11


def test_view_without_opens_offers_nothing_to_open():
    from src.withdrawal.agent import _view
    inv = Investigation(A["clean"], SampleSource(), sample_sanctions())
    inv._open(inv.graph.nodes[0], "", "test")
    v = _view(inv.graph, 0)
    assert "[can open]" not in v and "TO CHOOSE FROM" not in v and "none found so far" in v


def test_position_in_the_list_does_not_reveal_the_lead():
    from src.withdrawal import evals
    seen = set()
    for c in evals.cases("dev") + evals.cases("heldout") + evals.cases("final") + evals.cases("fresh") + evals.cases("last"):
        if c["kind"] == "clean":
            continue
        inv = Investigation(_addr(c["root"]), SampleSource(ledger=c["ledger"]), sample_sanctions(c["listed"]))
        inv._open(inv.graph.nodes[0], "", "test")
        lead = next(o[2][0][0] for o in c["ledger"] if o[1][0][0] == c["listed"])
        seen.add(next(n["id"] for n in inv.graph.nodes if n["address"] == _addr(lead)))
    assert len(seen) >= 8


def test_small_repeated_links_survive_the_cap():
    from src.withdrawal.graph import MAX_LINKS_PER_OPEN
    ledger = [(f"big{i}", [(f"b{i}", 10**9)], [("capr", 9 * 10**8)], 100 + i) for i in range(30)]
    ledger += [(f"sm{i}", [("small", 2000)], [("capr", 1000)], 50 + i) for i in range(5)]
    inv = Investigation(_addr("capr"), SampleSource(ledger=ledger), sample_sanctions())
    inv._open(inv.graph.nodes[0], "", "test")
    assert len(inv.graph.nodes) == 1 + MAX_LINKS_PER_OPEN and _addr("small") in {n["address"] for n in inv.graph.nodes}


def test_model_view_sums_up_repeated_links():
    from src.withdrawal import evals
    from src.withdrawal.agent import _view
    c = next(c for c in evals.cases("dev") if c["kind"] == "repeated")
    inv = Investigation(_addr(c["root"]), SampleSource(ledger=c["ledger"]), sample_sanctions(c["listed"]))
    inv._open(inv.graph.nodes[0], "", "test")
    assert "sent funds TO N0 in 4 transactions" in _view(inv.graph, 5)


def test_unreachable_future_agi_never_claims_a_trace(monkeypatch):
    from src.withdrawal import futureagi
    monkeypatch.setattr(futureagi, "handshake", lambda *a, **k: "the secure connection was cut off")
    futureagi._cache.clear()

    class T(Tracer):
        def flush(self):
            raise AssertionError("must not wait for a dead server")

    def make(_):
        t = T()
        return {"source": SampleSource(), "sanctions": sample_sanctions(), "provider": None, "tracer": t, "reviewer": None}
    monkeypatch.setattr(Investigation, "run", (lambda run: lambda self: run(self) | {"trace_id": "a" * 32})(Investigation.run))
    app = create_app(make=make, store=CheckStore(":memory:"), sample=True, planner="x", tracing="configured", hosted_eval=False)
    c = TestClient(app, base_url="http://127.0.0.1")
    tok = {"x-doomsday-token": c.get("/").text.split('name="token" content="')[1].split('"')[0]}
    cid = c.post("/api/checks", json={"address": A["clean"]}, headers=tok).json()["id"]
    for _ in range(100):
        d = c.get(f"/api/checks/{cid}").json()
        if d["saved"]:
            break
        time.sleep(0.02)
    assert d["saved"]["result"]["trace_sent"] is False and c.get("/api/status").json()["reachable"] is False
    futureagi._cache.clear()


def test_recorded_pages_lead_with_pictures_and_hide_long_codes():
    import re

    from src.provenance import REPO_ROOT
    for name in ("analytics", "screening", "audit", "monitoring", "evaluations", "overview"):
        t = (REPO_ROOT / f"demo-site/workspace/{name}/index.html").read_text(encoding="utf-8")
        assert t.count("<!--visuals-->") == 1, name
        seen = re.sub(r"<svg.*?</svg>|<[^>]+>", " ", t.split("<body", 1)[1], flags=re.S)
        assert not re.search(r"\b[0-9a-f]{32,}\b", seen), name


def test_joined_site_is_inert_and_carries_no_decisions(tmp_path):
    import shutil

    from src.provenance import REPO_ROOT
    from src.withdrawal import site
    out, db = tmp_path / "site", tmp_path / "w.sqlite"
    shutil.copytree(REPO_ROOT / "demo-site", out)
    st, ev = CheckStore(db), []
    _, r = run(A["indirect"], events=ev)
    st.save("abc", r | {"source": "live", "events": [{"n": i, "kind": k, **d} for i, (k, d) in enumerate(ev)]})
    st.decide("abc", "Private Officer", "hold", "Private reason")
    assert site.build(out, db) == []
    js = (out / "static/recorded.js").read_text(encoding="utf-8")
    assert '"abc"' in js and "Private" not in js and "fetch(" not in js
    inner = (out / "investigate/index.html").read_text(encoding="utf-8")
    assert 'href="../index.html"' in inner and 'href="../address.html" title="New check"' in inner
    assert "follows stolen money" in (out / "index.html").read_text(encoding="utf-8")
    bitcoin = (out / "address.html").read_text(encoding="utf-8")
    assert "Check address" in bitcoin and 'href="index.html">Stolen payment' in bitcoin
    assert 'url=index.html' in (out / "payment.html").read_text(encoding="utf-8")


def test_front_page_and_recorded_pages_share_one_address_space():
    app = create_app(make=lambda s: {}, store=CheckStore(":memory:"), sample=True, planner="x", tracing="off", hosted_eval=False)
    c = TestClient(app, base_url="http://127.0.0.1")
    for path in ("/", "/index.html", "/address", "/address.html", "/investigate/index.html", "/workspace/overview/index.html",
                 "/q-status-all/index.html", "/static/theme.css", "/static/shell.js", "/static/replay.js", "/static/brand/favicon.svg"):
        assert c.get(path).status_code == 200, path
    assert "Check address" in c.get("/address").text
    assert "Check address" in c.get("/index.html").text  # without the payment mode, the Bitcoin check is the front page
