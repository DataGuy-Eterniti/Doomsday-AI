"""Tests for per-block signals using synthetic (simulated) blocks with planted anomalies."""

from __future__ import annotations

import math

import numpy as np
import pytest
import scipy.stats as st

from src.detection.signals import (
    ALERT,
    INFO,
    INSUFFICIENT,
    NORMAL,
    SignalConfig,
    compute_signals,
    js_divergence,
    poisson_sf,
)
from src.state import StateDB

TYPES = ["p2wpkh", "p2tr", "p2sh"]


def _insert_block(db, height, outputs):
    bh = f"{height:064x}"
    db.execute("INSERT INTO blocks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (height, bh, f"{height - 1:064x}", 1_700_000_000 + 600 * height, len(outputs),
                len(outputs), "0" * 64, 1, 1, "synthetic", "2026-12-19T00:00:00Z"))
    db.conn.executemany("INSERT INTO outputs (height, tx_index, txid, vout, value_sats, script_type, is_coinbase) "
                        "VALUES (?,?,?,?,?,?,?)",
                        [(height, i, f"{height:032x}{i:032x}", 0, int(v), t, 0)
                         for i, (v, t) in enumerate(outputs)])
    db.commit()
    return bh


def _normal_outputs(rng, n=3000):
    vals = np.maximum(rng.lognormal(mean=12, sigma=2.2, size=n).astype(int), 1001)
    types = rng.choice(TYPES, size=n, p=[0.7, 0.2, 0.1])
    return list(zip(vals, types))


def _db_with_reference(seed=0, n_ref=8):
    db = StateDB(":memory:")
    rng = np.random.default_rng(seed)
    for h in range(100, 100 + n_ref):
        _insert_block(db, h, _normal_outputs(rng))
    return db, rng


def by_name(sigs):
    return {s.name: s for s in sigs}


# ---------------------------------------------------------------- helpers
def test_jsd_properties():
    p = np.array([0.5, 0.5]); q = np.array([1.0, 0.0])
    assert js_divergence(p, p) == pytest.approx(0.0)
    assert 0 < js_divergence(p, q) <= 1
    assert js_divergence(p, q) == pytest.approx(js_divergence(q, p))
    assert js_divergence(np.array([1.0, 0]), np.array([0, 1.0])) == pytest.approx(1.0)


@pytest.mark.parametrize("k, lam", [(0, 3.0), (1, 0.5), (5, 2.0), (20, 3.0), (60, 40.0), (3, 1e-4)])
def test_poisson_sf_matches_scipy(k, lam):
    assert poisson_sf(k, lam) == pytest.approx(st.poisson.sf(k - 1, lam), rel=1e-9, abs=1e-300)


# ------------------------------------------------------------- behaviour
def test_normal_block_raises_no_alerts():
    db, rng = _db_with_reference(seed=1)
    _insert_block(db, 108, _normal_outputs(rng))
    s = by_name(compute_signals(db, 108))
    assert s["benford_theoretical"].status in (INFO, INSUFFICIENT)
    for name in ("empirical_digit_profile", "amount_outliers", "repeated_amounts"):
        assert s[name].status == NORMAL, (name, s[name].explanation)


def test_false_alert_rate_on_clean_blocks_is_low():
    alerts, trials = 0, 0
    for seed in range(10):
        db, rng = _db_with_reference(seed=100 + seed)
        _insert_block(db, 108, _normal_outputs(rng))
        for sig in compute_signals(db, 108, store=False):
            if sig.status == ALERT:
                alerts += 1
            trials += 1
    assert alerts <= 1, f"{alerts} false alerts in {trials} signal evaluations"


def test_repeated_amount_alert_cites_txids():
    db, rng = _db_with_reference(seed=2)
    outs = _normal_outputs(rng) + [(6_250_000, "p2wpkh")] * 300
    _insert_block(db, 108, outs)
    s = by_name(compute_signals(db, 108))["repeated_amounts"]
    assert s.status == ALERT
    assert s.evidence["value_sats"] == 6_250_000 and s.evidence["count"] == 300
    assert len(s.evidence["outputs"]) == 10
    assert all(o["value_sats"] == 6_250_000 for o in s.evidence["outputs"])
    assert s.block_hash == f"{108:064x}" and s.signal_id.endswith(":repeated_amounts")


def test_repeated_amount_no_alert_when_reference_block_had_more():
    """Regression: real E002 data had 399 repeats in the current block and 400 in a reference
    block. A robust z alone (small window) alerted; it must not alert when a reference max is higher."""
    db = StateDB(":memory:")
    rng = np.random.default_rng(11)
    for h, extra in zip(range(100, 105), (54, 210, 220, 224, 400)):
        _insert_block(db, h, _normal_outputs(rng) + [(6_250_000, "p2wpkh")] * extra)
    _insert_block(db, 105, _normal_outputs(rng) + [(6_250_000, "p2wpkh")] * 399)
    s = by_name(compute_signals(db, 105))["repeated_amounts"]
    assert s.status == NORMAL
    assert s.evidence["exceeds_all_reference_maxima"] is False
    assert s.evidence["recurring_in_reference_blocks"] == 5


def test_amount_outlier_alert():
    db, rng = _db_with_reference(seed=3)
    outs = _normal_outputs(rng) + [(int(v), "p2wpkh") for v in rng.uniform(5e11, 2e12, 40)]
    _insert_block(db, 108, outs)
    s = by_name(compute_signals(db, 108))["amount_outliers"]
    assert s.status == ALERT and s.evidence["extreme_count"] >= 40
    assert s.evidence["outputs"][0]["value_sats"] >= 5e11


def test_empirical_digit_shift_alert_in_one_cohort():
    db, rng = _db_with_reference(seed=4)
    outs = _normal_outputs(rng)
    # 600 extra p2tr outputs all starting with digit 7: a large first-digit shift in that cohort.
    outs += [(int(7 * 10 ** rng.integers(4, 8) * rng.uniform(1.0, 1.14)), "p2tr") for _ in range(600)]
    _insert_block(db, 108, outs)
    s = by_name(compute_signals(db, 108))["empirical_digit_profile"]
    assert s.status == ALERT, s.explanation
    p2tr = next(c for c in s.evidence["cohorts"] if c["cohort"] == "p2tr")
    assert p2tr["status"] == ALERT and p2tr["most_overrepresented_first_digit"] == 7
    assert all(str(o["value_sats"]).startswith("7") for o in s.evidence["outputs"])


def test_insufficient_evidence_without_reference_window():
    db = StateDB(":memory:")
    rng = np.random.default_rng(5)
    for h in range(100, 103):  # only 2 reference blocks before 102
        _insert_block(db, h, _normal_outputs(rng))
    s = by_name(compute_signals(db, 102))
    for name in ("empirical_digit_profile", "amount_outliers", "repeated_amounts"):
        assert s[name].status == INSUFFICIENT
        assert s[name].score is None or name == "empirical_digit_profile"


def test_small_block_benford_insufficient():
    db, rng = _db_with_reference(seed=6)
    _insert_block(db, 108, _normal_outputs(rng, n=200))
    s = by_name(compute_signals(db, 108))
    assert s["benford_theoretical"].status == INSUFFICIENT
    assert s["empirical_digit_profile"].status == INSUFFICIENT  # cohorts below min n


def test_reference_window_uses_only_earlier_blocks():
    db, rng = _db_with_reference(seed=7, n_ref=12)
    s = compute_signals(db, 105, SignalConfig(window=8))
    for sig in s:
        assert all(h < 105 for h in sig.reference_heights)


def test_theoretical_benford_never_alerts():
    db, rng = _db_with_reference(seed=8)
    _insert_block(db, 108, [(v, "p2wpkh") for v in rng.uniform(1000, 9999, 3000).astype(int)])
    s = by_name(compute_signals(db, 108))["benford_theoretical"]
    assert s.status in (INFO, INSUFFICIENT)


def test_signals_persist_and_are_json_serialisable():
    import json

    db, rng = _db_with_reference(seed=9)
    bh = _insert_block(db, 108, _normal_outputs(rng))
    compute_signals(db, 108)
    stored = db.signals_for_block(bh)
    assert {s["name"] for s in stored} == {"benford_theoretical", "empirical_digit_profile",
                                            "amount_outliers", "repeated_amounts"}
    json.dumps(stored)
    assert not any(isinstance(s["score"], float) and math.isnan(s["score"]) for s in stored)
