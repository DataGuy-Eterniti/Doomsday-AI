"""Block sources for the monitor: live Esplora, or offline replay from recorded blocks.

Both expose the same minimal interface used by :class:`~src.monitoring.monitor.BlockMonitor`:
``tip_height()``, ``block_hash_at(height)``, ``block_raw(hash)``, ``requests_made`` and ``name``.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from src.connectors.bitcoin import EsploraClient, EsploraConfig, validate_hex64

_NAME = re.compile(r"^(?:block_)?(\d+)_([0-9a-f]{64})\.(hex|raw\.gz)$")


class BlockSource(Protocol):
    name: str

    @property
    def requests_made(self) -> int: ...

    def tip_height(self) -> int: ...

    def block_hash_at(self, height: int) -> str: ...

    def block_raw(self, block_hash: str) -> bytes: ...


class LiveEsploraSource:
    """Live source; a fresh bounded client per poll gives each poll its own request budget."""

    def __init__(self, config: EsploraConfig | None = None, client: EsploraClient | None = None):
        self.client = client or EsploraClient(config or EsploraConfig())
        self.name = f"esplora:{self.client.config.base_url}"

    @property
    def requests_made(self) -> int:
        return self.client.requests_made

    def tip_height(self) -> int:
        return self.client.tip_height()

    def block_hash_at(self, height: int) -> str:
        return self.client.block_hash_at(height)

    def block_raw(self, block_hash: str) -> bytes:
        return self.client.block_raw(block_hash)


@dataclass
class ReplaySource:
    """Deterministic offline source built from recorded raw blocks.

    Accepts files named ``<height>_<hash>.hex`` (test fixtures) or
    ``block_<height>_<hash>.raw.gz`` (E002 evidence). ``tip`` defaults to the highest
    recorded height plus ``extra_confirmations`` so that every recorded block is final.
    """

    blocks: dict[int, tuple[str, bytes]]
    tip: int | None = None
    name: str = "replay"
    _requests: int = 0
    fail_next: int = 0  # inject transient failures (tests of health tracking)
    calls: list[str] = field(default_factory=list)

    @classmethod
    def from_dir(cls, directory: Path | str, extra_confirmations: int = 5,
                 tip: int | None = None) -> "ReplaySource":
        blocks: dict[int, tuple[str, bytes]] = {}
        for p in sorted(Path(directory).iterdir()):
            m = _NAME.match(p.name)
            if not m:
                continue
            height, bh, kind = int(m.group(1)), m.group(2), m.group(3)
            raw = (bytes.fromhex(p.read_text(encoding="ascii").strip()) if kind == "hex"
                   else gzip.decompress(p.read_bytes()))
            blocks[height] = (bh, raw)
        if not blocks:
            raise ValueError(f"no recorded blocks found in {directory}")
        top = max(blocks)
        return cls(blocks=blocks, tip=tip if tip is not None else top + extra_confirmations,
                   name=f"replay:{Path(directory).name}")

    @property
    def requests_made(self) -> int:
        return self._requests

    def _tick(self, what: str) -> None:
        self._requests += 1
        self.calls.append(what)
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ConnectionError(f"injected replay failure on {what}")

    def tip_height(self) -> int:
        self._tick("tip")
        return int(self.tip if self.tip is not None else max(self.blocks))

    def block_hash_at(self, height: int) -> str:
        self._tick(f"hash:{height}")
        if height not in self.blocks:
            raise KeyError(f"height {height} not in replay set")
        return self.blocks[height][0]

    def block_raw(self, block_hash: str) -> bytes:
        bh = validate_hex64(block_hash, "block hash")
        self._tick(f"raw:{bh[:12]}")
        for h, (hh, raw) in self.blocks.items():
            if hh == bh:
                return raw
        raise KeyError(f"block {bh} not in replay set")
