"""Shared offline fakes for agent tests: a fake Esplora client serving a real tx fixture."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from src.agents.evidence import EvidenceStore
from src.connectors.bitcoin import EsploraConfig, UpstreamError
from src.state import StateDB

FIX = Path(__file__).parent / "fixtures"
REAL_TX = json.loads((FIX / "segwit_tx.json").read_text(encoding="utf-8"))
TXID = REAL_TX["txid"]
BLOCK_HASH = REAL_TX["status"]["block_hash"]
HEIGHT = REAL_TX["status"]["block_height"]
ADDRESS = next(o["scriptpubkey_address"] for o in REAL_TX["vout"] if o.get("scriptpubkey_address"))
BASE58 = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
MISSING_TXID = "0" * 63 + "1"


class FakeEsplora:
    def __init__(self):
        self.config = EsploraConfig()
        self.requests_made = 0
        self.down = False
        self.txs = {TXID: copy.deepcopy(REAL_TX)}
        self.blocks = {BLOCK_HASH: {"id": BLOCK_HASH, "height": HEIGHT, "timestamp": 1_750_000_000,
                                    "tx_count": 3000, "size": 1_500_000, "weight": 3_990_000,
                                    "previousblockhash": "0" * 64, "merkle_root": "1" * 64}}
        self.addresses = {
            ADDRESS: {"address": ADDRESS, "chain_stats": {"tx_count": 4, "funded_txo_count": 3,
                      "funded_txo_sum": 125_000, "spent_txo_count": 2, "spent_txo_sum": 90_000}},
            BASE58: {"address": BASE58, "chain_stats": {"tx_count": 67984, "funded_txo_count": 83966,
                     "funded_txo_sum": 5_788_437_278, "spent_txo_count": 0, "spent_txo_sum": 0}},
        }

    def _req(self):
        self.requests_made += 1
        if self.down:
            raise UpstreamError("source down", status=503)

    def tx(self, txid):
        self._req()
        if txid not in self.txs:
            raise UpstreamError("Transaction not found", status=404)
        return copy.deepcopy(self.txs[txid])

    def block(self, bh):
        self._req()
        if bh not in self.blocks:
            raise UpstreamError("Block not found", status=404)
        return copy.deepcopy(self.blocks[bh])

    def block_hash_at(self, h):
        self._req()
        for bh, b in self.blocks.items():
            if b["height"] == h:
                return bh
        raise UpstreamError("not found", status=404)

    def address(self, a):
        self._req()
        if a not in self.addresses:
            raise UpstreamError("not found", status=400)
        return copy.deepcopy(self.addresses[a])

    def address_txs(self, a):
        self._req()
        return [copy.deepcopy(REAL_TX)] if a == ADDRESS else []


def make_signal(db: StateDB, name="repeated_amounts", status="ALERT") -> dict:
    out = next(o for o in REAL_TX["vout"])
    sig = {"signal_id": f"{BLOCK_HASH}:{name}", "name": name, "height": HEIGHT, "block_hash": BLOCK_HASH,
           "status": status, "score": 8.136364, "threshold": 3.5, "sample_size": 11234,
           "reference_heights": list(range(HEIGHT - 8, HEIGHT)),
           "evidence": {"value_sats": out["value"], "count": 399, "distinct_txids": 1,
                        "outputs": [{"txid": TXID, "vout": 0, "value_sats": out["value"],
                                     "script_type": "p2wpkh"}]},
           "explanation": "Most repeated non-dust amount (test).", "method": "test", "caveat": "test"}
    db.save_signal(sig, "2026-12-19T00:00:00Z")
    return sig


def make_env():
    db = StateDB(":memory:")
    fake = FakeEsplora()
    store = EvidenceStore(db, client_factory=lambda: fake)
    return db, fake, store
