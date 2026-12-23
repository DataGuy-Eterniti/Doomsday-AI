"""Address derivation from output scripts, cross-checked against real Esplora data and BIP test vectors."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.connectors.addresses import base58check, script_to_address, segwit_address

ROOT = Path(__file__).resolve().parents[1]


def _esplora_pairs():
    txs = [json.loads((ROOT / "tests" / "fixtures" / "segwit_tx.json").read_text(encoding="utf-8"))]
    snap = ROOT / "evals" / "e005" / "evidence_snapshot.json"
    txs += list(json.loads(snap.read_text(encoding="utf-8"))["tx"].values())
    for tx in txs:
        for o in tx.get("vout", []):
            yield o
        for v in tx.get("vin", []):
            if v.get("prevout"):
                yield v["prevout"]


def test_matches_esplora_on_real_scripts():
    seen = set()
    for o in _esplora_pairs():
        t = o.get("scriptpubkey_type")
        if t in ("unknown", "v1_p2a"):  # anchors: no address used for screening
            continue
        assert script_to_address(bytes.fromhex(o["scriptpubkey"])) == o.get("scriptpubkey_address"), o
        seen.add(t)
    assert {"p2pkh", "p2sh", "v0_p2wpkh", "v0_p2wsh", "v1_p2tr"} <= seen


def test_bip_vectors():
    # BIP-173 (witness v0) and BIP-350 (witness v1 / bech32m) mainnet vectors
    assert script_to_address(bytes.fromhex("0014751e76e8199196d454941c45d1b3a323f1433bd6")) == \
        "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    assert segwit_address(1, bytes.fromhex("79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")) == \
        "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0"
    # genesis coinbase key's P2PKH address
    assert base58check(0, bytes.fromhex("62e907b15cbf27d5425399ebf6f0fb50ebb88f18")) == "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"


@pytest.mark.parametrize("script", ["6a0401020304", "51024e73", "4104" + "00" * 64 + "ac", "", "0014" + "00" * 19])
def test_no_address_for_nonstandard_or_unaddressable(script):
    assert script_to_address(bytes.fromhex(script)) is None


def test_parser_and_state_store_addresses(tmp_path):
    from src.connectors.bitcoin_raw import parse_tx
    from src.state import StateDB

    raw = bytes.fromhex((ROOT / "tests" / "fixtures" / "segwit_tx.hex").read_text(encoding="ascii").strip())
    meta = json.loads((ROOT / "tests" / "fixtures" / "segwit_tx.json").read_text(encoding="utf-8"))
    tx = parse_tx(raw)
    assert [o.address for o in tx.outputs] == [o.get("scriptpubkey_address") for o in meta["vout"]]
    # migration: an old outputs table without the address column gains it
    import sqlite3
    p = tmp_path / "old.sqlite"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE outputs (height INTEGER NOT NULL, tx_index INTEGER NOT NULL, txid TEXT NOT NULL, "
                "vout INTEGER NOT NULL, value_sats INTEGER NOT NULL, script_type TEXT NOT NULL, "
                "is_coinbase INTEGER NOT NULL, PRIMARY KEY (txid, vout))")
    con.commit()
    con.close()
    db = StateDB(p)
    assert "address" in {r[1] for r in db.conn.execute("PRAGMA table_info(outputs)")}
