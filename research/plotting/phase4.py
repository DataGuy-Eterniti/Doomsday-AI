"""Save operational calibration figures from verified results; never display them in the conversation."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, verify_manifest, write_json


def run():
    started, run_id = utc_now_iso(), make_run_id("P4FIG")
    mp = sorted((REPO_ROOT / "data/manifests").glob("E011-*.json"))[-1]
    m = json.loads(mp.read_text())
    if verify_manifest(m):
        raise RuntimeError("Calibration input integrity failed")
    p = next(REPO_ROOT / a["path"] for a in m["artefacts"] if a["path"].endswith("/summary.json"))
    data = json.loads(p.read_text())
    rows = [r for r in data["summaries"] if r["split"] == "all"]
    labels = ["Default", "Stricter", "Longer reference", "Two-signal queue"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
    axes[0].bar(labels, [100 * r["alert_rate"] for r in rows], color="#355b84")
    axes[0].set_ylabel("Blocks raising alerts (% of eligible blocks)")
    axes[0].set_title("Exploratory historical replay")
    axes[0].set_ylim(0, 35)
    for i, r in enumerate(rows):
        axes[0].text(i, 100 * r["alert_rate"] + 1, f"{r['alert_blocks']}/{r['evaluable_blocks']}", ha="center")
    axes[1].bar(labels, [r["projected_review_minutes_per_day"] for r in rows], color="#6b8b68")
    axes[1].axhline(360, color="#a94442", linestyle="--", label="Assumed daily analyst capacity")
    axes[1].set_ylabel("Projected review minutes per day")
    axes[1].set_title("Capacity scenario: 144 blocks/day, 15 min/case")
    axes[1].legend(fontsize=8)
    for ax in axes:
        ax.tick_params(axis="x", rotation=20)
        ax.spines[["top", "right"]].set_visible(False)
    fig.text(0.5, 0.01, "Alert rates are not false-positive rates. No labels, no production threshold selection; small correlated sample.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=(0, .06, 1, 1))
    directory = REPO_ROOT / "results/figures/phase4" / run_id
    directory.mkdir(parents=True)
    files = []
    for extension in ("png", "svg", "pdf"):
        out = directory / f"calibration_capacity.{extension}"
        fig.savefig(out, dpi=180)
        files.append(out)
    plt.close(fig)
    index = write_json(directory / "FIGURES.json", {"inputs": [file_record(mp).to_dict(), file_record(p).to_dict()],
        "figures": [file_record(f).to_dict() for f in files], "data_mode": "historical_replay", "capacity": "assumed scenario"})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(run_id=run_id,
        experiment="phase4_calibration_figure", started_at=started, config={"source_run": m["run_id"]}, files=files + [index]))
    print(directory.relative_to(REPO_ROOT))


if __name__ == "__main__":
    run()
