"""E001 - Future AGI local evaluation of transaction-reference correctness.

Run (from repo root, after E002):
    .venv\\Scripts\\python.exe -m experiments.e001_futureagi_reference_eval [--manifest PATH]

Reproduces and extends the previously verified check ("exact match returns 1.0
for a correct transaction reference and 0.0 for an incorrect one") using real
txids taken from a cryptographically verified E002 snapshot, and characterises
the metric's behaviour on realistic failure modes of an investigation agent
(case changes, whitespace, truncation, single-character errors, byte-order
reversal, case-sensitive identifiers).

Scorers compared:
  A. Future AGI ``equals`` (agent-learning-kit 0.3.8, local engine, default config)
  B. Future AGI ``equals`` with ``case_sensitive=True``
  C. DOOMSDAYAI ``canonical_txid_match`` (validating, canonicalising)

All evaluations run with outbound network connections blocked, proving they
are local and incur no API cost.
"""

from __future__ import annotations

import argparse
import gzip
import io
import socket
from contextlib import contextmanager
from importlib import metadata
from pathlib import Path

import pandas as pd

from src.evaluation.reference_match import canonical_txid_match, futureagi_equals
from src.provenance import (
    REPO_ROOT,
    build_manifest,
    make_run_id,
    utc_now_iso,
    verify_manifest,
    write_json,
)

# Public, famous Base58 address (genesis coinbase output) used as a case-sensitive identifier.
BASE58_REF = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"


@contextmanager
def network_blocked():
    """Make any outbound socket connection raise, for the duration of the block."""
    original = socket.socket.connect, socket.socket.connect_ex, socket.create_connection
    attempts: list[object] = []

    def deny(*args, **kwargs):
        attempts.append(args[1:] if len(args) > 1 else args)
        raise OSError("network access blocked during local evaluation (E001)")

    socket.socket.connect = deny  # type: ignore[method-assign]
    socket.socket.connect_ex = deny  # type: ignore[method-assign]
    socket.create_connection = deny  # type: ignore[assignment]
    try:
        yield attempts
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.create_connection = original


def latest_e002_manifest() -> Path:
    paths = sorted((REPO_ROOT / "data" / "manifests").glob("E002-*.json"))
    if not paths:
        raise SystemExit("No E002 manifest found; run experiments.e002_bitcoin_snapshot first.")
    return paths[-1]


def load_verified_txids(manifest_path: Path) -> tuple[list[str], dict]:
    import json

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = verify_manifest(manifest)
    if problems:
        raise SystemExit(f"E002 evidence failed checksum verification: {problems}")
    if not manifest["summary"]["all_blocks_verified"]:
        raise SystemExit("E002 snapshot contains unverified blocks")
    tx_art = next(a for a in manifest["artefacts"] if a["path"].endswith("transactions.csv.gz"))
    raw = gzip.decompress((REPO_ROOT / tx_art["path"]).read_bytes())
    df = pd.read_csv(io.BytesIO(raw))
    return df["txid"].tolist(), manifest


def build_cases(txids: list[str]) -> list[dict]:
    truth = txids[1]  # first non-coinbase transaction of the first sampled block
    other = txids[2]
    flipped = truth[:-1] + ("0" if truth[-1] != "0" else "1")
    byte_reversed = bytes.fromhex(truth)[::-1].hex()
    return [
        {"case": "correct_reference", "output": truth, "expected": truth,
         "semantically_correct": True},
        {"case": "incorrect_reference_other_real_tx", "output": other, "expected": truth,
         "semantically_correct": False},
        {"case": "uppercase_hex", "output": truth.upper(), "expected": truth,
         "semantically_correct": True},
        {"case": "whitespace_padded", "output": f"  {truth}\n", "expected": truth,
         "semantically_correct": True},
        {"case": "truncated_63_chars", "output": truth[:63], "expected": truth,
         "semantically_correct": False},
        {"case": "single_char_error", "output": flipped, "expected": truth,
         "semantically_correct": False},
        {"case": "byte_order_reversed", "output": byte_reversed, "expected": truth,
         "semantically_correct": False},
        {"case": "empty_output", "output": "", "expected": truth,
         "semantically_correct": False},
        {"case": "base58_case_changed", "output": BASE58_REF.lower(), "expected": BASE58_REF,
         "semantically_correct": False, "note": "Base58 is case-sensitive; not a txid"},
        {"case": "base58_exact", "output": BASE58_REF, "expected": BASE58_REF,
         "semantically_correct": True, "note": "Base58 is case-sensitive; not a txid"},
    ]


def run(manifest_path: Path | None = None) -> Path:
    run_id = make_run_id("E001")
    started = utc_now_iso()
    manifest_path = manifest_path or latest_e002_manifest()
    txids, e002 = load_verified_txids(manifest_path)
    cases = build_cases(txids)
    is_txid_case = lambda c: not c["case"].startswith("base58")  # noqa: E731

    rows = []
    with network_blocked() as attempts:
        for c in cases:
            a = futureagi_equals(c["output"], c["expected"])
            b = futureagi_equals(c["output"], c["expected"], case_sensitive=True)
            res = {"case": c["case"], "output": c["output"], "expected": c["expected"],
                   "semantically_correct": c["semantically_correct"], "note": c.get("note"),
                   "futureagi_equals_default": a.to_dict(),
                   "futureagi_equals_case_sensitive": b.to_dict()}
            if is_txid_case(c):
                res["canonical_txid_match"] = canonical_txid_match(c["output"], c["expected"]).to_dict()
            rows.append(res)

    def accuracy(key: str, subset) -> dict:
        scored = [r for r in subset if key in r and r[key]["score"] is not None]
        correct = sum((r[key]["score"] == 1.0) == r["semantically_correct"] for r in scored)
        return {"n": len(scored), "agree_with_ground_truth": correct,
                "accuracy": round(correct / len(scored), 4) if scored else None,
                "disagreements": [r["case"] for r in scored
                                  if (r[key]["score"] == 1.0) != r["semantically_correct"]]}

    txid_rows = [r for r in rows if not r["case"].startswith("base58")]
    summary = {
        "run_id": run_id,
        "agent_learning_kit_version": metadata.version("agent-learning-kit"),
        "engine": "local (fi.evals.evaluate, metric 'equals')",
        "network_connection_attempts_during_eval": len(attempts),
        "source_evidence": e002["run_id"],
        "baseline_replication": {
            "correct_reference_score": rows[0]["futureagi_equals_default"]["score"],
            "incorrect_reference_score": rows[1]["futureagi_equals_default"]["score"],
            "replicates_prior_verification": (rows[0]["futureagi_equals_default"]["score"] == 1.0
                                              and rows[1]["futureagi_equals_default"]["score"] == 0.0),
        },
        "txid_cases": {
            "futureagi_equals_default": accuracy("futureagi_equals_default", txid_rows),
            "futureagi_equals_case_sensitive": accuracy("futureagi_equals_case_sensitive", txid_rows),
            "canonical_txid_match": accuracy("canonical_txid_match", txid_rows),
        },
        "base58_cases": {
            "futureagi_equals_default": accuracy("futureagi_equals_default",
                                                 [r for r in rows if r["case"].startswith("base58")]),
            "futureagi_equals_case_sensitive": accuracy("futureagi_equals_case_sensitive",
                                                        [r for r in rows if r["case"].startswith("base58")]),
        },
        "cost_usd": 0.0,
    }

    out_raw = REPO_ROOT / "results" / "raw" / "e001_futureagi_reference_eval" / run_id
    out_proc = REPO_ROOT / "results" / "processed" / "e001_futureagi_reference_eval"
    p1 = write_json(out_raw / "case_results.json", rows)
    p2 = write_json(out_proc / f"{run_id}_summary.json", summary)
    manifest = build_manifest(
        run_id=run_id, experiment="E001_futureagi_reference_eval", started_at=started,
        config={"cases": [c["case"] for c in cases],
                "e002_manifest": manifest_path.relative_to(REPO_ROOT).as_posix()},
        files=[p1, p2], extra={"summary": summary},
    )
    man = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", manifest)

    print(f"[{run_id}] Future AGI agent-learning-kit {summary['agent_learning_kit_version']}")
    print(f"{'case':38s} {'truth':>5s} {'FAGI':>5s} {'FAGI-cs':>7s} {'canon':>5s}")
    for r in rows:
        canon = r.get("canonical_txid_match", {}).get("score", "-")
        print(f"{r['case']:38s} {str(r['semantically_correct'])[0]:>5s} "
              f"{r['futureagi_equals_default']['score']!s:>5s} "
              f"{r['futureagi_equals_case_sensitive']['score']!s:>7s} {canon!s:>5s}")
    import json

    print(json.dumps({k: summary[k] for k in ("baseline_replication", "txid_cases",
                                              "base58_cases", "network_connection_attempts_during_eval")},
                     indent=2))
    print(f"manifest: {man.relative_to(REPO_ROOT).as_posix()}")
    return man


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", type=Path, help="E002 manifest to draw verified txids from")
    run(ap.parse_args().manifest)


if __name__ == "__main__":
    main()
