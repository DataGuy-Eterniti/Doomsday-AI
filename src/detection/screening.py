"""Sanctions screening signal: exact matches of block addresses against the OFAC SDN XBT addresses.

A match is a **screening hit for analyst review** (status ``SCREENING_HIT``), never a determination of
wrongdoing. Coverage is always reported:
* outputs: every output of the block (addresses derived from scripts at ingestion);
* inputs: raw blocks do not carry the spent outputs' addresses, so input screening needs Esplora prevouts
  (25 transactions per request). It is bounded by ``input_pages`` and the coverage is recorded.
"""

from __future__ import annotations

from typing import Any

from src.connectors.ofac import SCREENING_CAVEAT, SanctionsList
from src.detection.signals import INSUFFICIENT, NORMAL, Signal
from src.state import StateDB

SCREENING_HIT = "SCREENING_HIT"
TXS_PER_PAGE = 25


def list_version(sl: SanctionsList) -> dict[str, Any]:
    s = sl.source
    return {"publisher": "OFAC", "list": "SDN", "publish_date": s.get("publish_info", {}).get("Publish_Date"),
            "raw_sha256": s.get("raw_sha256"), "extract_run_id": s.get("run_id"), "distinct_addresses": len(sl)}


def screen_block_inputs(client, block_hash: str, start_indices: list[int]) -> tuple[list[dict], int]:
    """Screen-ready (address, context) pairs from the prevouts of the given 25-tx pages. Returns (pairs, txs)."""
    pairs, n = [], 0
    for start in start_indices:
        for i, tx in enumerate(client.block_txs(block_hash, start)):
            n += 1
            for vin_i, v in enumerate(tx.get("vin", [])):
                p = v.get("prevout") or {}
                pairs.append((p.get("scriptpubkey_address"),
                              {"side": "input", "txid": tx["txid"], "vin": vin_i, "value_sats": p.get("value"),
                               "tx_index": start + i}))
    return pairs, n


def sanctions_screening(db: StateDB, height: int, sanctions: SanctionsList | None,
                        input_pairs: list | None = None, input_txs_screened: int = 0,
                        max_evidence: int = 10) -> Signal:
    blk = db.block_by_height(height)
    if blk is None:
        raise KeyError(f"block {height} not stored")
    method = "Exact, case-sensitive address match against OFAC SDN 'Digital Currency Address - XBT' entries"
    if sanctions is None or len(sanctions) == 0:
        return Signal("sanctions_screening", height, blk["hash"], INSUFFICIENT, None, None, 0, [], {},
                      "No verified sanctions list loaded; screening not performed.", method,
                      caveat=SCREENING_CAVEAT)
    rows = db.query("SELECT txid, vout, value_sats, script_type, address FROM outputs WHERE height = ?", (height,))
    pairs = [(r["address"], {"side": "output", "txid": r["txid"], "vout": r["vout"], "value_sats": r["value_sats"],
                             "script_type": r["script_type"]}) for r in rows]
    n_addr = sum(1 for r in rows if r["address"])
    hits = sanctions.screen(pairs + list(input_pairs or []))
    hits.sort(key=lambda h: (h["side"], h["txid"], h.get("vout", h.get("vin", 0))))
    evidence = {
        "hit_count": len(hits), "list_version": list_version(sanctions),
        "coverage": {"outputs_total": len(rows), "outputs_with_address": n_addr,
                     "block_tx_count": blk["tx_count"], "input_txs_screened": input_txs_screened},
        "hits": hits[:max_evidence],
        # same shape as other signals so the planner fetches the transactions involved
        "outputs": [{"txid": h["txid"], "vout": h.get("vout"), "value_sats": h.get("value_sats"),
                     "script_type": h.get("script_type")} for h in hits[:max_evidence]],
        "caveat": SCREENING_CAVEAT,
    }
    status = SCREENING_HIT if hits else NORMAL
    sides = sorted({h["side"] for h in hits})
    expl = (f"{len(hits)} screening hit(s) ({', '.join(sides)}) against OFAC SDN list published "
            f"{evidence['list_version']['publish_date']}; {n_addr} output addresses and inputs of "
            f"{input_txs_screened}/{blk['tx_count']} transactions screened. Hit for analyst review only."
            if hits else
            f"No screening hit: {n_addr} output addresses and inputs of {input_txs_screened}/{blk['tx_count']} "
            f"transactions screened against OFAC SDN list published {evidence['list_version']['publish_date']}.")
    return Signal("sanctions_screening", height, blk["hash"], status, float(len(hits)), 1.0, len(rows), [],
                  evidence, expl, method, caveat=SCREENING_CAVEAT)
