"""Where the chain data comes from: the live Esplora API, or a small synthetic ledger labelled as sample data."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from src.connectors.addresses import base58check
from src.connectors.bitcoin import EsploraClient, EsploraConfig, UpstreamError
from src.connectors.ofac import SanctionsList, load_sanctions_list
from src.provenance import REPO_ROOT

OFAC_EXTRACT = REPO_ROOT / "results/processed/e007_ofac_sanctions/E007-20261219T143145Z/xbt_addresses.json"


class SourceError(RuntimeError):
    """The source did not answer. This is missing evidence, never evidence of absence."""


@dataclass
class LiveSource:
    """Public Bitcoin data over HTTPS GET, with a request budget for one check."""

    max_requests: int = 40
    client: EsploraClient | None = None
    label: str = "live"

    def __post_init__(self) -> None:
        self.client = self.client or EsploraClient(EsploraConfig(
            max_requests=self.max_requests, min_interval_s=0.2, max_retries=1, timeout_s=15))

    def _call(self, fn, arg):
        try:
            return fn(arg)
        except UpstreamError as exc:
            raise SourceError(f"blockstream.info did not return the data (HTTP {exc.status or 'no answer'})") from exc
        except Exception as exc:  # budget, size cap, malformed body
            raise SourceError(f"{type(exc).__name__}: {exc}"[:200]) from exc

    def address(self, address: str) -> dict:
        return self._call(self.client.address, address)

    def address_txs(self, address: str) -> list[dict]:
        return self._call(self.client.address_txs, address)

    def tx(self, txid: str) -> dict:
        return self._call(self.client.tx, txid)

    @property
    def requests(self) -> int:
        return self.client.requests_made


def live_sanctions() -> SanctionsList:
    return load_sanctions_list(OFAC_EXTRACT)


# ------------------------------------------------------------------ sample ledger (synthetic)
def _addr(name: str) -> str:
    """A checksum-valid address derived from a label. Nobody holds its key; it is not a real party."""
    return base58check(0x00, hashlib.sha256(f"doomsday-sample:{name}".encode()).digest()[:20])


def _txid(name: str) -> str:
    return hashlib.sha256(f"doomsday-sample-tx:{name}".encode()).hexdigest()


# (label, inputs, outputs, block height); amounts in satoshis
_LEDGER = [
    ("payroll-1", [("shop", 9_000_000)], [("clean", 4_000_000), ("shop-change", 4_990_000)], 900_100),
    ("payroll-2", [("shop", 7_000_000)], [("clean", 3_000_000), ("supplier", 3_990_000)], 900_410),
    ("spend-1", [("clean", 4_000_000)], [("grocer", 1_200_000), ("clean-change", 2_795_000)], 900_800),
    ("hop-in", [("relay", 62_000_000)], [("indirect", 60_000_000), ("relay-change", 1_990_000)], 901_050),
    ("noise-1", [("exchange", 90_000_000)], [("indirect", 1_500_000), ("customer-a", 88_490_000)], 901_120),
    ("noise-2", [("indirect", 1_500_000)], [("cafe", 200_000), ("indirect-change", 1_295_000)], 901_300),
    ("hop-source", [("listed", 70_000_000)], [("relay", 62_000_000), ("listed-change", 7_990_000)], 900_990),
    ("listed-in", [("payer", 12_000_000)], [("listed", 11_990_000)], 900_700),
]
SAMPLE_ADDRESSES = frozenset(_addr(a) for _, ins, outs, _h in _LEDGER for a, _v in ins + outs)
SAMPLES = [
    {"key": "clean", "title": "Everyday address", "address": _addr("clean")},
    {"key": "indirect", "title": "Two steps from a listed address", "address": _addr("indirect")},
    {"key": "listed", "title": "Listed address", "address": _addr("listed")},
]


@dataclass
class SampleSource:
    label: str = "sample"
    requests: int = 0
    fail_on: set[str] = field(default_factory=set)  # tests: addresses whose lookups fail
    ledger: list = field(default_factory=lambda: _LEDGER)

    def __post_init__(self) -> None:
        self._txs = {}
        for name, ins, outs, height in self.ledger:
            self._txs[_txid(name)] = {
                "txid": _txid(name), "status": {"confirmed": True, "block_height": height,
                                                "block_time": 1_790_000_000 + (height - 900_000) * 600},
                "vin": [{"prevout": {"scriptpubkey_address": _addr(a), "value": v}} for a, v in ins],
                "vout": [{"scriptpubkey_address": _addr(a), "value": v} for a, v in outs]}

    def _touching(self, address: str) -> list[dict]:
        def has(t):
            return any(o["scriptpubkey_address"] == address for o in t["vout"]) or \
                any(i["prevout"]["scriptpubkey_address"] == address for i in t["vin"])
        return sorted((t for t in self._txs.values() if has(t)), key=lambda t: -t["status"]["block_height"])

    def _count(self, key: str) -> None:
        self.requests += 1
        if key in self.fail_on:
            raise SourceError("sample source: simulated outage")

    def address(self, address: str) -> dict:
        self._count(address)
        txs = self._touching(address)
        got = sum(o["value"] for t in txs for o in t["vout"] if o["scriptpubkey_address"] == address)
        spent = sum(i["prevout"]["value"] for t in txs for i in t["vin"]
                    if i["prevout"]["scriptpubkey_address"] == address)
        return {"chain_stats": {"tx_count": len(txs), "funded_txo_sum": got, "spent_txo_sum": min(spent, got)}}

    def address_txs(self, address: str) -> list[dict]:
        self._count(address)
        return self._touching(address)

    def tx(self, txid: str) -> dict:
        self._count(txid)
        if txid not in self._txs:
            raise SourceError("transaction not found")
        return self._txs[txid]


def sample_sanctions(label: str = "listed") -> SanctionsList:
    return SanctionsList.from_records(
        [{"address": _addr(label), "sdn_uid": "SAMPLE-1", "sdn_name": "SAMPLE LISTED ENTITY", "sdn_type": "Entity",
          "programs": ["SAMPLE"], "id_uid": "SAMPLE-1"}],
        {"publish_info": {"Publish_Date": "sample list"}})
