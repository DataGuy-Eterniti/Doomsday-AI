"""Checksum-checked historical evidence access; never opens a socket."""
from __future__ import annotations

import json

from src.agents.evidence import EvidenceStore, FetchRecord
from src.connectors.bitcoin import EsploraConfig, UpstreamError
from src.provenance import sha256_bytes


class RecordedClient:
    """Immutable snapshot of the local evidence cache, checksum checked before use. Never opens a socket."""
    config = EsploraConfig()

    def __init__(self, db):
        self.records = {(r["kind"], r["key"]): r for r in db.query("SELECT * FROM cache")}

    def get(self, kind, key):
        r = self.records.get((kind, str(key)))
        if not r:
            raise UpstreamError("Evidence not present in historical cache", status=503)
        if sha256_bytes(r["body"].encode()) != r["sha256"]:
            raise UpstreamError("Recorded evidence checksum mismatch", status=503)
        return json.loads(r["body"])

    def tx(self, key): return self.get("tx", key)
    def block(self, key): return self.get("block", key)
    def block_hash_at(self, key): return self.get("block_hash", key)
    def address(self, key): return self.get("address", key)
    def address_txs(self, key): return self.get("address_txs", key)


class RecordedEvidenceStore(EvidenceStore):
    @property
    def source_name(self):
        return "historical_cache:no_live_refresh"

    def _fetch(self, kind, key, fn, ttl, fresh):
        # Re-check original bytes, but preserve their retrieval timestamp. Never make a stale
        # address snapshot appear newly fetched or change the source evidence cache.
        body = self.client.get(kind, key)
        record = self.client.records[(kind, str(key))]
        self.fetch_log.append(FetchRecord(kind, key, record["fetched_at"], record["sha256"], True, self.source_name))
        return body
