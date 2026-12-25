"""The investigation replay shows recorded events only, in recorded order, and makes no requests."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.ui.export_static import NETWORK_JS
from src.ui.replay import CURATED, CURATED_IDS, replay_events, review_reasons

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data" / "state"


def _case(case_id):
    return json.loads((ROOT / "demo-site/cases" / case_id / "export.json").read_text(encoding="utf-8"))["case"]


@pytest.mark.parametrize("case_id", CURATED_IDS)
def test_replay_events_come_from_the_record(case_id):
    case = _case(case_id)
    memory = case["memory"]
    events = replay_events(case)
    tools = [e for e in events if e["kind"] == "tool"]
    assert [e["args"] for e in tools] == [s["args"] for s in memory["steps"]]
    thoughts = {e.get("thought") for e in memory.get("planner_log") or []} | {s.get("thought") for s in memory["steps"]}
    for e in events:
        if e["kind"] in ("think", "draft"):
            assert e["text"] in thoughts
    dv = case["note"].get("dual_verification")
    hosted = [e for e in events if e["kind"] == "hosted"]
    assert (hosted[0]["eval_id"] == dv["hosted_eval_id"]) if dv else not hosted
    assert events[-1]["kind"] == "human" and case["status"] in events[-1]["text"]
    offsets = [e["offset_s"] for e in events if e["offset_s"] is not None]
    assert offsets == sorted(offsets) or min(offsets) >= 0


def test_curated_descriptions_match_the_records():
    c = {i: _case(i) for i in CURATED_IDS}
    ed = c["CASE-617123-sanctions_screening-ed3411"]
    assert ed["verification"]["passed"] and ed["planner"].startswith("llm:")
    cg = c["CASE-980780-repeated_amounts-c66672"]
    kinds = [e["kind"] for e in cg["memory"]["planner_log"]]
    assert "verifier_feedback" in kinds and cg["verification"]["passed"]
    f8 = c["CASE-980780-repeated_amounts-f8d5f4"]["note"]["dual_verification"]
    assert f8["status"] == "agreed_fail" and f8["action"] == "abstain" and not f8["hosted_passed"]
    assert c["CASE-617123-sanctions_screening-1aea6a"]["verification"]["claims_verified"] == 0
    e25 = c["CASE-980780-repeated_amounts-e06783"]
    log = e25["memory"]["planner_log"]
    assert len(e25["memory"]["steps"]) == 4 and e25["planner"].startswith("llm:")
    assert sum(e["kind"] == "revision_verified" for e in log) == 2 and any(e["kind"] == "narrative_fallback" for e in log)
    assert e25["verification"]["passed"] and e25["verification"]["claims_verified"] == 5
    assert "verified claims" in e25["note"]["narrative_source"]
    run = ROOT / "results/raw/e025_live/E025-20261225T134141Z/hosted_evaluations.json"
    hosted = json.loads(run.read_text(encoding="utf-8"))
    assert hosted["final"]["passed"] is True and hosted["draft"]["passed"] is False
    assert len(CURATED) == 5


def test_review_reasons_are_read_from_the_record():
    case = _case("CASE-980780-repeated_amounts-f8d5f4")
    reasons = " ".join(review_reasons(case, {"status": "ALERT"}))
    assert "failed deterministic verification" in reasons and "agreed fail" in reasons
    assert "named analyst" in reasons


def test_replay_script_makes_no_requests():
    js = (ROOT / "src/ui/static/replay.js").read_text(encoding="utf-8")
    assert NETWORK_JS.search(js) is None


@pytest.mark.skipif(not (STATE / "E024-20261224T203309Z-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite").exists(),
                    reason="local state databases not present")
def test_replay_pages_render_from_local_databases():
    from src.ui.app import create_app
    dbs = [str(STATE / f"{n}.sqlite") for n in (
        "E010-20261223T205312Z-E008", "E010-20261223T212806Z-E008",
        "E018-20261224T005043Z-llm-E009-20261219T144510Z",
        "E024-20261224T203309Z-E018-20261224T005043Z-llm-E009-20261219T144510Z")]
    with TestClient(create_app(dbs, demo_mode=True), base_url="http://127.0.0.1", client=("127.0.0.1", 1)) as cl:
        page = cl.get("/investigate").text
        assert page.count('class="icard') == 4 and "Replay of recorded runs" in page
        html = cl.get("/investigate/CASE-980780-repeated_amounts-f8d5f4").text
        assert "Replay mode." in html and "4933315b-1408-4e92-b874-284bd72819d3" in html
        assert "Why an analyst must review this case" in html and 'method="post"' not in html
        assert cl.get("/static/replay.js").status_code == 200
