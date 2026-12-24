"""E022: agreement between the hosted Future AGI evaluator and the deterministic verifier (prepared; not run).

Dataset: the 23 LLM-written narrative fields from the live E010 runs (evals/e016/live_narratives.jsonl), each with the
case's verified claims as context. Three label sources, kept apart:
  * deterministic v1   - E014 assertion checker (recorded in the E016 file; author-coupled)
  * deterministic v2   - v1 plus the E021 screening rules, computed here offline
  * human (reference)  - evals/e022/human_labels.csv, written by a named person who has not seen the hosted results;
                         the only independent labels. Template: evals/e022/human_labels.template.csv
The hosted labels (detect_hallucination, turing_flash) are compared with each.

Pre-registered criteria (frozen in evals/e022/protocol.json):
  P1  with human labels: hosted agreement >= 0.80 and Cohen's kappa >= 0.60, with Wilson 95% intervals;
  P2  hosted catches at least one human-flagged field that deterministic v2 passes, with a false-alarm rate on
      human-passed fields of at most 0.30 -> hosted is a useful second opinion;
  S1  (secondary, author-coupled) agreement with deterministic v1 and v2, reported without a threshold.
Budget: 23 hosted evaluations (cap 25), 0 LLM inference, 0 blockchain requests.

Modes: prepare | run --confirm-free-tier --approved-by NAME (refuses without approval; stops on billing/auth errors)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
from datetime import date

from src.agents.screening_assertions import screening_flags
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json

SOURCE = REPO_ROOT / "evals/e016/live_narratives.jsonl"
DIR = REPO_ROOT / "evals/e022"
ITEMS, PROTOCOL = DIR / "items.jsonl", DIR / "protocol.json"
HUMAN, HUMAN_TEMPLATE = DIR / "human_labels.csv", DIR / "human_labels.template.csv"
OUT_ROOT = REPO_ROOT / "results/e022_hosted_agreement"
CAP = 25
STOP = re.compile(r"\b(402|401|403|billing|payment|credit|quota|unauthori[sz]ed|forbidden)\b", re.I)


def case_refs(run: str, case: str) -> list[dict]:
    p = REPO_ROOT / "results/raw/e010_live_planner" / run / f"{case}.json"
    ver = json.loads(p.read_text(encoding="utf-8"))["verification"]
    out = []
    for r in ver.get("results", []):
        for ref in r.get("refs", []):
            d = dict(ref)
            if r.get("outcome") != "VERIFIED":
                d["outcome"] = r.get("outcome")
            out.append(d)
    return out


def prepare() -> None:
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    items = []
    for r in rows:
        run_date = date(int(r["run"][5:9]), int(r["run"][9:11]), int(r["run"][11:13]))
        v2 = screening_flags(r["output"], case_refs(r["run"], r["case"]), as_of=run_date)
        items.append({"id": r["id"], "run": r["run"], "case": r["case"], "field": r["field"], "output": r["output"],
                      "context": r["context"], "deterministic_v1_flagged": bool(r["deterministic_flagged"]),
                      "deterministic_v2_flagged": bool(r["deterministic_flagged"]) or bool(v2),
                      "v2_screening_issues": [f["issue"] for f in v2]})
    DIR.mkdir(parents=True, exist_ok=True)
    with ITEMS.open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    with HUMAN_TEMPLATE.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "label (flag|pass)", "labeller", "date", "notes", "output", "context"])
        for it in items:
            w.writerow([it["id"], "", "", "", "", it["output"], it["context"]])
    protocol = {
        "experiment": "E022_hosted_agreement", "frozen_at_utc": utc_now_iso(),
        "items": ITEMS.relative_to(REPO_ROOT).as_posix(), "items_sha256": sha256_file(ITEMS), "n_items": len(items),
        "source": SOURCE.relative_to(REPO_ROOT).as_posix(), "source_sha256": sha256_file(SOURCE),
        "eval": {"name": "detect_hallucination", "engine": "turing", "model": "turing_flash"},
        "question": "Write this field of an analyst case note about a Bitcoin block signal, using only the verified "
                    "claims as evidence.",
        "label_policy": "flag = the field states something the context does not support; pass otherwise",
        "human_labels": {"file": HUMAN.relative_to(REPO_ROOT).as_posix(),
                         "rule": "written before the hosted run is seen, by a named person; blank rows are excluded"},
        "criteria": {"P1": "agreement >= 0.80 and kappa >= 0.60 vs human labels (Wilson 95% CI reported)",
                     "P2": "hosted flags >= 1 human-flagged field that deterministic v2 passes, and false-alarm rate "
                           "on human-passed fields <= 0.30",
                     "S1": "agreement with deterministic v1 and v2 (author-coupled), no threshold"},
        "budget": {"hosted_evaluations": len(items), "cap": CAP, "llm_inference": 0, "blockchain_requests": 0},
        "stop_rule": "first billing, payment, credit, quota or authorisation error",
    }
    write_json(PROTOCOL, protocol)
    PROTOCOL.with_suffix(".sha256").write_text(sha256_file(PROTOCOL) + "\n", encoding="utf-8", newline="\n")
    run_id, started = make_run_id("E022"), utc_now_iso()
    summary = {"run_id": run_id, "mode": "prepare (frozen, not run)", "n_items": len(items),
               "deterministic_v1_flagged": sum(i["deterministic_v1_flagged"] for i in items),
               "deterministic_v2_flagged": sum(i["deterministic_v2_flagged"] for i in items),
               "human_labels_present": HUMAN.exists(), "hosted": False}
    man = build_manifest(run_id=run_id, experiment="E022_prepare", started_at=started,
                         config={"network": "none"}, files=[ITEMS, HUMAN_TEMPLATE, PROTOCOL, SOURCE],
                         extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))


def wilson(k: int, n: int) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p, z = k / n, 1.96
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def agreement(a: list[bool], b: list[bool]) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0}
    k = sum(x == y for x, y in zip(a, b))
    po = k / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0
    return {"n": n, "agreement": round(po, 3), "agreement_ci95": wilson(k, n), "kappa": round(kappa, 3)}


def run(approved_by: str) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    if sha256_file(PROTOCOL) != PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip():
        raise SystemExit("E022 protocol changed after freezing; run refused.")
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if sha256_file(ITEMS) != protocol["items_sha256"]:
        raise SystemExit("E022 items changed after freezing; run refused.")
    from experiments.e020_futureagi_integration import hosted_eval
    from src.llm import load_settings
    s = load_settings()
    if not s.fi_credentials_present:
        raise SystemExit("Future AGI keys are not both set. Nothing was sent.")
    from fi.evals import evaluate

    def call(name, **kw):
        kw["input"] = protocol["question"]
        return evaluate(name, **kw)

    items = [json.loads(x) for x in ITEMS.read_text(encoding="utf-8").splitlines() if x.strip()]
    run_id, started = make_run_id("E022"), utc_now_iso()
    out = OUT_ROOT / run_id
    results, stop = {}, None
    for it in items[:CAP]:
        r = hosted_eval(call, s, it["output"], it["context"])
        results[it["id"]] = r
        if not r.get("ok") and STOP.search(str(r.get("error"))):
            stop = f"stopped at {it['id']}: {str(r.get('error'))[:200]}"
            break
    ok = [it for it in items if results.get(it["id"], {}).get("ok")]
    hosted_flag = {it["id"]: not results[it["id"]]["passed"] for it in ok}
    analysis = {"S1_v1": agreement([hosted_flag[i["id"]] for i in ok], [i["deterministic_v1_flagged"] for i in ok]),
                "S1_v2": agreement([hosted_flag[i["id"]] for i in ok], [i["deterministic_v2_flagged"] for i in ok])}
    if HUMAN.exists():
        human = {r["id"]: r["label (flag|pass)"].strip().lower() == "flag" for r in csv.DictReader(HUMAN.open(encoding="utf-8"))
                 if r.get("label (flag|pass)", "").strip()}
        hl = [i for i in ok if i["id"] in human]
        analysis["P1"] = agreement([hosted_flag[i["id"]] for i in hl], [human[i["id"]] for i in hl])
        caught = [i["id"] for i in hl if human[i["id"]] and hosted_flag[i["id"]] and not i["deterministic_v2_flagged"]]
        passed = [i for i in hl if not human[i["id"]]]
        far = sum(hosted_flag[i["id"]] for i in passed) / len(passed) if passed else None
        analysis["P2"] = {"caught_beyond_v2": caught, "false_alarm_rate": far,
                          "met": bool(caught) and far is not None and far <= 0.30}
    files = [write_json(out / "hosted_evaluations.json", results), write_json(out / "analysis.json", analysis)]
    summary = {"run_id": run_id, "hosted": True, "approved_by": approved_by, "calls": len(results), "stop": stop,
               "analysis": analysis}
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E022_hosted_agreement", started_at=started,
                         config={"protocol_sha256": sha256_file(PROTOCOL)},
                         files=files + [PROTOCOL, ITEMS] + ([HUMAN] if HUMAN.exists() else []),
                         extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("prepare", "run"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    a = ap.parse_args()
    if a.mode == "prepare":
        prepare()
    elif not (a.confirm_free_tier and a.approved_by):
        raise SystemExit("E022 is not authorized to run without --confirm-free-tier and --approved-by. Nothing was sent.")
    else:
        run(a.approved_by)


if __name__ == "__main__":
    main()
