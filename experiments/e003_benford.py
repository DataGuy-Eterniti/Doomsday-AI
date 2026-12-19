"""E003 - Benford's Law forensics: controls, calibration, and real Bitcoin outputs.

Run (from repo root, after E002):
    .venv\\Scripts\\python.exe -m experiments.e003_benford [--manifest PATH]

Parts:
  1. Synthetic controls with known ground truth (seeded) - library sanity baseline.
  2. Calibration study: rejection rates of chi-square (p < alpha) and MAD
     "nonconformity" across sample sizes, under an exactly-Benford null and a
     near-Benford lognormal alternative (quantifies chi-square excess power).
  3. Real data: Bitcoin output values from a checksum-verified E002 snapshot -
     pooled, per block, per script type, a top-k repeated-amount sensitivity
     analysis, and the fee sample (expected to fail applicability on size).

This experiment does NOT claim Benford deviations indicate crime. Its purpose is
to establish the measurement instrument and its limits; incremental predictive
value is to be evaluated against labelled data in a later controlled ablation.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.forensics.benford import benford_test
from src.provenance import (
    REPO_ROOT,
    build_manifest,
    make_run_id,
    utc_now_iso,
    verify_manifest,
    write_bytes,
    write_json,
)

CONFIG = REPO_ROOT / "configs" / "e003_benford.yaml"


def _sample(spec: dict, n: int, rng: np.random.Generator) -> np.ndarray:
    if spec["kind"] == "log_uniform":
        return 10 ** rng.uniform(0, spec["decades"], n)
    if spec["kind"] == "lognormal":
        return rng.lognormal(0.0, spec["sigma"], n)
    raise ValueError(spec)


def synthetic_controls(n: int, rng: np.random.Generator) -> dict:
    base = 10 ** rng.uniform(0, 6, n)
    manipulated = base.copy()
    idx = rng.choice(n, int(0.15 * n), replace=False)
    manipulated[idx] = rng.uniform(45_000, 49_999, idx.size)  # threshold avoidance below 50k
    datasets = {
        "benford_log_uniform_6_decades": (base, "conform"),
        "lognormal_sigma_1.2": (rng.lognormal(0, 1.2, n), "conform"),
        "uniform_1_to_1000": (rng.uniform(1, 1000, n), "nonconform"),
        "normal_mean500_sd50": (rng.normal(500, 50, n), "not_applicable"),
        "benford_with_15pct_threshold_avoidance": (manipulated, "nonconform (first_two)"),
    }
    out = {}
    for name, (vals, expectation) in datasets.items():
        out[name] = {"design_expectation": expectation,
                     **{t: benford_test(vals, t).to_dict() for t in ("first", "first_two")}}
    return out


def calibration(cfg: dict, rng: np.random.Generator) -> tuple[dict, pd.DataFrame]:
    rows = []
    for dist, spec in cfg["distributions"].items():
        for n in cfg["sample_sizes"]:
            for rep in range(cfg["replicates"]):
                r = benford_test(_sample(spec, n, rng), "first", assess=False)
                rows.append({"distribution": dist, "n": n, "replicate": rep, "chi2": r.chi2,
                             "p_value": r.chi2_p_value, "mad": r.mad,
                             "mad_conformity": r.mad_conformity})
    df = pd.DataFrame(rows)
    results: dict = {}
    for (dist, n), g in df.groupby(["distribution", "n"]):
        results.setdefault(dist, {})[str(n)] = {
            "replicates": int(len(g)),
            "chi2_reject_rate": float((g["p_value"] < cfg["alpha"]).mean()),
            "mad_nonconformity_rate": float((g["mad_conformity"] == "nonconformity").mean()),
            "mad_not_close_or_acceptable_rate": float(
                (~g["mad_conformity"].isin(["close_conformity", "acceptable_conformity"])).mean()),
            "mad_mean": float(g["mad"].mean()),
            "mad_p95": float(g["mad"].quantile(0.95)),
        }
    return {"alpha": cfg["alpha"], "replicates": cfg["replicates"], "results": results}, df


def _latest_e002() -> Path:
    paths = sorted((REPO_ROOT / "data" / "manifests").glob("E002-*.json"))
    if not paths:
        raise SystemExit("No E002 manifest; run experiments.e002_bitcoin_snapshot first.")
    return paths[-1]


def _read_csv_gz(path: Path) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(gzip.decompress(path.read_bytes())))


def bitcoin_analysis(cfg: dict, manifest_path: Path) -> tuple[dict, dict, dict, dict, dict]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = verify_manifest(manifest)
    if problems:
        raise SystemExit(f"E002 evidence failed checksum verification: {problems}")
    if not manifest["summary"]["all_blocks_verified"]:
        raise SystemExit("E002 snapshot contains unverified blocks")
    arts = {Path(a["path"]).name: REPO_ROOT / a["path"] for a in manifest["artefacts"]}
    outputs = _read_csv_gz(arts["outputs.csv.gz"])
    fees = _read_csv_gz(arts["fees_sample.csv.gz"])
    tests = cfg["tests"]

    positive = outputs[outputs["value_sats"] > 0]
    top_k = Counter(positive["value_sats"]).most_common(cfg["exclude_top_k_repeated"])
    top_vals = [int(v) for v, _ in top_k]
    excl = positive[~positive["value_sats"].isin(top_vals)]

    analyses = {
        "all_outputs": outputs["value_sats"],  # zeros (OP_RETURN) excluded + counted by the test
        "non_coinbase_outputs": outputs.loc[~outputs["is_coinbase"], "value_sats"],
        "excluding_top10_repeated_values": excl["value_sats"],
    }
    bitcoin = {name: {t: benford_test(vals.tolist(), t).to_dict() for t in tests}
               for name, vals in analyses.items()}

    by_type = {}
    for st, g in positive.groupby("script_type"):
        if len(g) >= cfg["min_script_type_n"]:
            by_type[st] = {"first": benford_test(g["value_sats"].tolist(), "first").to_dict()}
    by_block = {str(h): {"first": benford_test(g["value_sats"].tolist(), "first").to_dict()}
                for h, g in outputs.groupby("block_height")}
    fee_vals = fees.loc[~fees["is_coinbase"], "fee_sats"].tolist()
    fee_res = {t: benford_test(fee_vals, t).to_dict() for t in ("first", "first_two")}

    script_counts = outputs["script_type"].value_counts().to_dict()
    meta = {
        "source_run": manifest["run_id"],
        "source_manifest": manifest_path.relative_to(REPO_ROOT).as_posix(),
        "heights": manifest["summary"]["heights"],
        "n_blocks": manifest["summary"]["n_blocks"],
        "n_outputs_total": int(len(outputs)),
        "n_zero_value_outputs": int((outputs["value_sats"] == 0).sum()),
        "script_type_counts": {k: int(v) for k, v in script_counts.items()},
        "top_repeated_values_excluded": [
            {"value_sats": int(v), "count": int(c), "share_of_positive": round(c / len(positive), 6)}
            for v, c in top_k],
    }
    return bitcoin, by_type, by_block, {"non_coinbase_fees_sample": fee_res}, meta


def run(manifest_path: Path | None = None) -> Path:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    run_id = make_run_id("E003")
    started = utc_now_iso()
    rng = np.random.default_rng(cfg["seed"])
    manifest_path = manifest_path or _latest_e002()

    print(f"[{run_id}] 1/3 synthetic controls")
    controls = synthetic_controls(cfg["controls"]["n"], rng)
    print(f"[{run_id}] 2/3 calibration ({len(cfg['calibration']['sample_sizes'])} sizes x "
          f"{cfg['calibration']['replicates']} reps x {len(cfg['calibration']['distributions'])} dists)")
    cal, cal_df = calibration(cfg["calibration"], rng)
    print(f"[{run_id}] 3/3 bitcoin outputs from {manifest_path.name}")
    bitcoin, by_type, by_block, fees, meta = bitcoin_analysis(cfg["bitcoin"], manifest_path)

    summary = {
        "run_id": run_id, "config": cfg, "controls": controls, "calibration": cal,
        "bitcoin_meta": meta, "bitcoin": bitcoin, "bitcoin_by_script_type": by_type,
        "bitcoin_by_block": by_block, "bitcoin_fees": fees,
    }
    proc = REPO_ROOT / "results" / "processed" / "e003_benford" / run_id
    raw = REPO_ROOT / "results" / "raw" / "e003_benford" / run_id
    sum_path = write_json(proc / "summary.json", summary)
    cal_path = write_bytes(raw / "calibration_replicates.csv",
                           cal_df.to_csv(index=False, lineterminator="\n").encode("utf-8"))

    from research.plotting.benford_figures import render_all

    figs = render_all(sum_path)
    manifest = build_manifest(run_id=run_id, experiment=cfg["experiment"], started_at=started,
                              config=cfg, files=[sum_path, cal_path, *figs],
                              extra={"source_e002_manifest": meta["source_manifest"]})
    man = write_json(REPO_ROOT / "data" / "manifests" / f"{run_id}.json", manifest)

    # Console digest
    print("\nControls (first digit MAD / conformity / applicability):")
    for k, v in controls.items():
        f = v["first"]
        print(f"  {k:42s} {f['mad']:.4f}  {f['mad_conformity']:22s} {f['applicability']['status']}"
              f"   | first_two: {v['first_two']['mad_conformity']}")
    print("\nCalibration (rejection rates):")
    for dist, res in cal["results"].items():
        for n, r in sorted(res.items(), key=lambda kv: int(kv[0])):
            print(f"  {dist:18s} n={int(n):6d}  chi2={r['chi2_reject_rate']:.3f}  "
                  f"MAD-nonconf={r['mad_nonconformity_rate']:.3f}  meanMAD={r['mad_mean']:.4f}")
    print("\nBitcoin:")
    for name, res in bitcoin.items():
        for t, r in res.items():
            print(f"  {name:34s} {t:9s} n={r['n']:6d} MAD={r['mad']:.5f} {r['mad_conformity']:22s}"
                  f" chi2 p={r['chi2_p_value']:.3g} applic={r['applicability']['status']}")
    for st, r in by_type.items():
        f = r["first"]
        print(f"  script {st:16s} n={f['n']:6d} MAD={f['mad']:.4f} {f['mad_conformity']}")
    for t, r in fees["non_coinbase_fees_sample"].items():
        print(f"  fees {t:9s} n={r['n']} MAD={r['mad']:.4f} applic={r['applicability']['status']}")
    print(f"\nmanifest: {man.relative_to(REPO_ROOT).as_posix()}")
    return man


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", type=Path, help="E002 manifest to analyse")
    run(ap.parse_args().manifest)


if __name__ == "__main__":
    main()
