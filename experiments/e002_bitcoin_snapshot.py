"""E002 - Retrieve a verified snapshot of real Bitcoin blocks.

Run (from repo root):
    .venv\\Scripts\\python.exe -m experiments.e002_bitcoin_snapshot [--heights 980780,980781]

For each sampled block:
  1. resolve height -> hash, fetch block metadata and best-chain status;
  2. fetch the raw consensus-serialised block and verify it locally
     (header hash == requested hash, Merkle root, proof-of-work);
  3. cross-check every parsed txid against the API's /txids list;
  4. fetch a bounded number of enriched pages (fees, prevouts) and cross-check
     their output values against the locally parsed block.

Artefacts:
  data/raw/bitcoin/<run>/...            raw blocks (gzip, deterministic) + API JSON (git-ignored)
  data/processed/bitcoin/<run>/...      tidy CSVs: transactions, outputs, fees (git-ignored)
  results/raw/e002_bitcoin_snapshot/<run>/  request log, verification, cross-checks (tracked)
  data/provenance/<run>.json            dataset lineage record (tracked)
  data/manifests/<run>.json             SHA-256 + size of every artefact above (tracked)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

from src.connectors.bitcoin import (
    ESPLORA_API_DOCS,
    TXS_PAGE_SIZE,
    EsploraClient,
    EsploraConfig,
)
from src.connectors.bitcoin_raw import parse_and_verify_block
from src.provenance import (
    REPO_ROOT,
    build_manifest,
    gzip_deterministic,
    make_run_id,
    sha256_bytes,
    utc_now_iso,
    write_bytes,
    write_json,
)

CONFIG = REPO_ROOT / "configs" / "e002_bitcoin_snapshot.yaml"


def run(heights: list[int] | None = None) -> Path:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    run_id = make_run_id("E002")
    started = utc_now_iso()
    api = cfg["api"]
    client = EsploraClient(EsploraConfig(
        base_url=api["base_url"], max_requests=api["max_requests"], timeout_s=api["timeout_s"],
        min_interval_s=api["min_interval_s"], max_retries=api["max_retries"],
        max_response_bytes=api["max_response_bytes"],
    ))

    raw_dir = REPO_ROOT / "data" / "raw" / "bitcoin" / run_id
    proc_dir = REPO_ROOT / "data" / "processed" / "bitcoin" / run_id
    res_dir = REPO_ROOT / "results" / "raw" / "e002_bitcoin_snapshot" / run_id
    artefacts: list[Path] = []

    tip = client.tip_height()
    heights = heights or cfg["blocks"]["heights"]
    if not heights:
        newest = tip - cfg["blocks"]["min_confirmations"] + 1
        heights = list(range(newest - cfg["blocks"]["n_blocks"] + 1, newest + 1))
    print(f"[{run_id}] tip={tip}; sampling heights {heights[0]}..{heights[-1]}")

    tx_rows, out_rows, fee_rows = [], [], []
    block_records, crosschecks = [], []
    for height in heights:
        bh = client.block_hash_at(height)
        meta = client.block(bh)
        status = client.block_status(bh)
        raw = client.block_raw(bh)
        block, verification = parse_and_verify_block(raw, bh)
        api_txids = client.block_txids(bh)
        parsed_txids = [t.txid for t in block.txs]

        raw_path = write_bytes(raw_dir / f"block_{height}_{bh}.raw.gz", gzip_deterministic(raw))
        meta_path = write_json(raw_dir / f"block_{height}_{bh}.meta.json",
                               {"block": meta, "status": status})
        artefacts += [raw_path, meta_path]

        # Enriched pages (fees / prevouts) - bounded.
        parsed_by_txid = {t.txid: t for t in block.txs}
        value_mismatches = 0
        enriched_n = 0
        for page in range(cfg["enriched_pages_per_block"]):
            start = page * TXS_PAGE_SIZE
            if start >= len(block.txs):
                break
            txs = client.block_txs(bh, start)
            pth = write_json(raw_dir / f"block_{height}_txs_{start:05d}.json", txs)
            artefacts.append(pth)
            for t in txs:
                enriched_n += 1
                ptx = parsed_by_txid.get(t["txid"])
                api_vals = [o["value"] for o in t["vout"]]
                if ptx is None or [o.value_sats for o in ptx.outputs] != api_vals:
                    value_mismatches += 1
                is_cb = bool(t["vin"][0].get("is_coinbase"))
                fee_rows.append({
                    "block_height": height, "txid": t["txid"], "is_coinbase": is_cb,
                    "fee_sats": t.get("fee"), "vsize": -(-t["weight"] // 4),
                    "feerate_sat_vb": (t.get("fee") or 0) / -(-t["weight"] // 4),
                    "n_inputs": len(t["vin"]), "n_outputs": len(t["vout"]),
                    "input_value_sats": None if is_cb else sum(v["prevout"]["value"] for v in t["vin"]),
                })

        meta_checks = {
            "tx_count": meta.get("tx_count") == len(block.txs),
            "merkle_root": meta.get("merkle_root") == block.merkle_root,
            "timestamp": meta.get("timestamp") == block.timestamp,
            "height": meta.get("height") == height,
            "in_best_chain": bool(status.get("in_best_chain")),
        }
        cc = {
            "height": height, "block_hash": bh,
            "cryptographic_verification": verification.to_dict(),
            "api_txids_identical_order": api_txids == parsed_txids,
            "api_metadata_agrees": meta_checks,
            "enriched_txs_checked": enriched_n,
            "enriched_output_value_mismatches": value_mismatches,
        }
        cc["all_ok"] = (verification.ok and cc["api_txids_identical_order"]
                        and all(meta_checks.values()) and value_mismatches == 0)
        crosschecks.append(cc)
        block_records.append({
            **block.summary(), "height": height, "raw_sha256": sha256_bytes(raw),
            "raw_bytes": len(raw), "raw_file": raw_path.relative_to(REPO_ROOT).as_posix(),
            "verified": cc["all_ok"],
        })
        print(f"  height {height}: {len(block.txs)} txs, {len(raw):,} bytes, "
              f"verified={cc['all_ok']}")

        for i, t in enumerate(block.txs):
            tx_rows.append({
                "block_height": height, "block_hash": bh, "block_time": block.timestamp,
                "tx_index": i, "txid": t.txid, "is_coinbase": t.is_coinbase,
                "is_segwit": t.is_segwit, "n_inputs": t.n_inputs, "n_outputs": len(t.outputs),
                "total_output_sats": t.total_output_sats, "size": t.size, "weight": t.weight,
            })
            for vout, o in enumerate(t.outputs):
                out_rows.append({
                    "block_height": height, "tx_index": i, "txid": t.txid, "vout": vout,
                    "value_sats": o.value_sats, "script_type": o.script_type,
                    "is_coinbase": t.is_coinbase,
                })

    proc_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in (("transactions", tx_rows), ("outputs", out_rows), ("fees_sample", fee_rows)):
        p = proc_dir / f"{name}.csv.gz"
        csv_bytes = pd.DataFrame(rows).to_csv(index=False, lineterminator="\n").encode("utf-8")
        write_bytes(p, gzip_deterministic(csv_bytes))
        artefacts.append(p)

    log_path = write_json(res_dir / "request_log.json",
                          [r.to_dict() for r in client.request_log])
    cc_path = write_json(res_dir / "verification.json", {
        "run_id": run_id, "tip_height_at_retrieval": tip, "blocks": crosschecks,
        "all_blocks_verified": all(c["all_ok"] for c in crosschecks),
    })
    summary = {
        "run_id": run_id, "tip_height_at_retrieval": tip, "heights": heights,
        "n_blocks": len(heights), "n_transactions": len(tx_rows), "n_outputs": len(out_rows),
        "n_fee_sample": len(fee_rows), "requests_made": client.requests_made,
        "bytes_downloaded": sum(r.bytes for r in client.request_log),
        "all_blocks_verified": all(c["all_ok"] for c in crosschecks),
    }
    sum_path = write_json(res_dir / "summary.json", summary)
    artefacts += [log_path, cc_path, sum_path]

    prov_path = write_json(REPO_ROOT / "data" / "provenance" / f"{run_id}.json", {
        "dataset": "Bitcoin mainnet block snapshot",
        "run_id": run_id,
        "source": api["base_url"],
        "api_documentation": ESPLORA_API_DOCS,
        "endpoints": ["/blocks/tip/height", "/block-height/:height", "/block/:hash",
                      "/block/:hash/status", "/block/:hash/raw", "/block/:hash/txids",
                      "/block/:hash/txs/:start_index"],
        "access": "public, unauthenticated, read-only HTTP GET",
        "terms_note": ("Bitcoin blockchain data is public. Esplora is open-source (MIT); "
                       "blockstream.info public API used under fair-use rate limits."),
        "retrieved_started_utc": started,
        "tip_height_at_retrieval": tip,
        "blocks": [{"height": b["height"], "hash": b["block_hash"], "raw_sha256": b["raw_sha256"],
                    "verified": b["verified"]} for b in block_records],
        "reproduction": ("Blocks are content-addressed and immutable once deeply confirmed: "
                         "re-run with --heights "
                         + ",".join(map(str, heights))
                         + " and compare raw_sha256."),
        "personal_data": ("Pseudonymous public ledger data only (txids, amounts, script "
                          "types). No addresses or off-chain identities are stored."),
    })
    artefacts.append(prov_path)

    manifest = build_manifest(run_id=run_id, experiment=cfg["experiment"], started_at=started,
                              config={**cfg, "resolved_heights": heights}, files=artefacts,
                              extra={"summary": summary, "blocks": block_records})
    man_path = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", manifest)
    print(json.dumps(summary, indent=2))
    print(f"manifest: {man_path.relative_to(REPO_ROOT).as_posix()}")
    if not summary["all_blocks_verified"]:
        print("ERROR: one or more blocks failed verification", file=sys.stderr)
        sys.exit(2)
    return man_path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--heights", help="comma-separated block heights to reproduce exactly")
    args = ap.parse_args()
    run([int(h) for h in args.heights.split(",")] if args.heights else None)


if __name__ == "__main__":
    main()
