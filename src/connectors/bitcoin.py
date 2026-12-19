"""Bounded, read-only Bitcoin blockchain connector for the Esplora REST API.

API reference (documented, public, no authentication):
    https://github.com/Blockstream/esplora/blob/master/API.md

Safety properties enforced here (and covered by tests):

* **Read-only**: only HTTP ``GET`` is ever issued; there is no method that can
  broadcast a transaction (``POST /tx`` is deliberately not implemented).
* **Allow-listed hosts over HTTPS only**: ``blockstream.info`` and
  ``mempool.space`` (both serve the same documented Esplora API).
* **Bounded**: a hard per-client request budget, per-request timeout,
  minimum spacing between requests (politeness rate limit), capped retries with
  exponential backoff on 429/5xx, and a maximum response size.
* **Input validation**: txids / block hashes must be 64 hex characters and
  heights non-negative integers, so caller input can never alter the URL path.
* **Auditable**: every request is appended to ``request_log`` with timestamp,
  URL, HTTP status, byte count, latency and the SHA-256 of the response body.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from src.provenance import sha256_bytes, utc_now_iso

ESPLORA_API_DOCS = "https://github.com/Blockstream/esplora/blob/master/API.md"
ALLOWED_HOSTS = frozenset({"blockstream.info", "mempool.space"})
TXS_PAGE_SIZE = 25  # Esplora /block/:hash/txs/:start_index page size (documented)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class BitcoinConnectorError(RuntimeError):
    """Base class for connector errors."""


class RequestBudgetExceeded(BitcoinConnectorError):
    """Raised when a client would exceed its configured request budget."""


class ResponseTooLarge(BitcoinConnectorError):
    """Raised when a response body exceeds ``max_response_bytes``."""


class UpstreamError(BitcoinConnectorError):
    """Raised for non-success HTTP responses after retries are exhausted."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def validate_hex64(value: str, kind: str = "hash") -> str:
    """Return the canonical (lower-case) form of a 64-hex-char txid/block hash or raise."""
    if not isinstance(value, str):
        raise ValueError(f"{kind} must be a string, got {type(value).__name__}")
    v = value.strip().lower()
    if not _HEX64.match(v):
        raise ValueError(f"invalid {kind}: expected 64 hexadecimal characters")
    return v


_BASE58_ADDR = re.compile(r"^[13][1-9A-HJ-NP-Za-km-z]{25,34}$")
_BECH32_ADDR = re.compile(r"^bc1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{8,87}$")


def validate_address(value: str) -> str:
    """Validate a mainnet address *without* changing its case.

    Base58 addresses are case-sensitive, so they are never normalised. Bech32/bech32m
    addresses must be in canonical lower case. Mixed or upper case is rejected rather than
    silently lower-cased, so that a mis-cased citation can never match by accident.
    """
    if not isinstance(value, str):
        raise ValueError("address must be a string")
    if value != value.strip():
        raise ValueError("address must not contain surrounding whitespace")
    if _BASE58_ADDR.match(value) or _BECH32_ADDR.match(value):
        return value
    raise ValueError("invalid or non-canonical Bitcoin mainnet address")


def validate_height(height: int) -> int:
    if isinstance(height, bool) or not isinstance(height, int) or height < 0:
        raise ValueError("block height must be a non-negative integer")
    return height


@dataclass(frozen=True)
class EsploraConfig:
    base_url: str = "https://blockstream.info/api"
    timeout_s: float = 30.0
    max_requests: int = 100
    min_interval_s: float = 0.5
    max_retries: int = 3
    backoff_base_s: float = 2.0
    max_response_bytes: int = 8 * 1024 * 1024
    user_agent: str = "doomsdayai-research/0.1 (read-only; bounded)"

    def __post_init__(self) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme != "https":
            raise ValueError("base_url must use https")
        if parsed.hostname not in ALLOWED_HOSTS:
            raise ValueError(
                f"host {parsed.hostname!r} is not allow-listed; allowed: {sorted(ALLOWED_HOSTS)}"
            )
        if self.max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if self.timeout_s <= 0 or self.min_interval_s < 0 or self.max_retries < 0:
            raise ValueError("timeout must be > 0; min_interval and max_retries must be >= 0")


@dataclass
class RequestRecord:
    requested_at_utc: str
    url: str
    status: int | None
    bytes: int
    sha256: str | None
    elapsed_ms: float
    attempt: int
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class EsploraClient:
    """Read-only Esplora client with a hard request budget and full request audit log."""

    config: EsploraConfig = field(default_factory=EsploraConfig)
    session: requests.Session | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    request_log: list[RequestRecord] = field(default_factory=list)
    _requests_made: int = 0
    _last_request_at: float | None = None

    def __post_init__(self) -> None:
        if self.session is None:
            self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": self.config.user_agent, "Accept-Encoding": "gzip, deflate"}
        )

    # ------------------------------------------------------------------ core
    @property
    def requests_made(self) -> int:
        return self._requests_made

    @property
    def requests_remaining(self) -> int:
        return self.config.max_requests - self._requests_made

    def _throttle(self) -> None:
        if self._last_request_at is not None and self.config.min_interval_s > 0:
            wait = self.config.min_interval_s - (self.clock() - self._last_request_at)
            if wait > 0:
                self.sleep(wait)

    def _get(self, path: str) -> bytes:
        """GET ``base_url + path`` with budget, throttle, retry, size cap and logging."""
        if not path.startswith("/") or ".." in path or "?" in path or "#" in path:
            raise ValueError(f"illegal API path: {path!r}")
        url = self.config.base_url.rstrip("/") + path
        attempt = 0
        while True:
            attempt += 1
            if self._requests_made >= self.config.max_requests:
                raise RequestBudgetExceeded(
                    f"request budget of {self.config.max_requests} exhausted"
                )
            self._throttle()
            self._requests_made += 1
            started_wall = utc_now_iso()
            t0 = self.clock()
            self._last_request_at = t0
            status: int | None = None
            try:
                resp = self.session.get(url, timeout=self.config.timeout_s, stream=True)
                status = resp.status_code
                body = self._read_capped(resp)
            except ResponseTooLarge as exc:
                self._log(started_wall, url, status, b"", t0, attempt, str(exc))
                raise
            except requests.RequestException as exc:
                self._log(started_wall, url, status, b"", t0, attempt, type(exc).__name__)
                if attempt <= self.config.max_retries:
                    self.sleep(self.config.backoff_base_s * 2 ** (attempt - 1))
                    continue
                raise UpstreamError(f"GET {url} failed: {exc}") from exc

            self._log(started_wall, url, status, body, t0, attempt, None)
            if status == 200:
                return body
            if status in _RETRY_STATUSES and attempt <= self.config.max_retries:
                self.sleep(self.config.backoff_base_s * 2 ** (attempt - 1))
                continue
            raise UpstreamError(f"GET {url} returned HTTP {status}: {body[:200]!r}", status=status)

    def _read_capped(self, resp: requests.Response) -> bytes:
        cap = self.config.max_response_bytes
        declared = resp.headers.get("Content-Length")
        if declared is not None and declared.isdigit() and int(declared) > cap:
            resp.close()
            raise ResponseTooLarge(f"declared Content-Length {declared} exceeds cap {cap}")
        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_content(chunk_size=65536):
            total += len(chunk)
            if total > cap:
                resp.close()
                raise ResponseTooLarge(f"response exceeded cap of {cap} bytes")
            chunks.append(chunk)
        return b"".join(chunks)

    def _log(self, started: str, url: str, status: int | None, body: bytes, t0: float,
             attempt: int, error: str | None) -> None:
        self.request_log.append(
            RequestRecord(
                requested_at_utc=started,
                url=url,
                status=status,
                bytes=len(body),
                sha256=sha256_bytes(body) if body else None,
                elapsed_ms=round((self.clock() - t0) * 1000, 1),
                attempt=attempt,
                error=error,
            )
        )

    def _get_text(self, path: str) -> str:
        return self._get(path).decode("utf-8").strip()

    def _get_json(self, path: str) -> Any:
        import json

        return json.loads(self._get(path))

    # ------------------------------------------------------------ endpoints
    def tip_height(self) -> int:
        text = self._get_text("/blocks/tip/height")
        if not text.isdigit():
            raise UpstreamError(f"unexpected tip height payload: {text[:50]!r}")
        return int(text)

    def tip_hash(self) -> str:
        return validate_hex64(self._get_text("/blocks/tip/hash"), "block hash")

    def block_hash_at(self, height: int) -> str:
        return validate_hex64(
            self._get_text(f"/block-height/{validate_height(height)}"), "block hash"
        )

    def block(self, block_hash: str) -> dict[str, Any]:
        return self._get_json(f"/block/{validate_hex64(block_hash, 'block hash')}")

    def block_status(self, block_hash: str) -> dict[str, Any]:
        return self._get_json(f"/block/{validate_hex64(block_hash, 'block hash')}/status")

    def block_txids(self, block_hash: str) -> list[str]:
        txids = self._get_json(f"/block/{validate_hex64(block_hash, 'block hash')}/txids")
        return [validate_hex64(t, "txid") for t in txids]

    def block_txs(self, block_hash: str, start_index: int = 0) -> list[dict[str, Any]]:
        """One page (25) of fully-expanded transactions, including fees and prevouts."""
        validate_height(start_index)
        if start_index % TXS_PAGE_SIZE:
            raise ValueError(f"start_index must be a multiple of {TXS_PAGE_SIZE}")
        return self._get_json(
            f"/block/{validate_hex64(block_hash, 'block hash')}/txs/{start_index}"
        )

    def block_raw(self, block_hash: str) -> bytes:
        """Serialized block bytes (consensus encoding). Verify with ``bitcoin_raw.parse_block``."""
        return self._get(f"/block/{validate_hex64(block_hash, 'block hash')}/raw")

    def tx(self, txid: str) -> dict[str, Any]:
        return self._get_json(f"/tx/{validate_hex64(txid, 'txid')}")

    def tx_hex(self, txid: str) -> str:
        return self._get_text(f"/tx/{validate_hex64(txid, 'txid')}/hex")

    def tx_status(self, txid: str) -> dict[str, Any]:
        return self._get_json(f"/tx/{validate_hex64(txid, 'txid')}/status")

    def address(self, address: str) -> dict[str, Any]:
        """Address stats (chain_stats / mempool_stats)."""
        return self._get_json(f"/address/{validate_address(address)}")

    def address_txs(self, address: str) -> list[dict[str, Any]]:
        """Most recent transactions for an address (Esplora: up to 50 mempool + 25 confirmed)."""
        return self._get_json(f"/address/{validate_address(address)}/txs")
