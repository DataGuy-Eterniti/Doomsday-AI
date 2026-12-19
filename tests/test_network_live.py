"""Live connectivity tests against the public Esplora API (opt-in: pytest -m network).

These are excluded from the default run so the suite is deterministic offline.
Each test uses a tiny request budget.
"""

from __future__ import annotations

import pytest

from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.connectors.bitcoin_raw import parse_and_verify_block

pytestmark = pytest.mark.network


def test_live_tip_height_is_plausible():
    client = EsploraClient(EsploraConfig(max_requests=2))
    assert client.tip_height() > 900_000


def test_live_genesis_block_verifies():
    client = EsploraClient(EsploraConfig(max_requests=3))
    bh = client.block_hash_at(0)
    assert bh == "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
    _, v = parse_and_verify_block(client.block_raw(bh), bh)
    assert v.ok
