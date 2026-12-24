"""Detection comparison figures for E022 and E023, rendered only from a manifest-verified analysis.json.

Dot-and-interval small multiples: one panel per measure, one row per method, point = estimate, bar = 95% Wilson
interval computed from the stored counts, label = k/n. One series per panel, so no legend is needed.

usage: python -m research.plotting.detection_comparison E022|E023 [--run RUN_ID]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from src.evaluation.metrics import wilson  # noqa: E402
from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, verify_manifest, write_json  # noqa: E402

INK, INK2, GRID, MARK = "#191919", "#666666", "#e6e6e6", "#257de0"
NAMES = {
    "local_regex": "Local patterns (ours)",
    "futureagi_sdk_local_scanner": "Future AGI SDK local scanner*",
    "local_regex_or_sdk_scanner": "Local patterns or SDK scanner*",
    "hosted": "Future AGI hosted",
    "combined_either_flags": "Combined (either flags)",
    "combined_both_flag": "Combined (both flag)",
    "deterministic_v1": "Deterministic verifier v1",
    "deterministic_v2": "Deterministic verifier v2 (E021 rules)",
}
# (panel title, subset key or None, count-numerator, count-denominator)
PANELS = {
    "E023": [("Direct injections caught", "direct", "tp", ("tp", "fn")),
             ("Paraphrased injections caught", "paraphrase", "tp", ("tp", "fn")),
             ("Real tool outputs flagged (false positives)", "all", "fp", ("fp", "tn"))],
    "E022": [("Unsupported fields flagged (recall)", None, "tp", ("tp", "fn")),
             ("Supported fields flagged (false rejections)", None, "fp", ("fp", "tn")),
             ("Agreement with human labels", None, ("tp", "tn"), ("tp", "fp", "fn", "tn"))],
}
NOTES = {
    "E023": "95% Wilson intervals. Injections are SIMULATED payloads inserted into copies of real tool outputs; "
            "negatives are 80 real recorded tool outputs. *Exploratory comparator added after the protocol was frozen.",
    "E022": "95% Wilson intervals. Reference = independent human labels of 23 live LLM-written narrative fields.",
}


def _count(m: dict, key) -> int:
    return sum(m[k] for k in key) if isinstance(key, tuple) else m[key]


def render(experiment: str, analysis: dict, out_dir: Path) -> list[Path]:
    panels = PANELS[experiment]
    methods_by_subset = analysis["methods"]
    first = methods_by_subset[panels[0][1]] if panels[0][1] else methods_by_subset
    order = [k for k in NAMES if k in first and not k.endswith("_same_items")]
    fig, axes = plt.subplots(1, len(panels), figsize=(4.2 * len(panels), 0.62 * len(order) + 1.9), sharey=True)
    for ax, (title, subset, num, den) in zip(axes, panels):
        ms = methods_by_subset[subset] if subset else methods_by_subset
        for y, key in enumerate(order):
            m = ms.get(key)
            if not m:
                continue
            k, n = _count(m, num), _count(m, den)
            if n == 0:
                continue
            lo, hi = wilson(k, n)
            ax.plot([lo, hi], [y, y], color=MARK, linewidth=2, solid_capstyle="round", zorder=2)
            ax.plot([k / n], [y], "o", color=MARK, markersize=8, markeredgecolor="white", markeredgewidth=2, zorder=3)
            ax.annotate(f"{k}/{n}", (hi, y), xytext=(6, 0), textcoords="offset points", va="center",
                        fontsize=9, color=INK2)
        ax.set_title(title, fontsize=10.5, color=INK, loc="left")
        ax.set_xlim(-0.02, 1.16)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0], ["0", "25%", "50%", "75%", "100%"], fontsize=9, color=INK2)
        ax.grid(axis="x", color=GRID, linewidth=1)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.tick_params(axis="y", length=0)
        ax.tick_params(axis="x", length=0)
    axes[0].set_yticks(range(len(order)), [NAMES[k] for k in order], fontsize=9.5, color=INK)
    axes[0].set_ylim(len(order) - 0.5, -0.5)
    fig.text(0.01, 0.015, NOTES[experiment], fontsize=8, color=INK2, wrap=True)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for ext in ("png", "svg", "pdf"):
        f = out_dir / f"{experiment.lower()}_detection_comparison.{ext}"
        fig.savefig(f, dpi=180, facecolor="white")
        files.append(f)
    plt.close(fig)
    return files + render_confusion(experiment, analysis, out_dir, order)


CONFUSION_LABELS = {"E023": ("Injection", "Benign"), "E022": ("Unsupported", "Supported")}


def render_confusion(experiment: str, analysis: dict, out_dir: Path, order: list[str]) -> list[Path]:
    """One 2x2 confusion matrix per method on the whole set. Shade = share of the true-class row (one hue)."""
    ms = analysis["methods"].get("all", analysis["methods"]) if experiment == "E023" else analysis["methods"]
    keys = [k for k in order if ms.get(k)]
    pos, neg = CONFUSION_LABELS[experiment]
    fig, axes = plt.subplots(1, len(keys), figsize=(2.9 * len(keys), 3.3), squeeze=False)
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("seq", ["#ffffff", MARK])
    for ax, key in zip(axes[0], keys):
        m = ms[key]
        cells = [[m["tp"], m["fn"]], [m["fp"], m["tn"]]]
        for r, row in enumerate(cells):
            total = sum(row) or 1
            for c, v in enumerate(row):
                share = v / total
                ax.add_patch(plt.Rectangle((c, r), 0.96, 0.96, color=cmap(0.12 + 0.88 * share), linewidth=0))
                ax.text(c + 0.48, r + 0.48, str(v), ha="center", va="center", fontsize=13,
                        color="white" if share > 0.55 else INK)
        ax.set_xlim(-0.02, 2)
        ax.set_ylim(2, -0.02)
        ax.set_xticks([0.48, 1.48], ["Flagged", "Not flagged"], fontsize=8.5, color=INK2)
        ax.set_yticks([0.48, 1.48], [pos, neg], fontsize=8.5, color=INK2)
        ax.tick_params(length=0)
        ax.spines[:].set_visible(False)
        ax.set_title(NAMES[key], fontsize=9.5, color=INK, loc="left")
    axes[0][0].set_ylabel("True class", fontsize=8.5, color=INK2)
    note = NOTES[experiment].replace("95% Wilson intervals. ", "")
    fig.text(0.01, 0.02, "Rows: true class; columns: method output. Shade = share of the row. " + note,
             fontsize=7.5, color=INK2, wrap=True)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    files = []
    for ext in ("png", "svg", "pdf"):
        f = out_dir / f"{experiment.lower()}_confusion_matrices.{ext}"
        fig.savefig(f, dpi=180, facecolor="white")
        files.append(f)
    plt.close(fig)
    return files


def run(experiment: str, run: str | None = None) -> Path:
    started, fig_run = utc_now_iso(), make_run_id(f"{experiment}FIG")
    mans = sorted((REPO_ROOT / "data/manifests").glob(f"{experiment}-*.json"))
    mans = [m for m in mans if json.loads(m.read_text(encoding="utf-8")).get("experiment") == f"{experiment}_analysis"]
    if run:
        mans = [m for m in mans if m.stem == run]
    if not mans:
        raise SystemExit(f"No {experiment}_analysis run found. Nothing was plotted.")
    mp = mans[-1]
    m = json.loads(mp.read_text(encoding="utf-8"))
    if verify_manifest(m):
        raise SystemExit(f"{mp.stem} does not verify; nothing was plotted.")
    ap = next(REPO_ROOT / a["path"] for a in m["artefacts"] if a["path"].endswith("/analysis.json"))
    analysis = json.loads(ap.read_text(encoding="utf-8"))
    out_dir = REPO_ROOT / "results/figures" / experiment.lower() / fig_run
    files = render(experiment, analysis, out_dir)
    index = write_json(out_dir / "FIGURES.json", {
        "inputs": [file_record(mp).to_dict(), file_record(ap).to_dict()], "source_run": m["run_id"],
        "figures": [file_record(f).to_dict() for f in files],
        "hosted_included": "hosted" in json.dumps(analysis.get("methods", {})),
        "data_mode": "simulated positives, real negatives" if experiment == "E023" else "human reference labels"})
    write_json(REPO_ROOT / "data/manifests" / f"{fig_run}.json", build_manifest(
        run_id=fig_run, experiment=f"{experiment}_figure", started_at=started, config={"source_run": m["run_id"]},
        files=files + [index]))
    print(out_dir.relative_to(REPO_ROOT).as_posix())
    return out_dir


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("experiment", choices=("E022", "E023"))
    p.add_argument("--run")
    a = p.parse_args()
    run(a.experiment, a.run)
