"""Offline tests for the bounded, read-only Esplora connector (HTTP is faked)."""

from __future__ import annotations

import hashlib
import json

import pytest
import requests

from src.connectors.bitcoin import (
    EsploraClient,
    EsploraConfig,
    RequestBudgetExceeded,
    ResponseTooLarge,
    UpstreamError,
    validate_height,
    validate_hex64,
)

TXID = "a582ab31372072171fa8440a1011d964855c986b7ab6ec71b3c4625f37d4195f"
BLOCK = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"


class FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict | None = None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.closed = False

    def iter_content(self, chunk_size: int = 65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    """Records every call; serves scripted responses (or exceptions) in order."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[tuple[str, str]] = []
        self.headers: dict[str, str] = {}

    def get(self, url, timeout=None, stream=False):
        self.calls.append(("GET", url))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def __getattr__(self, name):  # any non-GET method use is a test failure
        if name in {"post", "put", "delete", "patch", "request"}:
            raise AssertionError(f"connector attempted forbidden HTTP method: {name}")
        raise AttributeError(name)


def make_client(script, **cfg):
    session = FakeSession(script)
    sleeps: list[float] = []
    client = EsploraClient(
        EsploraConfig(min_interval_s=0, backoff_base_s=0.01, **cfg),
        session=session,
        sleep=sleeps.append,
    )
    return client, session, sleeps


# ------------------------------------------------------------ configuration
@pytest.mark.parametrize(
    "url",
    [
        "http://blockstream.info/api",  # not https
        "https://evil.example.com/api",  # not allow-listed
        "https://blockstream.info.evil.com/api",
        "ftp://blockstream.info/api",
    ],
)
def test_config_rejects_unsafe_base_urls(url):
    with pytest.raises(ValueError):
        EsploraConfig(base_url=url)


def test_config_accepts_allowlisted_hosts():
    EsploraConfig(base_url="https://blockstream.info/api")
    EsploraConfig(base_url="https://mempool.space/api")


def test_config_rejects_bad_bounds():
    with pytest.raises(ValueError):
        EsploraConfig(max_requests=0)
    with pytest.raises(ValueError):
        EsploraConfig(timeout_s=0)


# --------------------------------------------------------- input validation
@pytest.mark.parametrize(
    "bad", ["", "abc", "../../tx", TXID[:-1], TXID + "0", "g" * 64, TXID[:-2] + "/x", None, 123]
)
def test_validate_hex64_rejects_malformed(bad):
    with pytest.raises(ValueError):
        validate_hex64(bad)


def test_validate_hex64_canonicalises():
    assert validate_hex64("  " + TXID.upper() + "\n") == TXID


@pytest.mark.parametrize("bad", [-1, 1.5, "100", True, None])
def test_validate_height_rejects(bad):
    with pytest.raises(ValueError):
        validate_height(bad)


def test_path_injection_never_reaches_network():
    client, session, _ = make_client([])
    with pytest.raises(ValueError):
        client.tx("../../blocks/tip/height" + "0" * 40)
    with pytest.raises(ValueError):
        client._get("/tx/../admin")
    with pytest.raises(ValueError):
        client._get("/tx/abc?x=1")
    assert session.calls == []


# ------------------------------------------------------------ happy paths
def test_tip_height_and_logging():
    client, session, _ = make_client([FakeResponse(200, b"980794")])
    assert client.tip_height() == 980794
    assert session.calls == [("GET", "https://blockstream.info/api/blocks/tip/height")]
    rec = client.request_log[0]
    assert rec.status == 200 and rec.bytes == 6
    assert rec.sha256 == hashlib.sha256(b"980794").hexdigest()
    assert rec.requested_at_utc.endswith("Z")


def test_json_endpoints_and_urls():
    tx = {"txid": TXID, "vout": []}
    client, session, _ = make_client(
        [FakeResponse(200, json.dumps(tx).encode()), FakeResponse(200, json.dumps([TXID]).encode()),
         FakeResponse(200, BLOCK.encode())]
    )
    assert client.tx(TXID.upper())["txid"] == TXID
    assert client.block_txids(BLOCK) == [TXID]
    assert client.block_hash_at(0) == BLOCK
    assert [u for _, u in session.calls] == [
        f"https://blockstream.info/api/tx/{TXID}",
        f"https://blockstream.info/api/block/{BLOCK}/txids",
        "https://blockstream.info/api/block-height/0",
    ]


def test_block_txs_requires_page_aligned_index():
    client, _, _ = make_client([])
    with pytest.raises(ValueError):
        client.block_txs(BLOCK, 10)


def test_unexpected_payloads_rejected():
    client, _, _ = make_client([FakeResponse(200, b"<html>"), FakeResponse(200, b"not-a-hash")])
    with pytest.raises(UpstreamError):
        client.tip_height()
    with pytest.raises(ValueError):
        client.block_hash_at(1)


# ------------------------------------------------------------- bounds
def test_request_budget_is_hard_limit():
    client, session, _ = make_client([FakeResponse(200, b"1")] * 5, max_requests=2)
    client.tip_height()
    client.tip_height()
    with pytest.raises(RequestBudgetExceeded):
        client.tip_height()
    assert len(session.calls) == 2
    assert client.requests_remaining == 0


def test_retries_on_429_then_succeeds_with_backoff():
    client, session, sleeps = make_client(
        [FakeResponse(429, b"slow down"), FakeResponse(503, b""), FakeResponse(200, b"7")]
    )
    assert client.tip_height() == 7
    assert len(session.calls) == 3
    assert sleeps == [0.01, 0.02]  # exponential backoff
    assert [r.attempt for r in client.request_log] == [1, 2, 3]


def test_retries_exhausted_raises():
    client, _, _ = make_client([FakeResponse(500, b"")] * 4, max_retries=3)
    with pytest.raises(UpstreamError):
        client.tip_height()
    assert client.requests_made == 4


def test_retries_count_against_budget():
    client, session, _ = make_client([FakeResponse(429, b"")] * 5, max_requests=2, max_retries=5)
    with pytest.raises(RequestBudgetExceeded):
        client.tip_height()
    assert len(session.calls) == 2


def test_network_exception_retried_then_raised():
    client, _, _ = make_client([requests.ConnectionError("down")] * 2, max_retries=1)
    with pytest.raises(UpstreamError):
        client.tip_height()
    assert client.request_log[0].error == "ConnectionError"


def test_non_retryable_status_fails_fast():
    client, session, _ = make_client([FakeResponse(404, b"Block not found")])
    with pytest.raises(UpstreamError, match="404"):
        client.block(BLOCK)
    assert len(session.calls) == 1


def test_response_size_cap_streamed():
    client, _, _ = make_client([FakeResponse(200, b"x" * 2048)], max_response_bytes=1024)
    with pytest.raises(ResponseTooLarge):
        client.block_raw(BLOCK)


def test_response_size_cap_declared_length():
    resp = FakeResponse(200, b"", headers={"Content-Length": "999999"})
    client, _, _ = make_client([resp], max_response_bytes=1024)
    with pytest.raises(ResponseTooLarge):
        client.block_raw(BLOCK)
    assert resp.closed


def test_throttle_spaces_requests():
    t = [0.0]
    sleeps: list[float] = []
    session = FakeSession([FakeResponse(200, b"1"), FakeResponse(200, b"2")])
    client = EsploraClient(
        EsploraConfig(min_interval_s=0.5), session=session, sleep=sleeps.append, clock=lambda: t[0]
    )
    client.tip_height()
    t[0] = 0.2
    client.tip_height()
    assert sleeps == [pytest.approx(0.3)]


def test_client_exposes_no_write_methods():
    forbidden = {"broadcast", "post_tx", "send", "push_tx"}
    assert not forbidden & set(dir(EsploraClient))
    client, session, _ = make_client([FakeResponse(200, b"1")])
    client.tip_height()
    assert all(method == "GET" for method, _ in session.calls)


# ------------------------------------------------- addresses (Phase 2)
GENESIS_ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
BECH32_ADDR = "bc1qr35hws365juz5rtlsjtvmulu97957kqvr3zpw3"


@pytest.mark.parametrize("good", [GENESIS_ADDR, BECH32_ADDR, "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"])
def test_validate_address_accepts_canonical_and_never_changes_case(good):
    from src.connectors.bitcoin import validate_address
    assert validate_address(good) == good


@pytest.mark.parametrize("bad", [
    GENESIS_ADDR.lower(),            # Base58 is case-sensitive: lower-casing makes a different (invalid) string
    BECH32_ADDR.upper(),             # bech32 must be canonical lower case; never silently normalised
    "bc1Qr35hws365juz5rtlsjtvmulu97957kqvr3zpw3",
    f" {GENESIS_ADDR}", f"{GENESIS_ADDR}\n",
    "0A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",   # bad prefix
    "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfN0",   # '0' is not Base58
    "tb1qr35hws365juz5rtlsjtvmulu97957kqvr3zpw3",  # testnet
    "../../tx", "", None, 123,
])
def test_validate_address_rejects(bad):
    from src.connectors.bitcoin import validate_address
    with pytest.raises(ValueError):
        validate_address(bad)


def test_address_endpoints_urls_and_no_network_on_invalid():
    stats = {"address": GENESIS_ADDR, "chain_stats": {"tx_count": 1}, "mempool_stats": {}}
    client, session, _ = make_client([FakeResponse(200, json.dumps(stats).encode()),
                                      FakeResponse(200, json.dumps([]).encode())])
    assert client.address(GENESIS_ADDR)["chain_stats"]["tx_count"] == 1
    assert client.address_txs(BECH32_ADDR) == []
    with pytest.raises(ValueError):
        client.address(GENESIS_ADDR.lower())
    assert [u for _, u in session.calls] == [
        f"https://blockstream.info/api/address/{GENESIS_ADDR}",
        f"https://blockstream.info/api/address/{BECH32_ADDR}/txs",
    ]


def test_upstream_error_carries_status():
    client, _, _ = make_client([FakeResponse(404, b"Transaction not found")])
    with pytest.raises(UpstreamError) as exc:
        client.tx(TXID)
    assert exc.value.status == 404
