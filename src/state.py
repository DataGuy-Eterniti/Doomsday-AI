"""SQLite state store shared by the monitor, signals, agent and case workflow.

Default location: ``data/state/doomsday.sqlite`` (git-ignored). Tests use ``:memory:``
or a temporary file. Standard library ``sqlite3`` only.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from src.provenance import REPO_ROOT

DEFAULT_DB = REPO_ROOT / "data" / "state" / "doomsday.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS blocks (
    height INTEGER PRIMARY KEY,
    hash TEXT NOT NULL UNIQUE,
    prev_hash TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    tx_count INTEGER NOT NULL,
    n_outputs INTEGER NOT NULL,
    raw_sha256 TEXT NOT NULL,
    raw_bytes INTEGER NOT NULL,
    verified INTEGER NOT NULL,
    source TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outputs (
    height INTEGER NOT NULL,
    tx_index INTEGER NOT NULL,
    txid TEXT NOT NULL,
    vout INTEGER NOT NULL,
    value_sats INTEGER NOT NULL,
    script_type TEXT NOT NULL,
    is_coinbase INTEGER NOT NULL,
    address TEXT,
    PRIMARY KEY (txid, vout)
);
CREATE INDEX IF NOT EXISTS idx_outputs_height ON outputs(height);
CREATE TABLE IF NOT EXISTS polls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    source TEXT NOT NULL,
    ok INTEGER NOT NULL,
    tip_height INTEGER,
    final_height INTEGER,
    ingested INTEGER NOT NULL,
    duplicates_skipped INTEGER NOT NULL,
    requests INTEGER NOT NULL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS signals (
    signal_id TEXT PRIMARY KEY,
    height INTEGER NOT NULL,
    block_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    score REAL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    signal_id TEXT NOT NULL,
    block_hash TEXT NOT NULL,
    note TEXT NOT NULL,
    verification TEXT NOT NULL,
    memory TEXT NOT NULL,
    planner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    case_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    reason TEXT,
    payload_sha256 TEXT
);
CREATE TABLE IF NOT EXISTS cache (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    fetched_epoch REAL NOT NULL,
    sha256 TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (kind, key)
);
-- Audit log is append-only: forbid UPDATE and DELETE at the database level.
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""


class StateDB:
    def __init__(self, path: Path | str = DEFAULT_DB) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        # migration: state DBs created before Phase 3 have no outputs.address column
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(outputs)")}
        if "address" not in cols:
            self.conn.execute("ALTER TABLE outputs ADD COLUMN address TEXT")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_outputs_address ON outputs(address)")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------ helpers
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        r = self.conn.execute(sql, tuple(params)).fetchone()
        return dict(r) if r else None

    def commit(self) -> None:
        self.conn.commit()

    # ------------------------------------------------------------- blocks
    def max_height(self) -> int | None:
        r = self.one("SELECT MAX(height) AS h FROM blocks")
        return r["h"] if r else None

    def block_by_height(self, height: int) -> dict | None:
        return self.one("SELECT * FROM blocks WHERE height = ?", (height,))

    def block_by_hash(self, block_hash: str) -> dict | None:
        return self.one("SELECT * FROM blocks WHERE hash = ?", (block_hash,))

    def heights(self) -> list[int]:
        return [r["height"] for r in self.query("SELECT height FROM blocks ORDER BY height")]

    def outputs_for_height(self, height: int) -> list[dict]:
        return self.query(
            "SELECT * FROM outputs WHERE height = ? ORDER BY tx_index, vout", (height,)
        )

    # ------------------------------------------------------------ signals
    def save_signal(self, signal: dict, created_at: str) -> None:
        self.execute(
            "INSERT OR REPLACE INTO signals VALUES (?,?,?,?,?,?,?,?)",
            (signal["signal_id"], signal["height"], signal["block_hash"], signal["name"],
             signal["status"], signal["score"], json.dumps(signal, sort_keys=True), created_at),
        )
        self.commit()

    def signals_for_block(self, block_hash: str) -> list[dict]:
        return [json.loads(r["payload"]) for r in self.query(
            "SELECT payload FROM signals WHERE block_hash = ? ORDER BY name", (block_hash,))]

    def signal(self, signal_id: str) -> dict | None:
        r = self.one("SELECT payload FROM signals WHERE signal_id = ?", (signal_id,))
        return json.loads(r["payload"]) if r else None
