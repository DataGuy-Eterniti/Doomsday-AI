"""Offline monitor tests using replay of real early-chain blocks (heights 0-11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.monitoring.monitor import BlockMonitor, MonitorConfig
from src.monitoring.sources import ReplaySource
from src.state import StateDB

CHAIN = Path(__file__).parent / "fixtures" / "chain"


def make(tip=None, backfill=4, per_poll=12, **src_kw):
    db = StateDB(":memory:")
    src = ReplaySource.from_dir(CHAIN, tip=tip)
    for k, v in src_kw.items():
        setattr(src, k, v)
    mon = BlockMonitor(db, lambda: src, MonitorConfig(backfill_blocks=backfill,
                                                      max_blocks_per_poll=per_poll, save_raw_dir=None),
                       clock=lambda: 1231006505 + 3600 * 3)
    return db, src, mon


def test_first_poll_backfills_only_final_blocks():
    db, src, mon = make(tip=8, backfill=3)  # final = 8 - 5 = 3 -> heights 1..3
    r = mon.poll()
    assert r.ok and r.tip_height == 8 and r.final_height == 3
    assert r.ingested == [1, 2, 3]
    assert db.heights() == [1, 2, 3]


def test_incremental_polls_checkpoint_and_no_duplicates():
    db, src, mon = make(tip=8, backfill=3)
    mon.poll()
    src.tip = 11  # chain advanced; final = 6
    r2 = mon.poll()
    assert r2.ingested == [4, 5, 6]
    r3 = mon.poll()  # nothing new
    assert r3.ok and r3.ingested == [] and r3.duplicates_skipped == 0
    assert db.heights() == [1, 2, 3, 4, 5, 6]
    assert db.query("SELECT COUNT(*) AS n FROM polls")[0]["n"] == 3


def test_checkpoint_persists_across_restarts(tmp_path):
    path = tmp_path / "state.sqlite"
    src = ReplaySource.from_dir(CHAIN, tip=8)
    cfg = MonitorConfig(backfill_blocks=2, save_raw_dir=None)
    BlockMonitor(StateDB(path), lambda: src, cfg).poll()
    src.tip = 10
    r = BlockMonitor(StateDB(path), lambda: src, cfg).poll()  # new process, same DB
    assert r.ingested == [4, 5]
    assert StateDB(path).heights() == [2, 3, 4, 5]


def test_duplicate_blocks_are_skipped_not_reingested(monkeypatch):
    db, src, mon = make(tip=8, backfill=3)
    mon.poll()  # stores 1..3
    n_outputs = db.query("SELECT COUNT(*) AS n FROM outputs")[0]["n"]
    # Simulate a stale checkpoint (e.g. restored from an older copy): monitor revisits 2..4.
    monkeypatch.setattr(db, "max_height", lambda: 1)
    src.tip = 9  # final 4
    r = mon.poll()
    assert r.ok and r.duplicates_skipped == 2 and r.ingested == [4]
    assert db.query("SELECT COUNT(*) AS n FROM outputs")[0]["n"] == n_outputs + 1


def test_max_blocks_per_poll_bounds_work():
    db, src, mon = make(tip=16, backfill=10, per_poll=4)  # final 11 -> want 2..11, cap 4
    r = mon.poll()
    assert r.ingested == [2, 3, 4, 5]
    assert r.requests == 1 + 2 * 4


def test_outputs_and_verification_are_stored():
    db, _, mon = make(tip=8, backfill=1)
    mon.poll()
    blk = db.block_by_height(3)
    assert blk["verified"] == 1 and blk["tx_count"] == 1
    outs = db.outputs_for_height(3)
    assert len(outs) == 1 and outs[0]["value_sats"] == 5_000_000_000 and outs[0]["is_coinbase"] == 1


def test_continuity_error_stops_and_is_recorded():
    db, src, mon = make(tip=8, backfill=3)
    mon.poll()
    # Corrupt the stored parent hash to simulate a fork between polls.
    db.execute("UPDATE blocks SET hash = ? WHERE height = 3", ("f" * 64,))
    db.commit()
    src.tip = 9
    r = mon.poll()
    assert not r.ok and r.error.startswith("continuity_error")
    assert 4 not in db.heights()


def test_health_tracks_failures_and_recovery():
    db, src, mon = make(tip=8, backfill=2)
    assert mon.health()["status"] == "never_polled"
    src.fail_next = 1
    r = mon.poll()
    assert not r.ok and "injected" in r.error
    h = mon.health()
    assert h["status"] == "degraded" and h["consecutive_failures"] == 1
    for _ in range(2):
        src.fail_next = 1
        mon.poll()
    assert mon.health()["status"] == "down"
    mon.poll()
    h = mon.health()
    assert h["status"] in ("healthy", "stale") and h["consecutive_failures"] == 0
    assert h["latest_height"] == 3 and h["blocks_behind_final"] == 0
    assert h["latest_block_time_utc"].startswith("2009-01-09")


def test_freshness_marks_stale_source():
    db = StateDB(":memory:")
    src = ReplaySource.from_dir(CHAIN, tip=8)
    mon = BlockMonitor(db, lambda: src, MonitorConfig(backfill_blocks=1, save_raw_dir=None),
                       clock=lambda: 1_900_000_000)  # far in the future
    mon.poll()
    assert mon.health()["status"] == "stale"


def test_run_is_bounded_and_sleeps_between_polls():
    db, src, mon = make(tip=8, backfill=1)
    sleeps = []
    results = mon.run(polls=3, interval_s=30, sleep=sleeps.append)
    assert len(results) == 3 and sleeps == [30, 30]


def test_replay_rejects_empty_dir(tmp_path):
    with pytest.raises(ValueError):
        ReplaySource.from_dir(tmp_path)


def test_raw_blocks_saved_deterministically(tmp_path):
    db = StateDB(":memory:")
    src = ReplaySource.from_dir(CHAIN, tip=8)
    BlockMonitor(db, lambda: src, MonitorConfig(backfill_blocks=1, save_raw_dir=tmp_path)).poll()
    files = list(tmp_path.glob("block_3_*.raw.gz"))
    assert len(files) == 1
