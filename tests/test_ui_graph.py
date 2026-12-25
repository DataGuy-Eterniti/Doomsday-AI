"""Evidence graph: built only from checked claim references, status carried through, served with the case page."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.compliance.cases import CaseStore
from src.state import StateDB
from src.ui.app import create_app
from src.ui.graph import build_graph, trace_steps
from src.ui.security import AccessConfig

BLOCK, TX1, TX2 = "0" * 20 + "b" * 44, "a" * 64, "c" * 64
ADDR_IN, ADDR_OUT = "3ES6pqCueDPCnC4hCqhhYuey6gyiRJZw6E", "1Hhe61Bwxs8Hd2WxzWY9FQyZicBiZGeSNW"


def ref(t, i, f, v, outcome="VERIFIED"):
    return {"type": t, "id": i, "field": f, "claimed": v, "actual": v, "outcome": outcome, "reason": ""}


def results(out_outcome="VERIFIED"):
    return [
        {"claim_id": "C1", "outcome": "VERIFIED", "refs": [ref("block", BLOCK, "height", 617123), ref("block", BLOCK, "tx_count", 2693)]},
        {"claim_id": "C2", "outcome": "VERIFIED", "refs": [ref("tx", TX1, "inputs[82].address", ADDR_IN),
                                                           ref("tx", TX1, "inputs[82].value_sats", 600390000)]},
        {"claim_id": "C3", "outcome": out_outcome, "refs": [ref("tx", TX1, "outputs[0].address", ADDR_OUT, out_outcome),
                                                            ref("tx", TX1, "outputs[0].value_sats", 2700000000)]},
        {"claim_id": "C4", "outcome": "VERIFIED", "refs": [ref("sanctions", ADDR_IN, "listed", True),
                                                           ref("sanctions", ADDR_IN, "sdn_uid", "36216"),
                                                           ref("sanctions", ADDR_IN, "sdn_name", "HYDRA MARKET")]},
        {"claim_id": "C5", "outcome": "VERIFIED", "refs": [ref("tx", TX1, "block_height", 617123),
                                                           ref("tx", TX2, "block_height", 617123)]},
    ]


def edges_of(g):
    return {(e["src"], e["dst"], e["kind"]) for e in g["edges"]}


def test_graph_edges_come_only_from_cited_refs():
    g = build_graph(results())
    assert edges_of(g) == {
        (f"addr:{ADDR_IN}", f"tx:{TX1}", "input"),
        (f"tx:{TX1}", f"addr:{ADDR_OUT}", "output"),
        (f"addr:{ADDR_IN}", "sdn:36216", "listed"),
        (f"block:{BLOCK}", f"tx:{TX1}", "contains"),
        (f"block:{BLOCK}", f"tx:{TX2}", "contains"),
    }
    # ADDR_OUT has no sanctions reference, so it is not linked to the entity.
    assert not any(e["src"] == f"addr:{ADDR_OUT}" for e in g["edges"])
    assert g["counts"] == {"transactions": 2, "addresses": 2, "entities": 1, "sdn_matches": 1, "unverified": 0}
    nodes = {n["key"]: n for n in g["nodes"]}
    assert nodes[f"addr:{ADDR_IN}"]["sub"] == "OFAC SDN exact match"
    assert nodes[f"addr:{ADDR_IN}"]["claims"] == "C2 C4"
    assert nodes[f"block:{BLOCK}"]["label"] == "Block 617123"
    labels = {e["label"] for e in g["edges"] if e["kind"] == "output"}
    assert labels == {"out[0] · 27.00000000 BTC"}


def test_graph_marks_failed_references():
    g = build_graph(results(out_outcome="CONTRADICTED"))
    nodes = {n["key"]: n for n in g["nodes"]}
    out_edge = next(e for e in g["edges"] if e["kind"] == "output")
    assert out_edge["status"] == "CONTRADICTED" and nodes[f"addr:{ADDR_OUT}"]["status"] == "CONTRADICTED"
    assert nodes[f"addr:{ADDR_IN}"]["status"] == "VERIFIED"
    assert g["counts"]["unverified"] >= 2


def test_graph_absent_without_transactions_or_addresses():
    assert build_graph([{"claim_id": "C1", "refs": [ref("signal", "s", "score", 5.0)]}]) is None
    assert build_graph([]) is None


def test_trace_steps_end_with_verifier_and_pending_analyst():
    memory = {"signal_id": "x:sanctions_screening",
              "steps": [{"tool": "fetch_tx", "args": {"txid": TX1}, "ok": True, "evidence_id": "E1"},
                        {"tool": "verify_claim", "args": {"claim": {"id": "C1"}}, "ok": False}]}
    t = trace_steps(memory, {"claims_verified": 3, "claims_total": 4, "passed": False}, "pending")
    assert [s["kind"] for s in t] == ["signal", "tool", "tool", "verify", "human"]
    assert t[1]["detail"] == "aaaaaa…aaaa" and t[1]["evidence"] == "E1"
    assert t[2]["detail"] == "" and t[2]["ok"] is False
    assert t[3]["detail"] == "3/4 claims" and t[3]["ok"] is False
    assert t[4]["pending"] is True


def test_case_page_renders_graph_and_serves_script(tmp_path):
    p = str(tmp_path / "s.sqlite")
    db = StateDB(p)
    ver = {"passed": True, "claims_total": 5, "claims_verified": 5, "narrative_flags": [], "results": results(),
           "removed_claims": []}
    note = {"headline": "Screening <hit>", "height": 617123, "block_hash": BLOCK, "assessment": "a", "uncertainty": "u",
            "recommended_action": "analyst_review", "disclaimer": "d", "evidence_index": {}, "claims": []}
    CaseStore(db).create("CASE-G-1", BLOCK + ":sanctions_screening", BLOCK, note, ver, {"steps": []}, "llm:test")
    db.conn.close()
    c = TestClient(create_app([p], access=AccessConfig("a.analyst", "test-password-123456")))
    c.auth = ("a.analyst", "test-password-123456")
    d = c.get("/cases/CASE-G-1")
    assert d.status_code == 200
    assert 'id="evidence-graph"' in d.text and "HYDRA MARKET" in d.text and 'id="claim-C4"' in d.text
    assert 'href="#claim-C2"' in d.text            # works without JavaScript: node links to its first claim
    assert f'data-link="https://blockstream.info/tx/{TX1}"' in d.text
    assert "Screening &lt;hit&gt;" in d.text and "<hit>" not in d.text
    assert "<script>" not in d.text                 # no inline script; the CSP stays strict
    js = c.get("/static/graph.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("application/javascript")
    assert "default-src 'self'" in js.headers["content-security-policy"]
    assert TestClient(c.app).get("/static/graph.js").status_code == 401   # still behind analyst auth


def test_failed_sanctions_listing_is_not_counted_as_a_match():
    rs = results()
    rs[3]["refs"] = [dict(r, outcome="UNSUPPORTED") for r in rs[3]["refs"]]
    g = build_graph(rs)
    assert g["counts"]["sdn_matches"] == 0
    assert next(e for e in g["edges"] if e["kind"] == "listed")["status"] == "UNSUPPORTED"


def test_planner_labels():
    from src.ui.app import planner_label
    assert planner_label("deterministic-template (no LLM)") == "Deterministic template (no LLM)"
    assert planner_label("deterministic-template (no LLM) [fallback after LLM failure]") == \
        "Deterministic template · fallback after LLM failure"
    assert planner_label("llm:test") == "Live LLM · test"
    assert planner_label("llm:nvidia:nvidia/nemotron-x [claims compiled from tool evidence]") == \
        "Live LLM · nvidia/nemotron-x · claims compiled from evidence"
    assert "did not finish" in planner_label("llm:nvidia:m [claims and narrative from template: LLM did not finish its note]")
    e025 = planner_label("llm:nvidia:m [claims compiled from tool evidence] [narrative compiled from verified claims]")
    assert "(fallback)" in e025 and "narrative compiled from verified claims" in e025


def test_queue_lists_a_case_copied_into_two_databases_once(tmp_path):
    paths = []
    for n in ("a", "b"):
        p = str(tmp_path / f"{n}.sqlite")
        db = StateDB(p)
        ver = {"passed": True, "claims_total": 5, "claims_verified": 5, "narrative_flags": [], "results": results()}
        note = {"headline": "Same case", "height": 617123, "block_hash": BLOCK, "claims": []}
        CaseStore(db).create("CASE-DUP", BLOCK + ":sanctions_screening", BLOCK, note, ver, {"steps": []}, "llm:test")
        db.conn.close()
        paths.append(p)
    c = TestClient(create_app(paths, access=AccessConfig("a.analyst", "test-password-123456")))
    c.auth = ("a.analyst", "test-password-123456")
    q = c.get("/?status=all").text
    assert q.count('href="/cases/CASE-DUP"') == 1 and "all <b>1</b>" in q
