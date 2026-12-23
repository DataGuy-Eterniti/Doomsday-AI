"""Confirmed-block monitor: bounded polling, SQLite checkpoint, duplicate skip, health.

Finality policy (agreed scope): a block with >= ``confirmations`` (default 6) is treated
as final. There is no full reorg handling. As a cheap safety net, each new block's
``prev_hash`` must equal the stored hash at ``height - 1``. If it does not, the poll stops
and records a ``continuity_error`` for a human to look at. It never rewrites stored history.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.connectors.bitcoin_raw import parse_and_verify_block
from src.monitoring.sources import BlockSource
from src.provenance import REPO_ROOT, gzip_deterministic, sha256_bytes, utc_now_iso, write_bytes
from src.state import StateDB


class ContinuityError(RuntimeError):
    pass


@dataclass(frozen=True)
class MonitorConfig:
    confirmations: int = 6
    backfill_blocks: int = 8          # on first run, ingest this many final blocks (signal reference window)
    max_blocks_per_poll: int = 12
    save_raw_dir: Path | None = REPO_ROOT / "data" / "raw" / "monitor"
    stale_after_s: int = 3600         # source considered stale if no new final block for this long


@dataclass
class PollResult:
    ok: bool
    tip_height: int | None = None
    final_height: int | None = None
    ingested: list[int] = field(default_factory=list)
    duplicates_skipped: int = 0
    requests: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


class BlockMonitor:
    def __init__(self, db: StateDB, source_factory: Callable[[], BlockSource],
                 config: MonitorConfig | None = None, clock: Callable[[], float] = time.time):
        self.db = db
        self.source_factory = source_factory
        self.config = config or MonitorConfig()
        self.clock = clock

    # ----------------------------------------------------------- polling
    def poll(self) -> PollResult:
        """One bounded poll. Each poll uses a fresh source, so each poll has its own request budget."""
        started = utc_now_iso()
        source = self.source_factory()
        res = PollResult(ok=False)
        try:
            tip = source.tip_height()
            final = tip - (self.config.confirmations - 1)
            res.tip_height, res.final_height = tip, final
            last = self.db.max_height()
            start = (final - self.config.backfill_blocks + 1) if last is None else last + 1
            start = max(start, 0)
            end = min(final, start + self.config.max_blocks_per_poll - 1)
            for height in range(start, end + 1):
                bh = source.block_hash_at(height)
                if self.db.block_by_hash(bh) or self.db.block_by_height(height):
                    res.duplicates_skipped += 1
                    continue
                raw = source.block_raw(bh)
                self._ingest(height, bh, raw, source.name)
                res.ingested.append(height)
            res.ok = True
        except ContinuityError as exc:
            res.error = f"continuity_error: {exc}"
        except Exception as exc:  # noqa: BLE001 - recorded as health data, never swallowed silently
            res.error = f"{type(exc).__name__}: {exc}"[:500]
        res.requests = source.requests_made
        self.db.execute(
            "INSERT INTO polls (started_at, finished_at, source, ok, tip_height, final_height, "
            "ingested, duplicates_skipped, requests, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (started, utc_now_iso(), source.name, int(res.ok), res.tip_height, res.final_height,
             len(res.ingested), res.duplicates_skipped, res.requests, res.error),
        )
        self.db.commit()
        return res

    def run(self, polls: int, interval_s: float, sleep: Callable[[float], None] = time.sleep,
            on_poll: Callable[[PollResult], None] | None = None) -> list[PollResult]:
        """Poll ``polls`` times, ``interval_s`` apart (bounded: there is no infinite loop)."""
        results = []
        for i in range(polls):
            r = self.poll()
            results.append(r)
            if on_poll:
                on_poll(r)
            if i < polls - 1:
                sleep(interval_s)
        return results

    # ---------------------------------------------------------- ingestion
    def ingest_block(self, height: int, bh: str, raw: bytes, source_name: str) -> None:
        """Verify and store one specific block (e.g. a historical block named by an investigation)."""
        if self.db.block_by_hash(bh):
            return
        self._ingest(height, bh, raw, source_name)

    def _ingest(self, height: int, bh: str, raw: bytes, source_name: str) -> None:
        block, verification = parse_and_verify_block(raw, bh)
        if not verification.ok:
            raise ValueError(f"block {height} {bh} failed verification: {verification.to_dict()}")
        prev = self.db.block_by_height(height - 1)
        if prev is not None and prev["hash"] != block.prev_block_hash:
            raise ContinuityError(
                f"block {height} prev_hash {block.prev_block_hash[:16]}... != stored "
                f"{prev['hash'][:16]}... at {height - 1} (possible reorg; human review required)"
            )
        raw_sha = sha256_bytes(raw)
        if self.config.save_raw_dir is not None:
            write_bytes(Path(self.config.save_raw_dir) / f"block_{height}_{bh}.raw.gz",
                        gzip_deterministic(raw))
        n_out = sum(len(t.outputs) for t in block.txs)
        self.db.execute(
            "INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (height, bh, block.prev_block_hash, block.timestamp, len(block.txs), n_out, raw_sha,
             len(raw), 1, source_name, utc_now_iso()),
        )
        self.db.conn.executemany(
            "INSERT INTO outputs (height, tx_index, txid, vout, value_sats, script_type, is_coinbase, address) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(height, i, t.txid, v, o.value_sats, o.script_type, int(t.is_coinbase), o.address)
             for i, t in enumerate(block.txs) for v, o in enumerate(t.outputs)],
        )
        self.db.commit()

    # ------------------------------------------------------------- health
    def health(self) -> dict[str, Any]:
        polls = self.db.query("SELECT * FROM polls ORDER BY id DESC LIMIT 50")
        consecutive_failures = 0
        for p in polls:
            if p["ok"]:
                break
            consecutive_failures += 1
        last_ok = next((p for p in polls if p["ok"]), None)
        latest_h = self.db.max_height()
        latest = self.db.block_by_height(latest_h) if latest_h is not None else None
        now = self.clock()
        block_age = (now - latest["timestamp"]) if latest else None
        final_lag = (last_ok["final_height"] - latest_h) if (last_ok and latest_h is not None) else None
        if not polls:
            status = "never_polled"
        elif consecutive_failures >= 3:
            status = "down"
        elif consecutive_failures > 0:
            status = "degraded"
        elif block_age is not None and block_age > self.config.stale_after_s + 3600 * 2:
            status = "stale"
        else:
            status = "healthy"
        return {
            "status": status,
            "consecutive_failures": consecutive_failures,
            "last_poll_at": polls[0]["finished_at"] if polls else None,
            "last_success_at": last_ok["finished_at"] if last_ok else None,
            "last_error": polls[0]["error"] if polls and not polls[0]["ok"] else None,
            "latest_height": latest_h,
            "latest_block_hash": latest["hash"] if latest else None,
            "latest_block_time_utc": (datetime.fromtimestamp(latest["timestamp"], timezone.utc)
                                      .strftime("%Y-%m-%dT%H:%M:%SZ") if latest else None),
            "latest_block_age_s": round(block_age, 1) if block_age is not None else None,
            "blocks_behind_final": final_lag,
            "blocks_stored": len(self.db.heights()),
        }
