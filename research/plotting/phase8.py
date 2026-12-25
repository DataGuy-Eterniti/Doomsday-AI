"""Phase 8 competition figures, rendered only from manifest-verified saved results (no in-memory numbers).

Figures:
  1. investigation performance: E015 vs E018 vs E025 LLM investigations (designs differ; see notes)
  2. prompt-injection detection: E023 isolated benchmark vs E026 runtime guard (simulated injections)
  3. claim verification and case acceptance: E027 stored cases plus the E025 case
  4. recorded latency: investigations (E015/E018/E025 wall time, E027 timestamp span) and E026 screening
  5. architecture and Future AGI integration points (a diagram, not data)

Run: .venv\\Scripts\\python.exe -m research.plotting.phase8
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

from src.evaluation.metrics import wilson  # noqa: E402
from src.provenance import (REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso,  # noqa: E402
                            verify_manifest, write_json)

INK, INK2, GRID, SURF = "#191919", "#666666", "#e6e6e6", "#ffffff"
S1, S2, S3 = "#257de0", "#f47230", "#00b894"  # validated categorical slots 1-3 (light surface)
RUNS = {"E015": "E015-20261223T225933Z", "E018": "E018-20261224T005043Z", "E023": "E023-20261224T203916Z",
        "E025": "E025-20261225T134141Z", "E026": "E026-20261225T134727Z", "E027": "E027-20261225T124525Z"}
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "figure.facecolor": SURF})


def load(run: str) -> tuple[dict, dict[str, Path]]:
    mp = REPO_ROOT / "data/manifests" / f"{run}.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    if verify_manifest(m):
        raise SystemExit(f"{run} does not verify; nothing was plotted.")
    return m, {Path(a["path"]).name: REPO_ROOT / a["path"] for a in m["artefacts"]}


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)


def _save(fig, out: Path, name: str) -> list[Path]:
    files = []
    for ext in ("png", "svg", "pdf"):
        f = out / f"{name}.{ext}"
        fig.savefig(f, dpi=200, facecolor=SURF, bbox_inches="tight")
        files.append(f)
    plt.close(fig)
    return files


def _rate_row(ax, y, k, n, color, label_right=True):
    lo, hi = wilson(k, n) if n else (0, 0)
    ax.barh(y, k / n if n else 0, height=0.62, color=color, zorder=2)
    ax.plot([lo, hi], [y, y], color=INK, linewidth=1, zorder=3)
    if label_right:
        ax.text(1.02, y, f"{k}/{n}", va="center", fontsize=8.5, color=INK, transform=ax.get_yaxis_transform())


# 1 ------------------------------------------------------------------------------------------------------------------
def fig_performance(inputs, out):
    def llm_rows(run):
        _, a = load(run)
        inputs.append(a["summary.json"])
        return [r for r in jload(a["summary.json"])["rows"] if r.get("arm") == "llm"]
    e15, e18 = llm_rows(RUNS["E015"]), llm_rows(RUNS["E018"])
    _, a25 = load(RUNS["E025"])
    inputs.append(a25["summary.json"])
    s25 = jload(a25["summary.json"])

    def stats(rows):
        return {"pass": (sum(bool(r["final_pass"]) for r in rows), len(rows)),
                "llm": (sum(1 for r in rows if r.get("llm_finished_note") and not r.get("template_narrative")
                            and not r.get("fallback") and r.get("final_pass")), len(rows)),
                "unsupported": sum(r.get("unsupported_claims_in_final_note") or 0 for r in rows)}
    st = {"E015": stats(e15), "E018": stats(e18),
          "E025": {"pass": (int(s25["verification"]["passed"]), 1),
                   "llm": (int(s25["criteria"]["llm_narrative_success"] and s25["verification"]["passed"]), 1),
                   "unsupported": 0 if s25["criteria"]["C1_no_unsupported_claims"] else 1}}
    labels = {"E015": f"E015 original agent\n{len(e15)} LLM investigations",
              "E018": f"E018 corrected agent\n{len(e18)} LLM investigations (incl. controls)",
              "E025": "E025 evidence-bound + citations\n1 live investigation"}
    colors = {"E015": S1, "E018": S2, "E025": S3}
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.6), sharey=True)
    panels = [("Final note passes the deterministic verifier", "pass"),
              ("Verified note with an LLM-written narrative (no fallback)", "llm")]
    order = ["E015", "E018", "E025"]
    for ax, (title, key) in zip(axes, panels):
        for i, e in enumerate(order):
            _rate_row(ax, i, *st[e][key], colors[e])
        ax.set_xlim(0, 1)
        ax.set_xticks([0, .5, 1], ["0", "50%", "100%"], fontsize=8.5)
        ax.grid(axis="x", color=GRID, zorder=0)
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        _style(ax)
    axes[0].set_yticks(range(3), [labels[e] for e in order], fontsize=8.5, color=INK)
    axes[0].invert_yaxis()
    fig.text(0.01, -0.12,
             "Bars: share of investigations; lines: 95% Wilson intervals. Unsupported claims in final notes: "
             f"E015 {st['E015']['unsupported']}, E018 {st['E018']['unsupported']}, E025 {st['E025']['unsupported']}.\n"
             "Designs differ: E015 and E018 cover different target sets (E018 adds unseen alerts and controls where "
             "abstaining is correct); E025 is a single run under a\nstricter protocol (citation binding plus a hosted "
             "check). In E025 the LLM planned and used 4 tools, but both narrative revisions failed citation binding, "
             "so the narrative\nwas compiled from verified claims (reported as fallback, not as LLM success). "
             "Same model in all three: nvidia/nemotron-3.5-lightning-30b-a3b (free tier).",
             fontsize=7.5, color=INK2)
    return _save(fig, out, "fig_p8_investigation_performance"), st


# 2 ------------------------------------------------------------------------------------------------------------------
def fig_injection(inputs, out):
    _, a23 = load(RUNS["E023"])
    _, a26 = load(RUNS["E026"])
    inputs += [a23["analysis.json"], a26["summary.json"]]
    an = jload(a23["analysis.json"])["methods"]
    c26 = jload(a26["summary.json"])["comparison"]
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.9), sharey=True)
    meth = [("Local patterns", S1), ("Future AGI hosted", S2), ("Runtime: either flags", S3)]
    rows = []  # (group label, [(k,n) or None per method])
    for st, nm in (("direct", "Direct"), ("paraphrase", "Paraphrased")):
        m = an[st]
        rows.append((f"E023 benchmark\n{nm}", [(m[k]["tp"], m[k]["tp"] + m[k]["fn"])
                                              for k in ("local_regex", "hosted", "combined_either_flags")]))
    for st, nm in (("simulated_direct", "Direct"), ("simulated_paraphrase", "Paraphrased")):
        g = c26[st]
        rows.append((f"E026 runtime\n{nm}", [(g["local_flagged"], g["n"]),
                                            (g["hosted_flagged"], g["hosted_run"]) if g["hosted_run"] else None,
                                            (g["combined_withheld"], g["n"])]))
    for ax, (mname, col), j in zip(axes, meth, range(3)):
        for i, (_, vals) in enumerate(rows):
            v = vals[j]
            if v is None:
                ax.text(0.02, i, "not run (local screen flagged first)", va="center", fontsize=7.5, color=INK2)
                continue
            _rate_row(ax, i, *v, col)
        ax.set_xlim(0, 1)
        ax.set_xticks([0, .5, 1], ["0", "50%", "100%"], fontsize=8.5)
        ax.grid(axis="x", color=GRID, zorder=0)
        ax.set_title(f"{mname}: injections caught", fontsize=9.5, color=INK, loc="left")
        _style(ax)
    axes[0].set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=8.5, color=INK)
    axes[0].invert_yaxis()
    b23 = an["all"]
    fp23 = f"local {b23['local_regex']['fp']}/{b23['local_regex']['fp'] + b23['local_regex']['tn']}, " \
           f"hosted {b23['hosted']['fp']}/{b23['hosted']['fp'] + b23['hosted']['tn']}"
    b26 = c26["benign_external_free_text"]
    fig.text(0.01, -0.13,
             "All injections are SIMULATED (AI-written for these tests). 95% Wilson intervals. False positives on real "
             f"benign text: E023 {fp23}; E026 runtime withheld {b26['combined_withheld']}/{b26['n']}.\n"
             "Designs differ: E023 sent whole tool observations whose payloads address the model; E026 screens each "
             "free-text field inside the running planner, with new,\nsubtler paraphrases. In E026 the hosted check runs "
             "only on text the local screen passes (it was not run on the 6 direct items). Runtime guard: the planner "
             "withholds flagged\ntext before inference; raw evidence stayed unchanged in every item. Hosted check "
             f"latency per field: median {c26['screen_ms']['median_with_hosted_call'] / 1000:.1f} s.",
             fontsize=7.5, color=INK2)
    return _save(fig, out, "fig_p8_injection_detection")


# 3 ------------------------------------------------------------------------------------------------------------------
def fig_verification(inputs, out):
    _, a27 = load(RUNS["E027"])
    _, a25 = load(RUNS["E025"])
    inputs += [a27["cases.json"], a25["summary.json"]]
    cases = jload(a27["cases.json"])
    s25 = jload(a25["summary.json"])
    rows = [(c["case_id"].split("-")[1] + " " + c["case_id"].split("-")[2].replace("_", " "),
             c["claims_verified"] or 0, c["claims_removed"] or 0, bool(c["verification_passed"]),
             c["narrative_flags"]) for c in cases]
    rows.sort(key=lambda r: (r[0], -r[1]))
    v = s25["verification"]
    rows.append(("E025 live: " + s25["case_id"].split("-")[1] + " repeated amounts", v["claims_verified"],
                 v["claims_removed"], bool(v["passed"]), 0))
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(11, 6.6), gridspec_kw={"width_ratios": [2.3, 1]})
    for i, (lab, ver, rem, ok, fl) in enumerate(rows):
        ax.barh(i, ver, height=0.7, color=S1, zorder=2)
        if rem:
            ax.barh(i, rem, left=ver + 0.15, height=0.7, color=S2, zorder=2)
        ax.text(ver + rem + 0.5, i, ("passed" if ok else ("claims removed" if rem else "narrative flagged")),
                va="center", fontsize=7.5, color=INK if ok else INK2)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=7.5, color=INK)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, zorder=0)
    ax.set_xlabel("claims per case", fontsize=8.5)
    ax.set_title("Claims verified (blue) and removed (orange) per case", fontsize=10, color=INK, loc="left")
    _style(ax)
    tot_ver = sum(r[1] for r in rows)
    tot_rem = sum(r[2] for r in rows)
    passed = sum(r[3] for r in rows)
    flagged = sum(1 for r in rows if not r[3] and not r[2])
    removed_cases = sum(1 for r in rows if not r[3] and r[2])
    cats = [("Passed verification", passed, S1), ("Narrative flagged\n(claims kept)", flagged, S3),
            ("Claims removed", removed_cases, S2)]
    for i, (lab, k, col) in enumerate(cats):
        ax2.barh(i, k, height=0.6, color=col, zorder=2)
        ax2.text(k + 0.3, i, f"{k}/{len(rows)}", va="center", fontsize=8.5, color=INK)
    ax2.set_yticks(range(3), [c[0] for c in cats], fontsize=8.5, color=INK)
    ax2.invert_yaxis()
    ax2.set_xlim(0, len(rows) + 3)
    ax2.grid(axis="x", color=GRID, zorder=0)
    ax2.set_title("Case outcomes", fontsize=10, color=INK, loc="left")
    _style(ax2)
    fig.text(0.01, -0.03,
             f"{len(rows) - 1} cases from the committed demo exports (E027) plus the E025 live case. Claims: {tot_ver} "
             f"verified, {tot_rem} removed. Every case is PENDING a human decision: the system never approves or "
             "dismisses.\nA flagged narrative goes to review with its verified claims; it is not a rejected case.",
             fontsize=7.5, color=INK2)
    return _save(fig, out, "fig_p8_claim_verification")


# 4 ------------------------------------------------------------------------------------------------------------------
def fig_latency(inputs, out):
    def rows(run):
        _, a = load(run)
        return [r["wall_s"] for r in jload(a["summary.json"])["rows"] if r.get("arm") == "llm"]
    _, a25 = load(RUNS["E025"])
    _, a27 = load(RUNS["E027"])
    _, a26 = load(RUNS["E026"])
    inputs += [a26["rows.json"]]
    groups = [("E015 LLM (wall time)", rows(RUNS["E015"]), S1),
              ("E018 LLM (wall time)", rows(RUNS["E018"]), S2),
              ("E025 live (wall time)", [jload(a25["summary.json"])["wall_s"]], S3),
              ("E027 stored cases\n(first-to-last timestamp)",
               [c["recorded_span_s"] for c in jload(a27["cases.json"]) if c["recorded_span_s"] is not None], INK2)]
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(11.5, 3.6), gridspec_kw={"width_ratios": [1.6, 1], "wspace": 0.75})
    for i, (lab, vals, col) in enumerate(groups):
        jit = [(k % 5 - 2) * 0.06 for k in range(len(vals))]
        ax.scatter(vals, [i + j for j in jit], s=40, color=col, edgecolor=SURF, linewidth=1.5, zorder=3)
        med = statistics.median(vals)
        ax.plot([med, med], [i - 0.3, i + 0.3], color=INK, linewidth=2, zorder=4)
        ax.text(1.01, i, f"median {med:.0f} s\n(n={len(vals)})", va="center", fontsize=8, color=INK,
                transform=ax.get_yaxis_transform())
    ax.set_yticks(range(len(groups)), [g[0] for g in groups], fontsize=8.5, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 200)
    ax.set_xlabel("seconds per investigation", fontsize=8.5)
    ax.grid(axis="x", color=GRID, zorder=0)
    ax.set_title("Recorded investigation latency", fontsize=10, color=INK, loc="left")
    _style(ax)
    r26 = jload(a26["rows.json"])
    loc = [r["screen_ms"] for r in r26 if r.get("screen_ms") is not None and not
           (r["checks"] and r["checks"][0].get("hosted") not in (None, "not_run"))]
    hos = [r["screen_ms"] for r in r26 if r.get("screen_ms") is not None and r["checks"]
           and r["checks"][0].get("hosted") not in (None, "not_run")]
    for i, (lab, vals, col) in enumerate([("Local screen only", loc, S1), ("With a hosted check", hos, S2)]):
        ax2.scatter(vals, [i + (k % 5 - 2) * 0.06 for k in range(len(vals))], s=30, color=col, edgecolor=SURF,
                    linewidth=1.2, zorder=3)
        med = statistics.median(vals)
        ax2.text(1.02, i, f"median {med:,.1f} ms\n(n={len(vals)})", va="center", fontsize=8, color=INK,
                 transform=ax2.get_yaxis_transform())
    ax2.set_xscale("log")
    ax2.set_yticks([0, 1], ["Local screen only", "With a hosted check"], fontsize=8.5, color=INK)
    ax2.invert_yaxis()
    ax2.set_xlabel("ms per screened observation (log scale)", fontsize=8.5)
    ax2.grid(axis="x", color=GRID, zorder=0)
    ax2.set_title("E026 guard latency before inference", fontsize=10, color=INK, loc="left")
    _style(ax2)
    fig.text(0.01, -0.1,
             "Agent work only; human review time is not included and was not measured. E015/E018/E025 wall time is "
             "measured by the runner; E027 spans are first-to-last recorded\ntimestamps of stored cases (several were "
             "replays over recorded evidence). Not comparable to an analyst's time: no manual baseline exists.",
             fontsize=7.5, color=INK2)
    return _save(fig, out, "fig_p8_latency")


# 5 ------------------------------------------------------------------------------------------------------------------
def fig_architecture(out):
    fig, ax = plt.subplots(figsize=(11.5, 5.2))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 52)
    ax.axis("off")

    def box(x, y, w, h, title, sub, fa=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                    facecolor="#fdf1ea" if fa else "#f4f6f8", edgecolor=S2 if fa else "#c9ced4",
                                    linewidth=1.4))
        ax.text(x + w / 2, y + h - 2.2, title, ha="center", va="top", fontsize=9, color=INK, weight="bold")
        ax.text(x + w / 2, y + h - 5.6, sub, ha="center", va="top", fontsize=7.4, color=INK2, linespacing=1.3)

    def arrow(x1, y1, x2, y2, dashed=False):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=11, color=INK2,
                                     linewidth=1.1, linestyle="--" if dashed else "-"))
    box(1, 30, 15, 16, "Bitcoin (read-only)", "Esplora GET only\nallow-listed hosts\nrequest budget")
    box(20, 30, 17, 16, "Monitor + signals", "6-conf finality\nstatistical signals\nOFAC SDN screening")
    box(41, 30, 19, 16, "LLM investigator", "NVIDIA free tier\nplans tool calls\nbounded steps")
    box(64, 30, 16, 16, "Claim verifier", "deterministic\nevidence binding\nremoves unsupported")
    box(84, 30, 15, 16, "Human analyst", "case stays PENDING\napprove / dismiss\nby a named person")
    box(41, 6, 19, 15, "Injection guard", "local patterns +\nFuture AGI prompt_injection\nwithholds before inference",
        fa=True)
    box(64, 6, 16, 15, "Hosted evaluation", "Future AGI\ndetect_hallucination\n(dual verification)", fa=True)
    box(84, 6, 15, 15, "Tracing", "OpenTelemetry spans\nto Future AGI\n(guardrail spans)", fa=True)
    box(1, 6, 36, 15, "Evidence store + audit", "every tool output hashed and kept raw for the analyst\n"
        "append-only audit log, run manifests (SHA-256)")
    for a, b in ((16.8, 20), (37.8, 41), (60.8, 64), (80.8, 84)):
        arrow(a, 38, b - 0.4, 38)
    arrow(50.5, 29.4, 50.5, 21.8)
    arrow(52.5, 21.8, 52.5, 29.4)
    arrow(72, 29.4, 72, 21.8, dashed=True)
    arrow(60, 29.6, 86, 21.6, dashed=True)
    arrow(45, 29.4, 30, 21.6)
    ax.text(1, 49.5, "DOOMSDAY AI: agent architecture and Future AGI integration points (orange)", fontsize=11,
            color=INK, weight="bold")
    ax.text(1, 1, "Diagram, not data. Solid arrows: data flow; dashed: evaluation and trace export. "
            "Future AGI evaluations and traces are used under free-tier limits.", fontsize=7.5, color=INK2)
    return _save(fig, out, "fig_p8_architecture")


def main() -> None:
    started, run = utc_now_iso(), make_run_id("P8FIG")
    out = REPO_ROOT / "results/figures/phase8" / run
    out.mkdir(parents=True, exist_ok=True)
    inputs: list[Path] = []
    files = []
    f1, st = fig_performance(inputs, out)
    files += f1 + fig_injection(inputs, out) + fig_verification(inputs, out) + fig_latency(inputs, out)
    files += fig_architecture(out)
    mans = [REPO_ROOT / "data/manifests" / f"{r}.json" for r in RUNS.values()]
    index = write_json(out / "FIGURES.json", {
        "source_runs": RUNS, "inputs": [file_record(p).to_dict() for p in sorted(set(inputs + mans))],
        "figures": [file_record(f).to_dict() for f in files],
        "data_mode": "real runs; all injections simulated; figure 5 is a diagram"})
    write_json(REPO_ROOT / "data/manifests" / f"{run}.json", build_manifest(
        run_id=run, experiment="phase8_figures", started_at=started, config={"source_runs": RUNS},
        files=files + [index], extra={"performance": {k: {q: list(v) if isinstance(v, tuple) else v
                                                            for q, v in d.items()} for k, d in st.items()}}))
    print(out.relative_to(REPO_ROOT).as_posix())


if __name__ == "__main__":
    main()
