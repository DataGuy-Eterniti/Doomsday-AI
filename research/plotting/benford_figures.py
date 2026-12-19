"""Scientific figures for E003, rendered from the *saved* results JSON only.

Figures never use in-memory data: they are regenerated from
``results/processed/e003_benford/<run>/summary.json`` so every plotted number is
traceable to checksummed evidence. Each figure is written as PNG (300 dpi),
SVG and PDF with deterministic metadata.

Style: validated categorical slots (blue #257de0, orange #f47230) on a white
surface; text uses neutral inks; recessive grid; one y-axis per panel.

Usage:  .venv\\Scripts\\python.exe -m research.plotting.benford_figures <summary.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from src.forensics.benford import MAD_THRESHOLDS  # noqa: E402
from src.provenance import REPO_ROOT, file_record, utc_now_iso, write_json  # noqa: E402

FIG_DIR = REPO_ROOT / "results" / "figures"
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
CONFORMITY_LABEL = {
    "close_conformity": "close conformity",
    "acceptable_conformity": "acceptable conformity",
    "marginally_acceptable": "marginally acceptable",
    "nonconformity": "nonconformity",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.edgecolor": INK2,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "axes.titlesize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "legend.frameon": False,
    "svg.hashsalt": "doomsdayai-e003",
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
})


def _save(fig, name: str) -> list[Path]:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    for ext, kw in (("png", {"dpi": 300}), ("svg", {"metadata": {"Date": None}}),
                    ("pdf", {"metadata": {"CreationDate": None, "ModDate": None}})):
        p = FIG_DIR / f"{name}.{ext}"
        fig.savefig(p, bbox_inches="tight", facecolor="white", **kw)
        paths.append(p)
    plt.close(fig)
    return paths


def _digit_panel(ax, res: dict, title: str, *, show_legend: bool) -> None:
    digits = np.array(res["digits"])
    obs, exp = np.array(res["observed_proportions"]), np.array(res["expected_proportions"])
    wide = digits.size > 10
    ax.bar(digits, obs, width=0.8, color=BLUE, edgecolor="white", linewidth=0.8 if not wide else 0.3,
           label="Observed", zorder=2)
    ax.plot(digits, exp, color=INK, lw=1.3, marker=None if wide else "o",
            ms=4.5, mec="white", mew=0.8, label="Benford expected", zorder=3)
    ax.set_title(title, loc="left", fontweight="bold")
    ax.text(0.99, 0.97,
            f"n = {res['n']:,}\nMAD = {res['mad']:.4f} ({CONFORMITY_LABEL[res['mad_conformity']]})\n"
            f"χ² = {res['chi2']:,.0f}, df = {res['chi2_df']}",
            transform=ax.transAxes, ha="right", va="top", color=INK2, fontsize=8)
    ax.set_xlabel({"first": "First digit", "second": "Second digit",
                   "first_two": "First two digits"}[res["test"]])
    ax.set_ylabel("Proportion of values")
    if not wide:
        ax.set_xticks(digits)
    else:
        ax.set_xticks(np.arange(10, 100, 10))
        ax.set_xlim(9, 100)
    if show_legend:
        ax.legend(loc="center right", fontsize=8)


def fig_btc_first_digit(s: dict) -> list[Path]:
    a = s["bitcoin"]["all_outputs"]["first"]
    b = s["bitcoin"]["excluding_top10_repeated_values"]["first"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    _digit_panel(axes[0], a, "A  All positive output values (sats)", show_legend=True)
    _digit_panel(axes[1], b, "B  Excluding the 10 most frequent exact amounts", show_legend=False)
    axes[1].set_ylabel("")
    fig.suptitle(
        f"Bitcoin output values vs Benford's Law - {s['bitcoin_meta']['n_blocks']} verified "
        f"mainnet blocks ({s['bitcoin_meta']['heights'][0]}-{s['bitcoin_meta']['heights'][-1]})",
        x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.text(0.01, -0.04, "Deviation is an anomaly indicator, not evidence of fraud. "
             f"Source: E003 run {s['run_id']} on E002 snapshot {s['bitcoin_meta']['source_run']}.",
             fontsize=7.5, color=INK2)
    fig.tight_layout()
    return _save(fig, "fig_e003_btc_first_digit")


def fig_btc_first_two(s: dict) -> list[Path]:
    res = s["bitcoin"]["all_outputs"]["first_two"]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    _digit_panel(ax, res, "First-two-digits test, all positive output values", show_legend=True)
    top = sorted(zip(res["digits"], np.array(res["observed_proportions"]) -
                     np.array(res["expected_proportions"])), key=lambda t: -t[1])[:3]
    for d, dev in top:
        ax.annotate(f"{d}", (d, res["observed_proportions"][d - 10]), xytext=(0, 3),
                    textcoords="offset points", ha="center", fontsize=7.5, color=INK)
    fig.text(0.01, -0.04, "Labels mark the three largest positive excesses. "
             f"Source: E003 run {s['run_id']}.", fontsize=7.5, color=INK2)
    fig.tight_layout()
    return _save(fig, "fig_e003_btc_first_two_digits")


def fig_calibration(s: dict) -> list[Path]:
    cal = s["calibration"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    titles = {"benford_exact": "A  Exactly Benford data (null true)",
              "lognormal_sigma1": "B  Near-Benford lognormal (ln σ = 1.0)"}
    for ax, (dist, title) in zip(axes, titles.items()):
        ns = sorted(int(n) for n in cal["results"][dist])
        chi = [cal["results"][dist][str(n)]["chi2_reject_rate"] for n in ns]
        mad = [cal["results"][dist][str(n)]["mad_nonconformity_rate"] for n in ns]
        ax.axhline(0.05, color=INK2, lw=0.8, ls=(0, (3, 3)), zorder=1)
        ax.plot(ns, chi, color=BLUE, lw=2, marker="o", ms=5, mec="white", mew=1, zorder=3)
        ax.plot(ns, mad, color=ORANGE, lw=2, marker="s", ms=5, mec="white", mew=1, zorder=3)
        # Direct end labels, nudged apart when the two lines finish close together.
        mad_y = mad[-1] + 0.02
        chi_y = chi[-1] if abs(chi[-1] - mad_y) >= 0.12 else mad_y + 0.12
        ax.text(ns[-1] * 1.15, chi_y, "χ² p < 0.05", color=INK, va="center", fontsize=8)
        ax.text(ns[-1] * 1.15, mad_y, "MAD nonconf.", color=INK, va="center", fontsize=8)
        ax.set_xscale("log")
        ax.set_xlim(ns[0] * 0.8, ns[-1] * 4.5)
        ax.set_ylim(-0.03, 1.05)
        ax.set_title(title, loc="left", fontweight="bold")
        ax.set_xlabel("Sample size n (log scale)")
    axes[0].set_ylabel(f"Rejection rate ({cal['replicates']} replicates per n)")
    fig.suptitle("First-digit test calibration: chi-square vs MAD across sample sizes",
                 x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.text(0.01, -0.04, "Dashed line: nominal α = 0.05. "
             "Synthetic controls with fixed seeds (simulated data). "
             f"Source: E003 run {s['run_id']}.", fontsize=7.5, color=INK2)
    fig.tight_layout()
    return _save(fig, "fig_e003_calibration_chi2_vs_mad")


def fig_script_types(s: dict) -> list[Path]:
    rows = [(k, v["first"]) for k, v in s["bitcoin_by_script_type"].items() if "first" in v]
    rows.sort(key=lambda kv: kv[1]["mad"])
    names = [k for k, _ in rows]
    mads = [r["mad"] for _, r in rows]
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(rows) + 1.6))
    y = np.arange(len(rows))
    ax.barh(y, mads, height=0.6, color=BLUE, edgecolor="white", zorder=2)
    close_t, accept_t, marginal_t = MAD_THRESHOLDS["first"]
    ax.axvspan(0, marginal_t, color="#f2f2f2", zorder=0, lw=0)
    ax.axvline(marginal_t, color=INK2, lw=0.8, ls=(0, (3, 3)), zorder=1)
    ax.text(marginal_t, len(rows) - 0.4, f" nonconformity > {marginal_t}", color=INK2,
            fontsize=7.5, va="bottom")
    for yi, (_, r) in zip(y, rows):
        status = r["applicability"]["status"].replace("_", " ")
        ax.annotate(f"{r['mad']:.3f}  (n = {r['n']:,}; {status})",
                    (max(r["mad"], marginal_t), yi), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=7.5, color=INK, zorder=4,
                    bbox={"boxstyle": "square,pad=0.15", "fc": "white", "ec": "none"})
    ax.set_yticks(y, names)
    ax.set_xlabel("First-digit MAD (higher = further from Benford)")
    ax.set_xlim(0, max(mads) * 1.6)
    ax.grid(axis="y", visible=False)
    ax.set_title("First-digit MAD by output script type (verified Bitcoin blocks)", loc="left",
                 fontweight="bold", pad=18)
    fig.text(0.01, -0.02, f"Shaded: Nigrini (2012) conforming range (close ≤ {close_t}, "
             f"acceptable ≤ {accept_t}, marginal ≤ {marginal_t}). "
             f"Source: E003 run {s['run_id']}.", fontsize=7.5, color=INK2)
    fig.tight_layout()
    return _save(fig, "fig_e003_btc_mad_by_script_type")


def render_all(summary_path: Path) -> list[Path]:
    s = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    paths: list[Path] = []
    for fn in (fig_btc_first_digit, fig_btc_first_two, fig_calibration, fig_script_types):
        paths += fn(s)
    write_json(FIG_DIR / "FIGURES.json", {
        "generated_at_utc": utc_now_iso(),
        "source_summary": file_record(summary_path).to_dict(),
        "figures": [file_record(p).to_dict() for p in paths],
    })
    return paths


if __name__ == "__main__":
    for p in render_all(Path(sys.argv[1])):
        print(p.relative_to(REPO_ROOT).as_posix())
