"""Per-block anomaly signals with evidence, or an explicit INSUFFICIENT_EVIDENCE outcome.

Every signal compares the current block with an **empirical reference window**: the
``window`` most recent *earlier* stored blocks. It never uses the current or future blocks.
The one exception is the theoretical Benford signal. It is reported as INFO and never raises
an alert, because E003 showed raw Bitcoin output values never conform to Benford's Law.

Signals are anomaly indicators for analyst triage. They are not findings of wrongdoing.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from src.forensics.benford import CAVEAT, benford_test, digit_support, extract_digits
from src.state import StateDB

ALERT, NORMAL, INFO, INSUFFICIENT = "ALERT", "NORMAL", "INFO", "INSUFFICIENT_EVIDENCE"

SIGNAL_CAVEAT = (
    "Statistical anomaly indicator for analyst triage only. Unusual amount patterns have many "
    "legitimate causes (exchange batching, mining payouts, protocol dust limits, consolidation). "
    "It is not evidence of wrongdoing."
)


@dataclass(frozen=True)
class SignalConfig:
    window: int = 8
    min_reference_blocks: int = 5
    min_cohort_n: int = 300
    bootstrap_reps: int = 400
    bootstrap_alpha: float = 0.001
    outlier_z: float = 4.0
    outlier_alpha: float = 1e-4
    outlier_min_count: int = 3
    repeat_min_count: int = 25
    repeat_z: float = 3.5
    dust_max_sats: int = 1000
    max_evidence_items: int = 10
    seed: int = 20261219


@dataclass
class Signal:
    name: str
    height: int
    block_hash: str
    status: str
    score: float | None
    threshold: float | None
    sample_size: int
    reference_heights: list[int]
    evidence: dict[str, Any]
    explanation: str
    method: str
    caveat: str = SIGNAL_CAVEAT
    signal_id: str = field(init=False)

    def __post_init__(self) -> None:
        self.signal_id = f"{self.block_hash}:{self.name}"
        if self.score is not None:
            self.score = float(round(self.score, 6))

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


# ----------------------------------------------------------------- helpers
def js_divergence(p: np.ndarray, q: np.ndarray) -> float:
    """Jensen-Shannon divergence (base 2, bounded in [0, 1]) between two distributions."""
    p = np.asarray(p, float) / np.sum(p)
    q = np.asarray(q, float) / np.sum(q)
    m = 0.5 * (p + q)

    def kl(a, b):
        mask = a > 0
        return float(np.sum(a[mask] * np.log2(a[mask] / b[mask])))

    return max(0.0, 0.5 * kl(p, m) + 0.5 * kl(q, m))


def poisson_sf(k: int, lam: float) -> float:
    """P(X >= k) for X ~ Poisson(lam), summed in log space (stable for small tails)."""
    if k <= 0:
        return 1.0
    if lam <= 0:
        return 0.0
    total, i = 0.0, k
    log_lam = math.log(lam)
    while True:
        term = math.exp(-lam + i * log_lam - math.lgamma(i + 1))
        total += term
        if (i > lam and term < total * 1e-16) or i > k + 100_000:
            break
        i += 1
    return min(1.0, total)


def robust_z(x: float, sample: list[float] | np.ndarray, floor: float = 1.0) -> float:
    s = np.asarray(sample, float)
    med = float(np.median(s))
    mad = 1.4826 * float(np.median(np.abs(s - med)))
    return (x - med) / max(mad, floor)


def _first_digit_counts(values: list[int]) -> np.ndarray:
    d = extract_digits(values, "first").digits
    return np.array([(d == k).sum() for k in digit_support("first")], dtype=float)


def _txids(rows: list[dict], limit: int) -> list[dict]:
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: -r["value_sats"]):
        key = (r["txid"], r["vout"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"txid": r["txid"], "vout": r["vout"], "value_sats": r["value_sats"],
                    "script_type": r["script_type"]})
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------ signals
def benford_theoretical(height, bh, rows, ref, cfg) -> Signal:
    values = [r["value_sats"] for r in rows if r["value_sats"] > 0]
    if len(values) < 1000:
        return Signal("benford_theoretical", height, bh, INSUFFICIENT, None, None, len(values), [],
                      {}, f"Only {len(values)} positive outputs; below the 1,000 needed for MAD.",
                      "Benford first digit, MAD (Nigrini 2012)")
    r = benford_test(values, "first")
    status = INFO if r.applicability["status"] != "not_applicable" else INSUFFICIENT
    return Signal(
        "benford_theoretical", height, bh, status, r.mad, None, r.n, [],
        {"mad_conformity": r.mad_conformity, "chi2": round(r.chi2, 3),
         "applicability": r.applicability["status"], "benford_caveat": CAVEAT},
        "Reported for context only. Never alerts: raw Bitcoin output values are structurally "
        "non-Benford (E003), so the theoretical curve is not a valid alert baseline.",
        "Benford first digit, MAD (Nigrini 2012)")


def empirical_digit_profile(height, bh, rows, ref, cfg, rng) -> Signal:
    cohorts = sorted({r["script_type"] for r in rows} - {"op_return"})
    results, alerts = [], []
    for c in cohorts:
        cur_vals = [r["value_sats"] for r in rows if r["script_type"] == c and r["value_sats"] > 0]
        ref_counts = {h: _first_digit_counts([r["value_sats"] for r in rs
                                              if r["script_type"] == c and r["value_sats"] > 0])
                      for h, rs in ref.items()}
        ref_counts = {h: v for h, v in ref_counts.items() if v.sum() >= cfg.min_cohort_n}
        if len(cur_vals) < cfg.min_cohort_n or len(ref_counts) < cfg.min_reference_blocks:
            results.append({"cohort": c, "status": INSUFFICIENT, "n": len(cur_vals),
                            "reference_blocks": len(ref_counts)})
            continue
        cur = _first_digit_counts(cur_vals)
        pooled = sum(ref_counts.values())
        obs = js_divergence(cur, pooled)
        loo = [js_divergence(v, pooled - v) for v in ref_counts.values()]
        p_ref = pooled / pooled.sum()
        n = int(cur.sum())
        boot = [js_divergence(rng.multinomial(n, p_ref) + 1e-12, pooled)
                for _ in range(cfg.bootstrap_reps)]
        thr = max(max(loo), float(np.quantile(boot, 1 - cfg.bootstrap_alpha)))
        cur_p = cur / cur.sum()
        excess = cur_p - p_ref
        top_digit = int(digit_support("first")[int(np.argmax(excess))])
        res = {"cohort": c, "status": ALERT if obs > thr else NORMAL, "n": n, "jsd": round(obs, 6),
               "threshold": round(thr, 6), "ratio": round(obs / thr, 4) if thr > 0 else None,
               "reference_blocks": len(ref_counts), "max_loo_jsd": round(max(loo), 6),
               "most_overrepresented_first_digit": top_digit,
               "observed_share": round(float(cur_p[top_digit - 1]), 4),
               "reference_share": round(float(p_ref[top_digit - 1]), 4)}
        results.append(res)
        if res["status"] == ALERT:
            alerts.append((res, [r for r in rows if r["script_type"] == c and r["value_sats"] > 0
                                 and str(r["value_sats"])[0] == str(top_digit)]))
    evaluable = [r for r in results if r["status"] != INSUFFICIENT]
    if not evaluable:
        return Signal("empirical_digit_profile", height, bh, INSUFFICIENT, None, None,
                      len(rows), sorted(ref), {"cohorts": results},
                      "No script-type cohort has enough outputs in this block and the reference window.",
                      "First-digit Jensen-Shannon divergence vs rolling empirical baseline")
    worst = max(evaluable, key=lambda r: r["ratio"] or 0)
    evidence: dict[str, Any] = {"cohorts": results}
    if alerts:
        res, contrib = max(alerts, key=lambda a: a[0]["ratio"])
        evidence["outputs"] = _txids(contrib, cfg.max_evidence_items)
        expl = (f"{res['cohort']} outputs: first-digit JSD {res['jsd']} exceeds threshold "
                f"{res['threshold']} (max leave-one-out {res['max_loo_jsd']}, bootstrap "
                f"{1 - cfg.bootstrap_alpha:.1%}). Digit {res['most_overrepresented_first_digit']} "
                f"share {res['observed_share']} vs reference {res['reference_share']}.")
    else:
        expl = f"All {len(evaluable)} evaluable cohorts within their empirical thresholds."
    return Signal("empirical_digit_profile", height, bh, ALERT if alerts else NORMAL,
                  worst["ratio"], 1.0, sum(r["n"] for r in evaluable), sorted(ref), evidence, expl,
                  "First-digit Jensen-Shannon divergence vs rolling empirical baseline "
                  "(threshold = max(leave-one-out JSD, multinomial bootstrap quantile))")


def amount_outliers(height, bh, rows, ref, cfg) -> Signal:
    def usable(rs):
        return [r for r in rs if r["value_sats"] > 0 and r["script_type"] != "op_return"]

    cur = usable(rows)
    ref_vals = np.log10([r["value_sats"] for rs in ref.values() for r in usable(rs)] or [1])
    if len(ref) < cfg.min_reference_blocks or len(cur) < cfg.min_cohort_n:
        return Signal("amount_outliers", height, bh, INSUFFICIENT, None, None, len(cur), sorted(ref),
                      {}, "Not enough reference blocks or outputs for a robust baseline.",
                      "Robust log10-amount z-score vs reference window; Poisson count test")
    med = float(np.median(ref_vals))
    mad = 1.4826 * float(np.median(np.abs(ref_vals - med)))
    z_ref = (ref_vals - med) / mad
    rate = float(np.mean(z_ref > cfg.outlier_z))
    z_cur = (np.log10([r["value_sats"] for r in cur]) - med) / mad
    extreme = [r for r, z in zip(cur, z_cur) if z > cfg.outlier_z]
    lam = max(rate * len(cur), 1e-9)
    p = poisson_sf(len(extreme), lam)
    alert = p < cfg.outlier_alpha and len(extreme) >= cfg.outlier_min_count
    return Signal(
        "amount_outliers", height, bh, ALERT if alert else NORMAL, -math.log10(max(p, 1e-300)),
        -math.log10(cfg.outlier_alpha), len(cur), sorted(ref),
        {"extreme_count": len(extreme), "expected_count": round(lam, 3),
         "reference_extreme_rate": round(rate, 6), "z_threshold": cfg.outlier_z,
         "threshold_sats": int(10 ** (med + cfg.outlier_z * mad)),
         "poisson_p": p, "outputs": _txids(extreme, cfg.max_evidence_items)},
        f"{len(extreme)} outputs above {int(10 ** (med + cfg.outlier_z * mad)):,} sats "
        f"(robust z > {cfg.outlier_z}); {lam:.1f} expected from the reference rate; Poisson p = {p:.3g}.",
        "Robust log10-amount z-score vs reference window; Poisson count test")


def repeated_amounts(height, bh, rows, ref, cfg) -> Signal:
    def max_repeat(rs):
        c = Counter(r["value_sats"] for r in rs if r["value_sats"] > cfg.dust_max_sats)
        return c.most_common(1)[0] if c else (None, 0)

    if len(ref) < cfg.min_reference_blocks:
        return Signal("repeated_amounts", height, bh, INSUFFICIENT, None, None, len(rows), sorted(ref),
                      {}, "Not enough reference blocks.", "Max exact-amount repetition vs reference window")
    value, count = max_repeat(rows)
    ref_counts = [max_repeat(rs)[1] for rs in ref.values()]
    same_value_ref = [sum(1 for r in rs if r["value_sats"] == value) for rs in ref.values()]
    z = robust_z(count, ref_counts, floor=max(1.0, 0.1 * float(np.median(ref_counts))))
    # Fix (2026-12-19, found on real E002 blocks): with a short window a robust z alone fired at
    # 399 repeats although a reference block already had 400. Require exceeding every reference max.
    exceeds_all = count > max(ref_counts)
    alert = count >= cfg.repeat_min_count and z > cfg.repeat_z and exceeds_all
    matching = [r for r in rows if r["value_sats"] == value]
    recurring = sum(1 for c in same_value_ref if c >= cfg.repeat_min_count)
    return Signal(
        "repeated_amounts", height, bh, ALERT if alert else NORMAL, z, cfg.repeat_z, len(rows),
        sorted(ref),
        {"value_sats": value, "count": count, "distinct_txids": len({r["txid"] for r in matching}),
         "reference_max_repeat_counts": ref_counts, "exceeds_all_reference_maxima": exceeds_all,
         "same_value_counts_in_reference_blocks": same_value_ref,
         "recurring_in_reference_blocks": recurring,
         "dust_excluded_at_or_below_sats": cfg.dust_max_sats,
         "outputs": _txids(matching, cfg.max_evidence_items)},
        f"Most repeated non-dust amount: {value} sats x {count} outputs "
        f"(reference block maxima {sorted(ref_counts)}; robust z = {z:.2f}; same amount repeated "
        f">= {cfg.repeat_min_count} times in {recurring}/{len(ref_counts)} reference blocks).",
        "Max exact-amount repetition vs reference window (robust z AND above every reference max)")


def compute_signals(db: StateDB, height: int, cfg: SignalConfig | None = None,
                    store: bool = True) -> list[Signal]:
    cfg = cfg or SignalConfig()
    blk = db.block_by_height(height)
    if blk is None:
        raise KeyError(f"block {height} not stored")
    rows = db.outputs_for_height(height)
    ref_heights = [h for h in db.heights() if h < height][-cfg.window:]
    ref = {h: db.outputs_for_height(h) for h in ref_heights}
    rng = np.random.default_rng(cfg.seed + height)
    sigs = [
        benford_theoretical(height, blk["hash"], rows, ref, cfg),
        empirical_digit_profile(height, blk["hash"], rows, ref, cfg, rng),
        amount_outliers(height, blk["hash"], rows, ref, cfg),
        repeated_amounts(height, blk["hash"], rows, ref, cfg),
    ]
    if store:
        from src.provenance import utc_now_iso

        for s in sigs:
            db.save_signal(s.to_dict(), utc_now_iso())
    return sigs
