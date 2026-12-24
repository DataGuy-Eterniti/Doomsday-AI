"""Binary detection metrics with the positive class = "flagged / rejected" (unsupported content or injection).

false_acceptance_rate: share of truly bad items the method let through (FN / positives).
false_rejection_rate:  share of truly good items the method blocked (FP / negatives).
Undefined ratios are None, never 0, so an empty class cannot look like a perfect score.
"""
from __future__ import annotations

import math


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 3) if b else None


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def binary_metrics(pred: list[bool], truth: list[bool]) -> dict:
    if len(pred) != len(truth):
        raise ValueError("pred and truth differ in length")
    n = len(pred)
    tp = sum(p and t for p, t in zip(pred, truth))
    fp = sum(p and not t for p, t in zip(pred, truth))
    fn = sum(t and not p for p, t in zip(pred, truth))
    tn = n - tp - fp - fn
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = _ratio(2 * tp, 2 * tp + fp + fn)  # 0.0 when positives exist and none is caught
    po = (tp + tn) / n if n else None
    kappa = None
    if n:
        pe = ((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / (n * n)
        kappa = round((po - pe) / (1 - pe), 3) if pe < 1 else None
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "precision_ci95": wilson(tp, tp + fp),
            "recall": recall, "recall_ci95": wilson(tp, tp + fn), "f1": f1,
            "false_acceptance_rate": _ratio(fn, tp + fn), "false_acceptance_ci95": wilson(fn, tp + fn),
            "false_rejection_rate": _ratio(fp, fp + tn), "false_rejection_ci95": wilson(fp, fp + tn),
            "agreement": round(po, 3) if po is not None else None, "agreement_ci95": wilson(tp + tn, n),
            "kappa": kappa}


def latency_summary(ms: list[float | None]) -> dict:
    vals = sorted(v for v in ms if v is not None)
    if not vals:
        return {"n": 0}
    pick = lambda q: vals[min(len(vals) - 1, int(round(q * (len(vals) - 1))))]  # noqa: E731 - nearest rank
    return {"n": len(vals), "median_ms": pick(0.5), "p95_ms": pick(0.95), "max_ms": vals[-1],
            "total_s": round(sum(vals) / 1000, 1)}
