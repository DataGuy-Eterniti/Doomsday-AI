"""Evidence access for the agent: bounded, cached, re-fetchable, and summarised deterministically.

The *same* summary functions are used to show observations to the agent and to verify
its claims. So a claim field such as ``outputs[1].value_sats`` means exactly one thing.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from src.connectors.bitcoin import (
    EsploraClient,
    EsploraConfig,
    UpstreamError,
    validate_address,
    validate_hex64,
    validate_height,
)
from src.provenance import sha256_bytes, utc_now_iso
from src.state import StateDB

ESPLORA_TYPE_MAP = {"v0_p2wpkh": "p2wpkh", "v0_p2wsh": "p2wsh", "v1_p2tr": "p2tr",
                    "p2pkh": "p2pkh", "p2sh": "p2sh", "op_return": "op_return", "p2pk": "p2pk",
                    "multisig": "multisig_or_bare", "anchor": "p2a"}
ADDRESS_TTL_S = 600  # address activity changes; transactions/blocks are immutable once confirmed


class EvidenceNotFound(LookupError):
    """The cited item does not exist at the source (HTTP 404 / unknown id)."""


class EvidenceUnavailable(RuntimeError):
    """The source could not be reached or refused (not evidence of absence)."""


def _script_type(vout: dict) -> str:
    t = vout.get("scriptpubkey_type", "")
    if t == "unknown" and vout.get("scriptpubkey") == "51024e73":
        return "p2a"
    return ESPLORA_TYPE_MAP.get(t, t or "unknown")


def summarize_tx(tx: dict, *, max_outputs: int | None = 25, max_inputs: int | None = 10) -> dict:
    vin, vout = tx.get("vin", []), tx.get("vout", [])
    is_cb = bool(vin and vin[0].get("is_coinbase"))
    status = tx.get("status", {})
    outs = [{"n": i, "value_sats": o.get("value"), "address": o.get("scriptpubkey_address"),
             "script_type": _script_type(o)} for i, o in enumerate(vout)]
    ins = [{"prev_txid": v.get("txid"), "prev_vout": v.get("vout"),
            "value_sats": (v.get("prevout") or {}).get("value"),
            "address": (v.get("prevout") or {}).get("scriptpubkey_address")} for v in vin]
    return {
        "txid": tx.get("txid"),
        "confirmed": bool(status.get("confirmed")),
        "block_height": status.get("block_height"),
        "block_hash": status.get("block_hash"),
        "block_time": status.get("block_time"),
        "fee": tx.get("fee"),
        "size": tx.get("size"),
        "weight": tx.get("weight"),
        "is_coinbase": is_cb,
        "n_inputs": len(vin),
        "n_outputs": len(vout),
        "total_input_sats": None if is_cb else sum(i["value_sats"] or 0 for i in ins),
        "total_output_sats": sum(o["value_sats"] or 0 for o in outs),
        "inputs": ins if max_inputs is None else ins[:max_inputs],
        "outputs": outs if max_outputs is None else outs[:max_outputs],
        "inputs_truncated": max_inputs is not None and len(ins) > max_inputs,
        "outputs_truncated": max_outputs is not None and len(outs) > max_outputs,
    }


def summarize_block(b: dict) -> dict:
    return {"block_hash": b.get("id"), "height": b.get("height"), "timestamp": b.get("timestamp"),
            "tx_count": b.get("tx_count"), "size": b.get("size"), "weight": b.get("weight"),
            "previous_block_hash": b.get("previousblockhash"), "merkle_root": b.get("merkle_root")}


def summarize_address(addr: str, stats: dict, txs: list[dict] | None, max_txs: int = 10) -> dict:
    cs = stats.get("chain_stats", {})
    out = {"address": addr, "tx_count": cs.get("tx_count"), "funded_txo_count": cs.get("funded_txo_count"),
           "funded_txo_sum": cs.get("funded_txo_sum"), "spent_txo_count": cs.get("spent_txo_count"),
           "spent_txo_sum": cs.get("spent_txo_sum"),
           "balance_sats": (cs.get("funded_txo_sum") or 0) - (cs.get("spent_txo_sum") or 0)}
    if txs is not None:
        recent = []
        for t in [t for t in txs if t.get("status", {}).get("confirmed")][:max_txs]:
            received = sum(o.get("value", 0) for o in t.get("vout", []) if o.get("scriptpubkey_address") == addr)
            sent = sum((v.get("prevout") or {}).get("value", 0) for v in t.get("vin", [])
                       if (v.get("prevout") or {}).get("scriptpubkey_address") == addr)
            recent.append({"txid": t["txid"], "block_height": t["status"].get("block_height"),
                           "received_sats": received, "sent_sats": sent})
        out["recent_confirmed_txs"] = recent
        out["note"] = ("recent_confirmed_txs covers at most the newest 25 confirmed transactions "
                       "returned by the API, so it is not complete history")
    return out


@dataclass
class FetchRecord:
    kind: str
    key: str
    fetched_at: str
    sha256: str
    from_cache: bool
    source: str


@dataclass
class EvidenceStore:
    """Bounded, cached access to chain evidence. ``fresh=True`` bypasses the cache (verification)."""

    db: StateDB
    client_factory: Callable[[], EsploraClient] = lambda: EsploraClient(
        EsploraConfig(max_requests=40, min_interval_s=0.5))
    clock: Callable[[], float] = time.time
    _client: EsploraClient | None = None
    fetch_log: list[FetchRecord] = field(default_factory=list)

    @property
    def client(self) -> EsploraClient:
        if self._client is None:
            self._client = self.client_factory()
        return self._client

    @property
    def source_name(self) -> str:
        return f"esplora:{self.client.config.base_url}"

    def _cached(self, kind: str, key: str, ttl: float | None) -> Any | None:
        r = self.db.one("SELECT body, fetched_epoch FROM cache WHERE kind=? AND key=?", (kind, key))
        if r and (ttl is None or self.clock() - r["fetched_epoch"] <= ttl):
            return json.loads(r["body"])
        return None

    def _put(self, kind: str, key: str, body: Any) -> str:
        text = json.dumps(body, sort_keys=True)
        sha = sha256_bytes(text.encode())
        self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?,?)",
                        (kind, key, utc_now_iso(), self.clock(), sha, text))
        self.db.commit()
        return sha

    def _fetch(self, kind: str, key: str, fn: Callable[[], Any], ttl: float | None, fresh: bool) -> Any:
        if not fresh:
            hit = self._cached(kind, key, ttl)
            if hit is not None:
                self.fetch_log.append(FetchRecord(kind, key, utc_now_iso(),
                                                  sha256_bytes(json.dumps(hit, sort_keys=True).encode()),
                                                  True, self.source_name))
                return hit
        try:
            body = fn()
        except UpstreamError as exc:
            if exc.status in (400, 404):
                raise EvidenceNotFound(f"{kind} {key} not found at source (HTTP {exc.status})") from exc
            raise EvidenceUnavailable(str(exc)) from exc
        except Exception as exc:  # budget exhausted, network errors
            raise EvidenceUnavailable(f"{type(exc).__name__}: {exc}") from exc
        sha = self._put(kind, key, body)
        self.fetch_log.append(FetchRecord(kind, key, utc_now_iso(), sha, False, self.source_name))
        return body

    # ------------------------------------------------------------- items
    def tx(self, txid: str, *, fresh: bool = False) -> dict:
        txid = validate_hex64(txid, "txid") if txid == txid.lower() else _reject_noncanonical(txid)
        raw = self._fetch("tx", txid, lambda: self.client.tx(txid), None, fresh)
        # Unconfirmed transactions are mutable: never serve them from cache.
        if not raw.get("status", {}).get("confirmed") and not fresh:
            raw = self._fetch("tx", txid, lambda: self.client.tx(txid), 0, True)
        return raw

    def block(self, ref: str | int, *, fresh: bool = False) -> dict:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            height = validate_height(int(ref))
            bh = self._fetch("block_hash", str(height), lambda: self.client.block_hash_at(height),
                             None, fresh)
        else:
            bh = validate_hex64(ref, "block hash") if ref == ref.lower() else _reject_noncanonical(ref)
        return self._fetch("block", bh, lambda: self.client.block(bh), None, fresh)

    def address(self, address: str, *, fresh: bool = False, with_txs: bool = True) -> dict:
        a = validate_address(address)
        stats = self._fetch("address", a, lambda: self.client.address(a), ADDRESS_TTL_S, fresh)
        txs = (self._fetch("address_txs", a, lambda: self.client.address_txs(a), ADDRESS_TTL_S, fresh)
               if with_txs else None)
        return {"stats": stats, "txs": txs}


def _reject_noncanonical(value: str) -> str:
    raise ValueError("identifier is not in canonical lower-case hex form")
