"""Sanctions screening: OFAC parsing and bounded download, the screening signal, verifier refs, tools, agent,
LLM fallback and the planner log. Offline: a SYNTHETIC sanctions list over a REAL fixture transaction."""

from __future__ import annotations

import hashlib
import json

import pytest

from src.agents.investigator import Investigator
from src.agents.tools import ToolRegistry
from src.agents.verification import CONTRADICTED, UNVERIFIABLE, VERIFIED, ClaimVerifier
from src.connectors.ofac import (OfacDownloadError, SanctionsList, download_sdn_xml, load_sanctions_list,
                                 parse_sdn_xml, redact_url)
from src.detection.screening import SCREENING_HIT, sanctions_screening
from src.llm import ScriptedProvider
from src.observability.tracing import Tracer
from tests.agent_fakes import ADDRESS, BASE58, BLOCK_HASH, HEIGHT, REAL_TX, TXID, make_env

VOUT = next(i for i, o in enumerate(REAL_TX["vout"]) if o.get("scriptpubkey_address") == ADDRESS)
VALUE = REAL_TX["vout"][VOUT]["value"]
SOURCE = {"run_id": "E007-TEST", "raw_sha256": "0" * 64, "publish_info": {"Publish_Date": "12/18/2026"}}

SYNTH_XML = f"""<?xml version="1.0" standalone="yes"?>
<sdnList xmlns="https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/XML">
  <publshInformation><Publish_Date>12/18/2026</Publish_Date><Record_Count>2</Record_Count></publshInformation>
  <sdnEntry><uid>100</uid><lastName>SYNTHETIC ENTITY</lastName><sdnType>Entity</sdnType>
    <programList><program>CYBER2</program></programList>
    <idList>
      <id><uid>1</uid><idType>Digital Currency Address - XBT</idType><idNumber>{ADDRESS}</idNumber></id>
      <id><uid>2</uid><idType>Digital Currency Address - ETH</idType><idNumber>0xabc</idNumber></id>
      <id><uid>3</uid><idType>Digital Currency Address - XBT</idType><idNumber>TUCsTq7TofTCJRRoHk6RvhMoS2mJLm5Yzq</idNumber></id>
    </idList></sdnEntry>
  <sdnEntry><uid>200</uid><firstName>Jane</firstName><lastName>SYNTHETIC</lastName><sdnType>Individual</sdnType>
    <idList><id><uid>4</uid><idType>Digital Currency Address - XBT</idType><idNumber>{BASE58}</idNumber></id></idList>
  </sdnEntry>
</sdnList>""".encode()


def synthetic_list() -> SanctionsList:
    _, good, _ = parse_sdn_xml(SYNTH_XML)
    return SanctionsList.from_records([g.to_dict() for g in good], SOURCE)


# ------------------------------------------------------------------ OFAC parsing / download
def test_parse_sdn_xml_extracts_only_valid_xbt():
    info, good, bad = parse_sdn_xml(SYNTH_XML)
    assert info["Publish_Date"] == "12/18/2026" and info["sdn_entries_parsed"] == 2
    assert [(g.address, g.sdn_uid, g.sdn_name) for g in good] == [(ADDRESS, "100", "SYNTHETIC ENTITY"),
                                                                    (BASE58, "200", "Jane SYNTHETIC")]
    assert good[0].programs == ("CYBER2",)
    assert len(bad) == 1 and bad[0]["idNumber"].startswith("TUCs")  # non-Bitcoin id labelled XBT is reported


class _Resp:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), 7):
            yield self._body[i:i + 7]

    def close(self):
        pass


class _Session:
    def __init__(self, script):
        self.script, self.urls = list(script), []

    def get(self, url, **kw):
        assert kw.get("allow_redirects") is False
        self.urls.append(url)
        return self.script.pop(0)


S3 = "https://wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com/Published/x/SDN.XML?X-Amz-Security-Token=SECRET"


def test_download_follows_allowlisted_redirect_and_redacts_tokens():
    s = _Session([_Resp(302, headers={"Location": S3}), _Resp(200, SYNTH_XML, {"Content-Type": "text/xml"})])
    dl = download_sdn_xml(session=s)
    assert dl.content == SYNTH_XML and dl.sha256 == hashlib.sha256(SYNTH_XML).hexdigest()
    assert "SECRET" not in json.dumps(dl.to_dict()) and dl.final_url.endswith("SDN.XML?[query redacted]")
    assert redact_url(S3) == S3.split("?")[0] + "?[query redacted]"


def test_download_refuses_foreign_redirect_and_enforces_cap():
    with pytest.raises(OfacDownloadError, match="non-allow-listed"):
        download_sdn_xml(session=_Session([_Resp(302, headers={"Location": "https://evil.example.com/x"})]))
    with pytest.raises(OfacDownloadError, match="exceeded cap"):
        download_sdn_xml(session=_Session([_Resp(200, b"x" * 100)]), max_bytes=50)
    with pytest.raises(OfacDownloadError):
        download_sdn_xml("http://sanctionslistservice.ofac.treas.gov/x", session=_Session([]))


def test_load_sanctions_list_checks_checksum(tmp_path):
    recs = [g.to_dict() for g in parse_sdn_xml(SYNTH_XML)[1]]
    body = json.dumps(recs, sort_keys=True, separators=(",", ":")).encode()
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source": SOURCE, "addresses": recs, "addresses_sha256": hashlib.sha256(body).hexdigest()}))
    assert len(load_sanctions_list(p)) == 2
    p.write_text(json.dumps({"source": SOURCE, "addresses": recs[:1], "addresses_sha256": hashlib.sha256(body).hexdigest()}))
    with pytest.raises(ValueError, match="checksum"):
        load_sanctions_list(p)


# ------------------------------------------------------------------ screening signal
def _db_with_block(listed_output=True):
    db, fake, store = make_env()
    db.execute("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (HEIGHT, BLOCK_HASH, "0" * 64, 1_750_000_000, 1, 2, "0" * 64, 1, 1, "test", "2026-12-19T00:00:00Z"))
    rows = [(HEIGHT, 0, TXID, VOUT, VALUE, "p2wpkh", 0, ADDRESS if listed_output else "bc1qnotlisted"),
            (HEIGHT, 0, TXID, 99, 1, "op_return", 0, None)]
    db.conn.executemany("INSERT INTO outputs (height, tx_index, txid, vout, value_sats, script_type, is_coinbase, "
                        "address) VALUES (?,?,?,?,?,?,?,?)", rows)
    db.commit()
    return db, fake, store


def test_screening_signal_hit_clean_and_no_list():
    db, _, _ = _db_with_block()
    sig = sanctions_screening(db, HEIGHT, synthetic_list())
    assert sig.status == SCREENING_HIT and sig.score == 1.0
    h = sig.evidence["hits"][0]
    assert (h["address"], h["txid"], h["vout"], h["sdn_uid"], h["side"]) == (ADDRESS, TXID, VOUT, "100", "output")
    assert sig.evidence["coverage"]["outputs_with_address"] == 1 and "not a determination" in sig.caveat
    assert sanctions_screening(db, HEIGHT, None).status == "INSUFFICIENT_EVIDENCE"
    db2, _, _ = _db_with_block(listed_output=False)
    assert sanctions_screening(db2, HEIGHT, synthetic_list()).status == "NORMAL"
    # input hits come from bounded prevout screening
    sig_in = sanctions_screening(db2, HEIGHT, synthetic_list(),
                                 [(BASE58, {"side": "input", "txid": TXID, "vin": 0, "value_sats": 5})], 1)
    assert sig_in.status == SCREENING_HIT and sig_in.evidence["hits"][0]["side"] == "input"


def test_lookup_is_exact_and_case_sensitive():
    sl = synthetic_list()
    assert sl.lookup(BASE58) and not sl.lookup(BASE58.lower()) and not sl.lookup(f" {BASE58}")


# ------------------------------------------------------------------ verifier
def test_verifier_sanctions_refs():
    db, _, store = _db_with_block()
    v = ClaimVerifier(store, db, synthetic_list())

    def c(text, *refs):
        return v.verify_claim({"id": "C1", "text": text, "refs": list(refs)})
    ok = c(f"Address {ADDRESS} matches the OFAC SDN list dated 12/18/2026 (SDN entry uid 100).",
           {"type": "sanctions", "id": ADDRESS, "field": "listed", "value": True},
           {"type": "sanctions", "id": ADDRESS, "field": "sdn_uid", "value": "100"},
           {"type": "sanctions", "id": ADDRESS, "field": "list_publish_date", "value": "12/18/2026"})
    assert ok.outcome == VERIFIED, ok.reasons
    wrong = c(f"Address {ADDRESS} is SDN entry uid 999.", {"type": "sanctions", "id": ADDRESS, "field": "sdn_uid", "value": "999"})
    assert wrong.outcome == CONTRADICTED
    not_listed = c(f"Address {BASE58[:-1]}b is listed.", {"type": "sanctions", "id": BASE58[:-1] + "b", "field": "listed", "value": True})
    assert not_listed.outcome == CONTRADICTED
    lower = c("listed", {"type": "sanctions", "id": BASE58.lower(), "field": "listed", "value": True})
    assert lower.outcome == CONTRADICTED
    no_list = ClaimVerifier(store, db, None).verify_claim(
        {"id": "C1", "text": "x", "refs": [{"type": "sanctions", "id": ADDRESS, "field": "listed", "value": True}]})
    assert no_list.outcome == UNVERIFIABLE


def test_verifier_flags_sanctions_violation_wording():
    from src.agents.verification import allegation_sentences
    assert allegation_sentences("The sender violated sanctions.")
    assert allegation_sentences("This is sanctions evasion.")
    assert not allegation_sentences("The address matches an address published on the OFAC SDN list.")


# ------------------------------------------------------------------ tools and agent
def test_tools_screen_fetched_transactions_and_addresses():
    db, _, store = _db_with_block()
    from src.agents.tools import CaseMemory
    mem = CaseMemory("C", {"signal_id": "x"})
    t = ToolRegistry(db, store, mem, Tracer(), sanctions=synthetic_list())
    obs = t.call("fetch_tx", {"txid": TXID})["observation"]
    assert obs["sanctions_screening"]["hit_count"] >= 1
    assert t.call("screen_address", {"address": ADDRESS})["observation"]["listed"] is True
    assert t.call("screen_address", {"address": ADDRESS.upper()})["ok"] is False  # non-canonical rejected
    assert t.call("fetch_address_history", {"address": ADDRESS})["observation"]["sanctions_screening"]["hit_count"] >= 1


def _screening_agent(provider=None):
    db, fake, store = _db_with_block()
    sl = synthetic_list()
    sig = sanctions_screening(db, HEIGHT, sl).to_dict()
    db.save_signal(sig, "2026-12-19T00:00:00Z")
    inv = Investigator(lambda m, tr: ToolRegistry(db, store, m, tr, sanctions=sl), provider=provider)
    return inv, sig


def test_deterministic_screening_case_note_verifies():
    inv, sig = _screening_agent()
    res = inv.investigate(sig, Tracer())
    assert res.verification["passed"], res.verification
    texts = " ".join(c["text"] for c in res.final_note["claims"])
    assert "exactly matches an XBT address published on the OFAC SDN list" in texts
    assert "screening" in res.final_note["disclaimer"] and "not a determination" in res.final_note["disclaimer"]
    kinds = [e["kind"] for e in res.memory["planner_log"]]
    assert kinds[0] == "plan" and "verification" in kinds


class _Broken:
    name, model, calls = "broken", "broken-model", 0

    def complete(self, messages, json_mode=False):
        raise ConnectionError("provider unreachable")


def test_llm_failure_falls_back_to_deterministic_and_is_logged():
    inv, sig = _screening_agent(provider=_Broken())
    res = inv.investigate(sig, Tracer())
    assert "fallback" in res.planner and res.verification["passed"]
    fb = [e for e in res.memory["planner_log"] if e["kind"] == "fallback"]
    assert fb and "ConnectionError" in fb[0]["reason"]


def test_llm_planner_log_records_every_thought_and_tool_call():
    note = {"headline": "Sanctions screening hit for analyst review.", "claims": [
        {"id": "C1", "text": f"Address {ADDRESS} exactly matches an address on the OFAC SDN list.",
         "refs": [{"type": "sanctions", "id": ADDRESS, "field": "listed", "value": True}]}],
            "assessment": "Exact match for analyst review.", "uncertainty": "Listing may postdate the transaction.",
            "recommended_action": "analyst_review", "insufficient_evidence": False}
    prov = ScriptedProvider(responses=[
        {"thought": "Plan: read the signal, then screen the hit address.", "action": {"tool": "get_signals", "args": {"block_hash": BLOCK_HASH}}},
        {"thought": "Confirm the listing directly.", "action": {"tool": "screen_address", "args": {"address": ADDRESS}}},
        {"thought": "Enough evidence; write the note.", "action": {"tool": "finish"}, "case_note": note}])
    inv, sig = _screening_agent(provider=prov)
    res = inv.investigate(sig, Tracer())
    log = res.memory["planner_log"]
    replies = [e for e in log if e["kind"] == "llm_reply"]
    assert [e["tool"] for e in replies] == ["get_signals", "screen_address", "finish"]
    assert replies[0]["thought"].startswith("Plan:") and res.memory["plan"][0].startswith("Plan:")
    assert [s["tool"] for s in res.memory["steps"]] == ["get_signals", "screen_address"]
    assert res.verification["passed"] and res.planner.startswith("llm:")
