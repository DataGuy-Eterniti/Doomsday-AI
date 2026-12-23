"""E009 - Backfill a bounded range of recent final blocks so empirical baselines mature; report alert rates.

Run:
  .venv\\Scripts\\python.exe -m experiments.e009_backfill --blocks 30 --dry-run     # states the budget, fetches only the tip
  .venv\\Scripts\\python.exe -m experiments.e009_backfill --blocks 30 --max-mb 50

* Range: the ``--blocks`` most recent final blocks (6+ confirmations), ingested oldest first into a fresh state DB.
* Reuse: raw blocks already on disk (E002 snapshot, monitor runs, earlier backfills) are re-verified and reused, so
  they cost no requests. Each new block costs 2 GET requests (hash + raw), about 2.0 MB (measured in E004).
* Hard stops: ``--max-requests`` and ``--max-mb``. The run stops before a fetch that could exceed either.
* Thresholds are the defaults in ``SignalConfig``; they are reported, never tuned here.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.detection.screening import SCREENING_HIT, sanctions_screening
from src.detection.signals import ALERT, INSUFFICIENT, SignalConfig, compute_signals
from src.monitoring.monitor import BlockMonitor, MonitorConfig
from src.pipeline import load_sanctions
from src.provenance import REPO_ROOT, build_manifest, make_run_id, utc_now_iso, write_json
from src.state import StateDB

MB_PER_BLOCK_EST = 2.0     # measured: E004 raw responses averaged 2.01 MB per block
MB_PER_BLOCK_WORST = 4.0   # conservative headroom for a full block
LOCAL_GLOBS = ["data/raw/bitcoin/*/*.raw.gz", "data/raw/monitor/*/*.raw.gz", "data/raw/backfill/*/*.raw.gz"]
NAME = re.compile(r"block_(\d+)_([0-9a-f]{64})\.raw\.gz$")


def local_blocks() -> dict[int, tuple[str, Path]]:
    found: dict[int, tuple[str, Path]] = {}
    for g in LOCAL_GLOBS:
        for p in REPO_ROOT.glob(g):
            m = NAME.search(p.name)
            if m:
                found.setdefault(int(m.group(1)), (m.group(2), p))
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--blocks", type=int, required=True)
    ap.add_argument("--max-requests", type=int, default=120)
    ap.add_argument("--max-mb", type=float, default=50.0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.blocks > 500:
        raise SystemExit("refusing more than 500 blocks")

    client = EsploraClient(EsploraConfig(max_requests=a.max_requests, min_interval_s=0.5))
    tip = client.tip_height()
    final = tip - 5
    heights = list(range(final - a.blocks + 1, final + 1))
    local = local_blocks()
    reuse = [h for h in heights if h in local]
    fetch = [h for h in heights if h not in local]
    plan = {"tip": tip, "final": final, "range": [heights[0], heights[-1]], "blocks": len(heights),
            "reuse_local": len(reuse), "fetch_new": len(fetch), "requests_planned": 1 + 2 * len(fetch),
            "est_download_mb": round(len(fetch) * MB_PER_BLOCK_EST, 1),
            "caps": {"max_requests": a.max_requests, "max_mb": a.max_mb}}
    print("[plan]", json.dumps(plan))
    if a.dry_run:
        return

    run_id, started = make_run_id("E009"), utc_now_iso()
    raw_dir = REPO_ROOT / "data" / "raw" / "backfill" / run_id
    db = StateDB(REPO_ROOT / "data" / "state" / f"{run_id}.sqlite")
    mon_new = BlockMonitor(db, lambda: None, MonitorConfig(save_raw_dir=raw_dir))
    mon_local = BlockMonitor(db, lambda: None, MonitorConfig(save_raw_dir=None))  # already on disk
    downloaded, stopped, ingested = 0, None, []
    for h in heights:
        if h in local:
            bh, p = local[h]
            mon_local.ingest_block(h, bh, gzip.decompress(p.read_bytes()), f"local:{p.relative_to(REPO_ROOT).as_posix()}")
        else:
            if client.requests_made + 2 > a.max_requests:
                stopped = f"request cap {a.max_requests} reached before height {h}"
                break
            if (downloaded + MB_PER_BLOCK_WORST * 1024 * 1024) > a.max_mb * 1024 * 1024:
                stopped = f"download cap {a.max_mb} MB would be exceeded at height {h}"
                break
            bh = client.block_hash_at(h)
            raw = client.block_raw(bh)
            downloaded += len(raw)
            mon_new.ingest_block(h, bh, raw, f"esplora:{client.config.base_url}")
        ingested.append(h)
    print(f"[ingest] {len(ingested)} blocks {ingested[:1]}..{ingested[-1:]}; downloaded {downloaded / 1e6:.1f} MB; "
          f"requests {client.requests_made}; stopped={stopped}")

    cfg = SignalConfig()
    sanctions = load_sanctions()
    per_signal: dict[str, Counter] = defaultdict(Counter)
    alerts, all_sigs = [], []
    for h in ingested:
        sigs = [s.to_dict() for s in compute_signals(db, h, cfg)]
        scr = sanctions_screening(db, h, sanctions).to_dict()
        db.save_signal(scr, utc_now_iso())
        for s in sigs + [scr]:
            per_signal[s["name"]][s["status"]] += 1
            all_sigs.append({k: s[k] for k in ("signal_id", "height", "name", "status", "score", "threshold",
                                                "sample_size", "explanation")})
            if s["status"] in (ALERT, SCREENING_HIT):
                alerts.append(all_sigs[-1])
    rates = {}
    for name, c in per_signal.items():
        evaluable = sum(v for k, v in c.items() if k != INSUFFICIENT)
        fired = c.get(ALERT, 0) + c.get(SCREENING_HIT, 0)
        rates[name] = {"by_status": dict(c), "evaluable_blocks": evaluable, "fired": fired,
                       "rate": round(fired / evaluable, 4) if evaluable else None}
    summary = {"run_id": run_id, "plan": plan, "ingested": len(ingested),
               "range_ingested": [ingested[0], ingested[-1]] if ingested else None, "stopped": stopped,
               "downloaded_bytes": downloaded, "requests": client.requests_made,
               "thresholds": {k: v for k, v in asdict(cfg).items()} | {"sanctions_screening": "exact match (>=1 hit)"},
               "rates": rates, "alerts": alerts,
               "sanctions_list": None if sanctions is None else sanctions.source.get("run_id"),
               "note": "Rates are per evaluable block over a short window of consecutive blocks; not a population "
                       "estimate. Thresholds were not tuned."}
    out = REPO_ROOT / "results" / "raw" / "e009_backfill" / run_id
    files = [write_json(out / "summary.json", summary), write_json(out / "signals.json", all_sigs),
             write_json(out / "request_log.json", [r.to_dict() for r in client.request_log])]
    files += sorted(raw_dir.glob("*")) if raw_dir.exists() else []
    man = build_manifest(run_id=run_id, experiment="E009_backfill", started_at=started,
                         config={"blocks": a.blocks, "max_requests": a.max_requests, "max_mb": a.max_mb},
                         files=files, extra={"summary": {k: summary[k] for k in
                                                         ("plan", "ingested", "range_ingested", "stopped",
                                                          "downloaded_bytes", "requests", "rates")}})
    mp = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps(rates, indent=1))
    for s in alerts:
        print(f"[fired] {s['height']} {s['name']} {s['status']} score={s['score']} thr={s['threshold']}: "
              f"{s['explanation'][:160]}")
    print("manifest:", mp.relative_to(REPO_ROOT).as_posix())


if __name__ == "__main__":
    main()
