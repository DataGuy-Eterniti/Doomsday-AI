"""E008 - A REAL sanctions screening case, end to end, on a historical Bitcoin transaction.

Run: .venv\\Scripts\\python.exe -m experiments.e008_sanctions_case [--max-candidates 12] [--address ADDR]

Steps (all bounded, read-only):
 1. Load the newest checksum-verified OFAC SDN XBT extract (E007).
 2. Pick a listed address deterministically: the first, in sorted order, whose on-chain history is small
    (1..max_history confirmed txs). At most --max-candidates address lookups. --address overrides the choice.
 3. From its recent confirmed transactions, take the newest one in which the listed address RECEIVES an output.
 4. Fetch that transaction's block (raw), verify it (hash, Merkle root, PoW) and ingest it into a fresh state DB.
 5. Screen every block output, plus the inputs of the 25-transaction page that contains the transaction.
 6. The sanctions_screening signal -> investigation agent -> claim verification -> PENDING case for a human.
A hit is a screening hit for analyst review, never a determination of wrongdoing.
"""

from __future__ import annotations

import argparse
import json

from src.connectors.bitcoin import EsploraClient, EsploraConfig
from src.detection.screening import SCREENING_HIT, TXS_PER_PAGE, sanctions_screening, screen_block_inputs
from src.monitoring.monitor import BlockMonitor, MonitorConfig
from src.observability.tracing import init_tracing
from src.pipeline import investigate_and_open, latest_sanctions_extract, load_sanctions, make_investigator
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_bytes, utc_now_iso, write_json
from src.state import StateDB


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-candidates", type=int, default=12)
    ap.add_argument("--max-history", type=int, default=500)
    ap.add_argument("--address", default=None)
    ap.add_argument("--evidence-budget", type=int, default=20)
    a = ap.parse_args()

    run_id, started = make_run_id("E008"), utc_now_iso()
    out_dir = REPO_ROOT / "results" / "raw" / "e008_sanctions_case" / run_id
    raw_dir = REPO_ROOT / "data" / "raw" / "e008" / run_id
    extract = latest_sanctions_extract()
    sanctions = load_sanctions()
    if sanctions is None:
        raise SystemExit("no verified sanctions extract (run experiments.e007_ofac_sanctions)")
    client = EsploraClient(EsploraConfig(max_requests=a.max_candidates + 6, min_interval_s=0.5))

    # 2. deterministic address choice
    candidates = [a.address] if a.address else sorted(sanctions.entries)
    chosen, looked = None, []
    for addr in candidates[: a.max_candidates]:
        stats = client.address(addr)["chain_stats"]
        looked.append({"address": addr, "tx_count": stats["tx_count"], "funded_txo_count": stats["funded_txo_count"]})
        if 1 <= stats["tx_count"] <= a.max_history and stats["funded_txo_count"] >= 1:
            chosen = addr
            break
    if chosen is None:
        raise SystemExit(f"no candidate with a small history among {len(looked)} looked up: {looked}")

    # 3. newest confirmed tx in which the address receives an output
    txs = [t for t in client.address_txs(chosen) if t.get("status", {}).get("confirmed")]
    tx = next((t for t in txs if any(o.get("scriptpubkey_address") == chosen for o in t["vout"])), None)
    if tx is None:
        raise SystemExit(f"{chosen}: no confirmed receiving tx among the newest {len(txs)}")
    height, bh = tx["status"]["block_height"], tx["status"]["block_hash"]

    # 4. verified ingestion of that historical block
    db_path = REPO_ROOT / "data" / "state" / f"{run_id}.sqlite"
    db = StateDB(db_path)
    raw = client.block_raw(bh)
    mon = BlockMonitor(db, lambda: None, MonitorConfig(save_raw_dir=raw_dir))
    mon.ingest_block(height, bh, raw, f"esplora:{client.config.base_url}")

    # 5. output screening (whole block) + input screening (the page containing the tx)
    txids = client.block_txids(bh)
    idx = txids.index(tx["txid"])
    page = idx - idx % TXS_PER_PAGE
    in_pairs, n_in = screen_block_inputs(client, bh, [page])
    sig = sanctions_screening(db, height, sanctions, in_pairs, n_in).to_dict()
    db.save_signal(sig, utc_now_iso())
    print(f"[screen] block {height} {bh[:16]}... status={sig['status']} hits={sig['evidence']['hit_count']} "
          f"(output addrs {sig['evidence']['coverage']['outputs_with_address']}, input txs {n_in})")

    # 6. agent -> verifier -> pending case (REAL case: opened only because the signal is a SCREENING_HIT)
    ev_clients: list = []
    settings, inv = make_investigator(db, a.evidence_budget, ev_clients, sanctions)
    tracer = init_tracing(settings)
    files = []
    cases = []
    if sig["status"] == SCREENING_HIT:
        row, fs = investigate_and_open(db, inv, sig, tracer, out_dir)
        cases.append(row)
        files += fs
        print(fs[-1].read_text(encoding="utf-8"))
    flushed = tracer.flush()

    from src.compliance.cases import CaseStore
    summary = {
        "run_id": run_id, "sanctions_extract": extract.relative_to(REPO_ROOT).as_posix(),
        "sanctions_list": {k: sanctions.source.get(k) for k in ("run_id", "raw_sha256", "retrieved_at_utc")}
        | {"publish_date": sanctions.source.get("publish_info", {}).get("Publish_Date")},
        "selection": {"rule": f"first sorted listed address with 1..{a.max_history} txs and >=1 funded output",
                      "override": a.address, "looked_up": looked, "chosen": chosen},
        "transaction": {"txid": tx["txid"], "block_height": height, "block_hash": bh, "tx_index_in_block": idx},
        "block": {"raw_sha256": sha256_bytes(raw), "raw_bytes": len(raw), "verified": True},
        "signal": {k: sig[k] for k in ("signal_id", "status", "score", "sample_size", "explanation")},
        "cases": cases, "settings": settings.public_summary(), "tracing": {**tracer.status(), "flush_result": flushed},
        "requests": {"selection_and_block": client.requests_made, "agent_evidence": sum(c.requests_made for c in ev_clients)},
        "db_path": db_path.relative_to(REPO_ROOT).as_posix(),
    }
    files += [write_json(out_dir / "summary.json", summary), write_json(out_dir / "signal.json", sig),
              write_json(out_dir / "trace.json", tracer.export()),
              write_json(out_dir / "audit_log.json", CaseStore(db).audit()),
              write_json(out_dir / "request_log.json",
                         {"selection_and_block": [r.to_dict() for r in client.request_log],
                          "agent_evidence": [r.to_dict() for c in ev_clients for r in c.request_log]})]
    files += sorted(raw_dir.glob("*"))
    man = build_manifest(run_id=run_id, experiment="E008_sanctions_case", started_at=started,
                         config={"max_candidates": a.max_candidates, "max_history": a.max_history,
                                 "address_override": a.address, "evidence_budget": a.evidence_budget,
                                 "sanctions_extract_sha256": sha256_bytes(extract.read_bytes())},
                         files=files, extra={"summary": {k: summary[k] for k in
                                                         ("selection", "transaction", "signal", "cases", "requests")}})
    mp = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", man)
    print(json.dumps({"cases": cases, "requests": summary["requests"]}, indent=1))
    print("manifest:", mp.relative_to(REPO_ROOT).as_posix(), "| state db:", summary["db_path"])


if __name__ == "__main__":
    main()
