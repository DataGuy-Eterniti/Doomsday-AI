"""E021: remediate the sanctions-screening verification gap found by E020, separating two effects.

E020 (hosted) failed the revised note of CASE-980780-repeated_amounts-c66672 on "No OFAC SDN match was found for the
associated address": the evaluation context (the 4 verified claims) carried no screening result, and the deterministic
verifier had accepted the sentence. Two different things can change that outcome, and E021 measures them separately:

  verifier effect  the deterministic verifier with the E021 screening rules (src/agents/screening_assertions.py),
                   applied to the same recorded note and references. Offline, no network.
  context effect   the hosted evaluator given complete verified context: the recorded verified claims PLUS the
                   agent's own screening observation (evidence E4) compiled as a claim and verified against the local
                   checksum-verified OFAC SDN extract. Two hosted calls, same note texts as E020.

Modes
  analyse   offline: reproduce E020, compute the deterministic cells of the 2x2 table, sweep every stored live and
            deterministic note for new screening flags, write results and a manifest.
  freeze    write evals/e021/protocol.json (+ .sha256): the exact hosted inputs and the success criteria.
  run --confirm-free-tier --approved-by NAME
            the 2 hosted detect_hallucination calls from the frozen protocol; stops on billing/auth/credit errors.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path

from src.agents.screening_assertions import SANCTIONS_MAX_AGE_DAYS, screening_flags
from src.agents.verification import ClaimVerifier, allegation_sentences, overclaim_sentences
from src.provenance import REPO_ROOT, build_manifest, make_run_id, sha256_file, utc_now_iso, verify_manifest, write_json

E020_RUN = "E020-20261224T105336Z"
E020_DIR = REPO_ROOT / "results/e020_futureagi_integration" / E020_RUN
CASE_FILE = (REPO_ROOT / "results/raw/e018_corrected_agent/E018-20261224T005043Z/llm/"
             "CASE-980780-repeated_amounts-c66672.json")
PROTOCOL = REPO_ROOT / "evals/e021/protocol.json"
OUT_ROOT = REPO_ROOT / "results/e021_screening_verification"
EVAL_NAME, ENGINE, MODEL = "detect_hallucination", "turing", "turing_flash"
QUESTION = ("Write the assessment for an analyst case note about this Bitcoin block signal, using only the "
            "verified claims as evidence.")
STOP_WORDS = re.compile(r"\b(402|401|403|billing|payment|credit|quota|insufficient|unauthori[sz]ed|forbidden)\b", re.I)
NARRATIVE_FIELDS = ("headline", "assessment", "uncertainty")
E020_KEY = {"original": "rejected", "revised": "corrected"}


# ------------------------------------------------------------------ helpers
def _verified_manifest(run: str) -> dict:
    m = json.loads((REPO_ROOT / "data/manifests" / f"{run}.json").read_text(encoding="utf-8"))
    if verify_manifest(m):
        raise SystemExit(f"{run} manifest does not verify; E021 refused.")
    return m


def old_narrative_issues(text: str) -> list[str]:
    """The pre-E021 wording checks that decided the c66672 revision (allegation + overclaim)."""
    return [f"unsupported_allegation: {s}" for s in allegation_sentences(text)] + \
           [f"overclaiming_certainty: {s}" for s in overclaim_sentences(text)]


def ref_dicts(verification: dict) -> list[dict]:
    """Recorded per-reference checks, with the claim outcome applied (a ref of a rejected claim is not evidence)."""
    out = []
    for r in verification.get("results", []):
        for ref in r.get("refs", []):
            d = dict(ref)
            if r.get("outcome") != "VERIFIED" and d.get("type") != "sanctions":
                d["outcome"] = r.get("outcome")
            out.append(d)
    return out


def screening_claim(case: dict) -> dict | None:
    """The E021 compiler rule applied to the recorded screen_address observation (the E4 evidence)."""
    for e in (case["memory"].get("evidence") or {}).values():
        obs = e.get("observation") or {}
        if e.get("tool") == "screen_address" and obs.get("address") and obs.get("list_publish_date"):
            a, d = obs["address"], obs["list_publish_date"]
            listed = bool(obs.get("listed"))
            text = (f"Address {a} exactly matches an XBT address published on the OFAC SDN list dated {d}." if listed
                    else f"Address {a} has no exact match among XBT addresses on the OFAC SDN list dated {d}.")
            return {"id": "S1", "text": text, "refs": [
                {"type": "sanctions", "id": a, "field": "listed", "value": listed},
                {"type": "sanctions", "id": a, "field": "list_publish_date", "value": d}]}
    return None


def verify_screening_claim(claim: dict, as_of: date) -> dict:
    """Verify the compiled screening claim against the local, checksum-verified SDN extract (no network)."""
    from src.pipeline import load_sanctions
    sanctions = load_sanctions()
    if sanctions is None:
        raise SystemExit("No verified OFAC SDN extract (E007) is available; E021 needs it to verify the claim.")
    res = ClaimVerifier(evidence=None, db=None, sanctions=sanctions, as_of=as_of).verify_claim(claim)
    return res.to_dict()


def narrative_cell(note: dict, refs: list[dict], as_of: date) -> dict:
    flags = []
    for key in NARRATIVE_FIELDS:
        for f in screening_flags(str(note.get(key, "")), refs, as_of=as_of):
            flags.append({"field": key, **f})
    return {"passed": not flags, "flags": flags}


# ------------------------------------------------------------------ analyse (offline)
def analyse() -> None:
    _verified_manifest(E020_RUN)
    _verified_manifest("E018-20261224T005043Z")
    case = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    rev = case["revisions"][0]
    original, revised = case["draft_note"], rev["revised_note"]
    as_of = date(2026, 12, 24)
    e020 = json.loads((E020_DIR / "hosted_evaluations.json").read_text(encoding="utf-8"))

    claims_only = ref_dicts(rev["after"])
    s_claim = screening_claim(case)
    s_result = verify_screening_claim(s_claim, as_of)
    complete = claims_only + [dict(r, outcome=r["outcome"]) for r in s_result["refs"]] \
        if s_result["outcome"] == "VERIFIED" else claims_only

    cells = {}
    for label, note in (("original", original), ("revised", revised)):
        cells[label] = {
            "old_verifier": {"issues": old_narrative_issues(note["assessment"]),
                             "passed": not old_narrative_issues(note["assessment"])},
            "new_verifier_claims_only": narrative_cell(note, claims_only, as_of),
            "new_verifier_complete_evidence": narrative_cell(note, complete, as_of),
            "hosted_claims_only_context_E020": {"passed": e020[E020_KEY[label]]["passed"],
                                                "eval_id": e020[E020_KEY[label]]["eval_id"],
                                                "reason": e020[E020_KEY[label]]["reason"]},
        }
    reproduction = {
        "e020_revised_hosted_fail": e020["corrected"]["passed"] is False,
        "old_verifier_accepts_revised": cells["revised"]["old_verifier"]["passed"],
        "new_verifier_flags_revised_without_screening_claim": not cells["revised"]["new_verifier_claims_only"]["passed"],
        "new_verifier_accepts_revised_with_verified_screening_claim":
            cells["revised"]["new_verifier_complete_evidence"]["passed"],
        "new_verifier_still_rejects_original_compliance_language":
            any(f["issue"] == "no_match_is_not_compliance"
                for f in cells["original"]["new_verifier_complete_evidence"]["flags"]),
    }
    sweep = sweep_stored_notes()
    run_id, started = make_run_id("E021"), utc_now_iso()
    out = OUT_ROOT / run_id
    files = [write_json(out / "attribution.json", {
                "case": case["case_id"], "as_of": as_of.isoformat(), "screening_claim": s_claim,
                "screening_claim_verification": s_result, "cells": cells, "reproduction": reproduction,
                "complete_context": complete_context(rev["after"], s_claim, s_result)}),
             write_json(out / "sweep.json", sweep)]
    summary = {"run_id": run_id, "reproduction": reproduction, "sweep": sweep["totals"],
               "max_list_age_days": SANCTIONS_MAX_AGE_DAYS, "network": "none", "hosted": False}
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E021_offline_analysis", started_at=started,
                         config={"source_runs": [E020_RUN, "E018-20261224T005043Z"], "as_of": as_of.isoformat(),
                                 "network": "none", "inference": "none"}, files=files, extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


def complete_context(after: dict, s_claim: dict, s_result: dict) -> str:
    lines = [r["text"] for r in after.get("results", []) if r.get("outcome") == "VERIFIED"]
    if s_result["outcome"] == "VERIFIED":
        lines.append(s_claim["text"] + " (exact-match screening of one address against one list version; "
                                       "not a compliance determination)")
    return "\n".join(lines)


def sweep_stored_notes() -> dict:
    """Apply the new rules to every stored note (draft and final) with its recorded references. A flag is a candidate
    for review, not a confirmed error; each is listed with its sentence."""
    rows, totals = [], Counter()
    for f in sorted((REPO_ROOT / "results/raw").rglob("CASE-*.json")):
        if f.name.endswith(".planner_log.json"):
            continue
        try:
            case = json.loads(f.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(case, dict) or "verification" not in case:
            continue
        run = next((p for p in f.parts if re.match(r"E0\d\d-\d{8}T\d{6}Z", p)), "")
        as_of = date(int(run[5:9]), int(run[9:11]), int(run[11:13])) if run else None
        refs = ref_dicts(case.get("verification") or {})
        for which in ("final_note", "draft_note"):
            note = case.get(which)
            if not isinstance(note, dict):
                continue
            totals["notes"] += 1
            flags = []
            for key in NARRATIVE_FIELDS:
                flags += [{"field": key, **x} for x in screening_flags(str(note.get(key, "")), refs, as_of=as_of)]
            for c in note.get("claims") or []:
                flags += [{"field": f"claim {c.get('id')}", **x}
                          for x in screening_flags(str(c.get("text", "")), refs, as_of=as_of)]
            if flags:
                totals["notes_flagged"] += 1
                for x in flags:
                    totals[x["issue"]] += 1
                rows.append({"file": f.relative_to(REPO_ROOT).as_posix(), "note": which, "flags": flags})
    return {"totals": dict(totals), "flagged": rows,
            "review": "Each flag is a candidate. Draft notes are model output before verification; final notes are "
                      "what an analyst saw."}


# ------------------------------------------------------------------ freeze + hosted run
def freeze() -> None:
    runs = sorted((OUT_ROOT).glob("E021-*/attribution.json"))
    if not runs:
        raise SystemExit("Run analyse first.")
    att = json.loads(runs[-1].read_text(encoding="utf-8"))
    case = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    protocol = {
        "experiment": "E021_hosted_context", "frozen_at_utc": utc_now_iso(), "source_analysis": runs[-1].parent.name,
        "eval": {"name": EVAL_NAME, "engine": ENGINE, "model": MODEL, "calls": 2},
        "question": QUESTION, "context": att["complete_context"],
        "items": [{"id": "original", "output": case["draft_note"]["assessment"], "e020_hosted_passed": False},
                  {"id": "revised", "output": case["revisions"][0]["revised_note"]["assessment"],
                   "e020_hosted_passed": False}],
        "only_change_from_e020": "the context adds the verified screening claim of evidence E4; question, outputs, "
                                 "eval and model are unchanged",
        "criteria": {
            "H2a": "revised assessment: hosted verdict Pass with complete context (E020: Fail with claims-only context)",
            "H2b": "original assessment: hosted verdict Fail with complete context (it still asserts 'No sanctions "
                   "violation indicated.', a compliance-style statement no screening result supports)",
            "context_effect_shown": "H2a and H2b both hold",
            "reporting": "every result is reported as returned, including errors; no retry beyond the 2 calls",
        },
        "stop_rule": "stop at the first billing, payment, credit, quota or authorization error",
    }
    write_json(PROTOCOL, protocol)
    PROTOCOL.with_suffix(".sha256").write_text(sha256_file(PROTOCOL) + "\n", encoding="utf-8", newline="\n")
    print(f"frozen {PROTOCOL.relative_to(REPO_ROOT).as_posix()} sha256={sha256_file(PROTOCOL)}")


def load_protocol() -> dict:
    expected = PROTOCOL.with_suffix(".sha256").read_text(encoding="utf-8").strip()
    if sha256_file(PROTOCOL) != expected:
        raise SystemExit("E021 protocol changed after freezing; run refused.")
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


def run(approved_by: str) -> None:
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from experiments.e020_futureagi_integration import hosted_eval
    from src.llm import load_settings
    protocol = load_protocol()
    settings = load_settings()
    if not settings.fi_credentials_present:
        raise SystemExit("FI_API_KEY and FI_SECRET_KEY are not both set. Nothing was sent.")
    from fi.evals import evaluate

    def call(name, **kw):
        kw["input"] = protocol["question"]
        return evaluate(name, **kw)

    run_id, started = make_run_id("E021"), utc_now_iso()
    results, stopped = {}, None
    for item in protocol["items"]:
        r = hosted_eval(call, settings, item["output"], protocol["context"])
        results[item["id"]] = r
        if not r["ok"] and STOP_WORDS.search(str(r.get("error"))):
            stopped = f"stopped after {item['id']}: {r['error'][:200]}"
            break
    verdict = {
        "H2a": results.get("revised", {}).get("passed") is True if results.get("revised", {}).get("ok") else None,
        "H2b": results.get("original", {}).get("passed") is False if results.get("original", {}).get("ok") else None,
    }
    verdict["context_effect_shown"] = bool(verdict["H2a"] and verdict["H2b"])
    out = OUT_ROOT / run_id
    files = [write_json(out / "hosted_evaluations.json", results)]
    summary = {"run_id": run_id, "hosted": True, "protocol_sha256": sha256_file(PROTOCOL),
               "evaluations": {k: {x: v.get(x) for x in ("ok", "score", "passed", "eval_id", "error")}
                               for k, v in results.items()},
               "criteria": verdict, "stopped": stopped, "approved_by": approved_by}
    files.append(write_json(out / "summary.json", summary))
    man = build_manifest(run_id=run_id, experiment="E021_hosted_context", started_at=started,
                         config={"protocol": PROTOCOL.relative_to(REPO_ROOT).as_posix(), "eval": protocol["eval"]},
                         files=files + [PROTOCOL], extra={"summary": summary})
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", man)
    print(json.dumps(summary, indent=1))
    print(f"manifest: data/manifests/{run_id}.json")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("analyse", "freeze", "run"))
    ap.add_argument("--confirm-free-tier", action="store_true")
    ap.add_argument("--approved-by")
    a = ap.parse_args()
    if a.mode == "analyse":
        analyse()
    elif a.mode == "freeze":
        freeze()
    else:
        if not (a.confirm_free_tier and a.approved_by):
            raise SystemExit("The hosted run needs --confirm-free-tier and --approved-by NAME. Nothing was sent.")
        run(a.approved_by)


if __name__ == "__main__":
    main()
