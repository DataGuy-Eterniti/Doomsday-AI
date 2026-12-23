"""Regenerate the offline Bitcoin test fixtures from the public Esplora API.

Usage (from repo root):  .venv\\Scripts\\python.exe -m tests.fixtures.fetch_fixtures

Fixtures are small (< 10 KB total) and checked into git so the unit tests run
offline. Each fixture's SHA-256 and retrieval time are written to
``tests/fixtures/PROVENANCE.json``. Because blocks are content-addressed and
the parser verifies hashes, a corrupted fixture fails its own test.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.connectors.bitcoin import ESPLORA_API_DOCS, EsploraClient, EsploraConfig
from src.connectors.bitcoin_raw import parse_tx
from src.provenance import sha256_bytes, utc_now_iso, write_json

HERE = Path(__file__).parent

# Well-known historical blocks (immutable, deeply confirmed).
BLOCKS = {
    "block_000000_genesis": 0,
    "block_000170_first_p2p_tx": 170,
}
# A real SegWit transaction chosen from the snapshot block used in E002; the txid
# is fixed so the fixture is reproducible.
SEGWIT_TXID_FILE = HERE / "segwit_tx.txid"


def main() -> None:
    client = EsploraClient(EsploraConfig(max_requests=12))
    records = []
    for name, height in BLOCKS.items():
        bh = client.block_hash_at(height)
        raw = client.block_raw(bh)
        (HERE / f"{name}.hex").write_text(raw.hex() + "\n", encoding="ascii", newline="\n")
        records.append({"file": f"{name}.hex", "height": height, "block_hash": bh,
                        "sha256_raw_bytes": sha256_bytes(raw)})

    txid = SEGWIT_TXID_FILE.read_text(encoding="ascii").strip()
    tx_hex = client.tx_hex(txid)
    tx_json = client.tx(txid)
    parsed = parse_tx(bytes.fromhex(tx_hex))
    assert parsed.is_segwit and parsed.txid == txid, "fixture tx must be SegWit with matching txid"
    (HERE / "segwit_tx.hex").write_text(tx_hex + "\n", encoding="ascii", newline="\n")
    (HERE / "segwit_tx.json").write_text(json.dumps(tx_json, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8", newline="\n")
    records.append({"file": "segwit_tx.hex", "txid": txid,
                    "sha256_raw_bytes": sha256_bytes(bytes.fromhex(tx_hex))})

    write_json(HERE / "PROVENANCE.json", {
        "source": client.config.base_url,
        "api_docs": ESPLORA_API_DOCS,
        "retrieved_at_utc": utc_now_iso(),
        "fixtures": records,
        "request_log": [r.to_dict() for r in client.request_log],
    })
    print(f"wrote {len(records)} fixtures using {client.requests_made} requests")


CHAIN_DIR = HERE / "chain"
CHAIN_HEIGHTS = range(0, 12)


def fetch_chain() -> None:
    """Consecutive early blocks 0-11 (~215 bytes each) for offline monitor replay tests."""
    client = EsploraClient(EsploraConfig(max_requests=2 * len(CHAIN_HEIGHTS) + 2))
    CHAIN_DIR.mkdir(exist_ok=True)
    records = []
    for h in CHAIN_HEIGHTS:
        bh = client.block_hash_at(h)
        raw = client.block_raw(bh)
        name = f"{h:06d}_{bh}.hex"
        (CHAIN_DIR / name).write_text(raw.hex() + "\n", encoding="ascii", newline="\n")
        records.append({"file": name, "height": h, "block_hash": bh,
                        "sha256_raw_bytes": sha256_bytes(raw)})
    write_json(CHAIN_DIR / "PROVENANCE.json", {
        "source": client.config.base_url, "api_docs": ESPLORA_API_DOCS,
        "retrieved_at_utc": utc_now_iso(), "fixtures": records,
        "request_log": [r.to_dict() for r in client.request_log],
    })
    print(f"wrote {len(records)} chain blocks using {client.requests_made} requests")


if __name__ == "__main__":
    import sys

    fetch_chain() if "--chain" in sys.argv else main()
