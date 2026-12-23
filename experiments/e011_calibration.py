"""Exploratory temporal calibration on verified E009 blocks; no network or production threshold changes."""
from __future__ import annotations

import gzip
import json
import re
import time
from collections import Counter
from dataclasses import asdict, replace

from src.detection.signals import SignalConfig, compute_signals
from src.monitoring.monitor import BlockMonitor, MonitorConfig
from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, verify_manifest, write_json
from src.state import StateDB


def run():
    started, run_id = utc_now_iso(), make_run_id("E011")
    root = REPO_ROOT / "results/processed/e011_calibration" / run_id
    # Fixed alternatives declared before computation. No E006 evaluation data are accessed.
    variants = {"default": SignalConfig(), "stricter": replace(SignalConfig(), outlier_alpha=1e-6, repeat_z=5.0),
                "longer_reference": replace(SignalConfig(), window=16, min_reference_blocks=8)}
    cfg = {"variants": {k: asdict(v) for k, v in variants.items()}, "digit_ratio_strict": 2.0,
           "split_height": 980790, "minutes_per_case_assumption": 15, "analyst_minutes_per_day_assumption": 360,
           "blocks_per_day_assumption": 144, "scope": "exploratory: E009 aggregate and alert descriptions previously seen; not untouched validation"}
    protocol = write_json(root / "protocol.json", cfg)
    manifests, raw_paths = [], {}
    for run in ("E002-20261219T131428Z", "E004-20261219T141541Z", "E009-20261219T144510Z"):
        p = REPO_ROOT / "data/manifests" / f"{run}.json"
        man = json.loads(p.read_text())
        if verify_manifest(man):
            raise RuntimeError(f"Input manifest failed: {run}")
        manifests.append(file_record(p).to_dict())
        for item in man["artefacts"]:
            match = re.search(r"block_(\d+)_([0-9a-f]{64})\.raw\.gz$", item["path"])
            if match and 980775 <= int(match[1]) <= 980804:
                raw_paths[int(match[1])] = (match[2], REPO_ROOT / item["path"])
    if len(raw_paths) != 30:
        raise RuntimeError(f"Need all 30 verified blocks; found {len(raw_paths)}")
    db = StateDB(":memory:")
    monitor = BlockMonitor(db, lambda: None, MonitorConfig(save_raw_dir=None))
    for height, (bh, path) in sorted(raw_paths.items()):
        monitor.ingest_block(height, bh, gzip.decompress(path.read_bytes()), "historical_replay:E009")
    t0 = time.perf_counter()
    all_rows, summaries = [], []
    for name, config in variants.items():
        for height in db.heights():
            sigs = [s.to_dict() for s in compute_signals(db, height, config, store=False)]
            if name == "stricter":
                for sig in sigs:
                    if sig["name"] == "empirical_digit_profile" and sig["status"] == "ALERT" and sig["score"] <= 2:
                        sig["status"] = "NORMAL"
            rows = db.outputs_for_height(height)
            all_rows.append({"variant": name, "height": height, "split": "development" if height < cfg["split_height"] else "later_comparison",
                             "signals": sigs, "outputs": len(rows),
                             "script_types": dict(Counter(r["script_type"] for r in rows)),
                             "coinbase_outputs": sum(r["is_coinbase"] for r in rows),
                             "distinct_transactions": len({r["txid"] for r in rows})})
    # Consensus is an operational queue filter, not a claim of improved detection accuracy.
    for name in (*variants, "two_signal_queue"):
        for split in ("all", "development", "later_comparison"):
            rs = [r for r in all_rows if r["variant"] == ("default" if name == "two_signal_queue" else name)
                  and (split == "all" or r["split"] == split)]
            eligible = [r for r in rs if any(s["status"] in ("NORMAL", "ALERT") for s in r["signals"])]
            alerts = [r for r in eligible if sum(s["status"] == "ALERT" for s in r["signals"]) >= (2 if name == "two_signal_queue" else 1)]
            rate = len(alerts) / len(eligible) if eligible else None
            summaries.append({"variant": name, "split": split, "evaluable_blocks": len(eligible),
                "alert_blocks": len(alerts), "alert_rate": rate, "alert_heights": [r["height"] for r in alerts],
                "per_signal_alerts": dict(Counter(s["name"] for r in rs for s in r["signals"] if s["status"] == "ALERT")),
                "projected_cases_per_day": rate * 144 if rate is not None else None,
                "projected_review_minutes_per_day": rate * 144 * 15 if rate is not None else None,
                "projected_analysts_at_360_minutes": rate * 144 * 15 / 360 if rate is not None else None})
    result = {"run_id": run_id, "data_mode": "historical_replay", "summaries": summaries,
              "execution_seconds": time.perf_counter() - t0, "network_requests": 0, "personal_cost_usd": 0,
              "limitations": ["No ground-truth fraud labels: alert rate is not a false-positive rate.",
                "Small, temporally correlated sample; later comparison has been seen in E009 and is exploratory.",
                "Operational capacity is a stated scenario assumption, not measured analyst throughput.",
                "Digit features are script-stratified; amount/repetition baselines remain pooled and can reflect cohort mix.",
                "No alternative selected for production; suppression may lose important signals."]}
    p1 = write_json(root / "summary.json", result)
    p2 = write_json(root / "block_results.json", all_rows)
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(
        run_id=run_id, experiment="E011_calibration", started_at=started, config=cfg, files=[protocol, p1, p2],
        extra={"inputs": manifests}))
    print(json.dumps(result, indent=2))
    db.close()


if __name__ == "__main__":
    run()
