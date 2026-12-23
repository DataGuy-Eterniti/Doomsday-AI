"""Summarise actual Phase 4 results and preserve final regression evidence. Does not commit."""
import json
import subprocess
import xml.etree.ElementTree as ET

from src.provenance import REPO_ROOT, build_manifest, file_record, make_run_id, utc_now_iso, write_json


def run():
    started, run_id = utc_now_iso(), make_run_id("P4VALID")
    test_path = REPO_ROOT / "results/raw/phase4_tests/verified.xml"
    suite = ET.parse(test_path).getroot().find("testsuite")
    if int(suite.attrib["errors"]) or int(suite.attrib["failures"]):
        raise RuntimeError("Final tests are not passing")
    tests = dict(suite.attrib)
    before = json.loads((REPO_ROOT / "results/raw/e006_phase4/E006-20261220T084955Z/summary.json").read_text())
    after = json.loads((REPO_ROOT / "results/raw/e006_phase4/E006-20261220T085102Z/summary.json").read_text())
    final = json.loads((REPO_ROOT / "results/raw/e006_phase4/E006-20261220T085922Z/summary.json").read_text())
    workflow = json.loads((REPO_ROOT / "results/raw/e012_offline_workflow/E012-20261220T085715Z/summary.json").read_text())
    summary = {"run_id": run_id, "tests": tests, "e006": {"before_correct": before["correct"], "after_correct": after["correct"],
        "final_correct": final["correct"], "n": final["scenario_count"], "before_verifier_ms": before["verifier_ms_total"],
        "after_verifier_ms": after["verifier_ms_total"], "final_verifier_ms": final["verifier_ms_total"],
        "replay_lookups_each": final["evidence_requests_total"], "independent": False}, "e012": workflow,
        "phase4_accepted": False, "blockers": ["Genuine live LLM investigation", "Hosted Future AGI trace receipt",
                                               "Independent human-reviewed evaluation"], "personal_cost_usd": 0}
    directory = REPO_ROOT / "results/processed/phase4_validation" / run_id
    out = write_json(directory / "summary.json", summary)
    source_records = [file_record(p).to_dict() for folder in ("src", "experiments", "tests")
                      for p in sorted((REPO_ROOT / folder).rglob("*.py"))]
    sources = write_json(directory / "source_checksums.json", source_records)
    tracing = sorted((REPO_ROOT / "results/raw/tracing_checks").glob("2026-12-20*.json"))[-1]
    write_json(REPO_ROOT / "data/manifests" / f"{run_id}.json", build_manifest(run_id=run_id,
        experiment="phase4_validation_checkpoint", started_at=started, config={"offline": True},
        files=[out, sources, test_path, tracing]))
    checkpoint = f'''# Phase 4 checkpoint — 2026-12-20

**Status: substantial offline implementation and validation completed; Phase 4 acceptance remains incomplete.**
The user authorized provisional AI-authored evaluation and requested offline continuation because credentials
are not ready. No commit, push, publishing, deployment, original analyst decision or larger download occurred.

## Implementation and acceptance

| Criterion | Actual status and evidence |
|---|---|
| Existing offline regression | {tests['tests']} passed, 0 failures/errors; 2 live tests excluded. `results/raw/phase4_tests/verified.xml` |
| Ten evaluation scenarios | Frozen before scoring; provisional 9/10 → 10/10, final rerun 10/10. Human review and independence pending |
| Genuine live LLM execution | **Blocked**: no configured permitted free-tier key; no live calls made |
| Future AGI evaluations | Local checks integrated into investigation spans and case details; E005, E006, E012 evidence recorded |
| Hosted trace receipt | **Unverified**: `verify-tracing` returned `no_keys`; local spans are not cloud receipt |
| Calibration | E011 completed on 30 existing verified blocks, no network/downloads; defaults unchanged |
| Analyst workflow | Authenticated alert → historical investigation → pending case → human decision → JSON export tested on temporary synthetic state |
| Authentication / authorization | Tested analyst/viewer separation, authentication, forged identity, CSRF, origin, rate limit, protected export |
| Public demo restrictions | Landing page and health only; no public evidence, inference, decisions or administration |
| Budgets | $0 personal service expenditure; no cloud resources, paid inference, top-ups or additional backfill activated |

## Evidence and integrity

- Initial preservation audit: `data/manifests/P4AUDIT-20261220T084448Z.json`. It checked 16 existing manifests.
  Two old E003 figure sets fail checksum checks exactly as documented in `data/manifests/SUPERSEDED.json`;
  their non-figure numerical artifacts verify. These exceptions are retained, not repaired by rewriting history.
- `.gitignore` used `checkpoints/`, unintentionally excluding `docs/checkpoints/`. Changed it to `/checkpoints/`;
  Phase 1–3 checkpoint files are now included in the proposed inventory.
- Initial pytest runs encountered inaccessible OS temp storage, then a missing workspace temp parent.
  After configuring workspace-local temp storage, one provenance test's outside-repository assumption was fixed.
  Subsequent failures were test expectations (HTML escaping and a three-claim fixture), corrected without
  weakening product checks. Intermediate reports remain in `results/raw/phase4_tests/`.
- Final test/source checksum record: `data/manifests/{run_id}.json`. Sources are checksummed for review;
  the pending local commit is still needed to freeze the final code in Git.
- Proposed paths, sizes, exclusions and public-data considerations: `docs/phase4_commit_inventory.md`.

## E006: provisional before / after

Inputs: `evals/e006/candidates.jsonl`, `expected.jsonl`, `freeze.json`, `REVIEW.md`. Expected outcomes are loaded
only after predictions are saved; they are never passed to the investigation agent. The fault-aware harness
is `experiments.phase4_e006`, not the old E005 harness.

| Run | Correct expected outcomes | Verifier time, summed over ten cases | Replay lookups | Live LLM calls |
|---|---:|---:|---:|---:|
| E006-20261220T084955Z (before) | 9/10 | {before['verifier_ms_total']:.3f} ms | 6 | 0 |
| E006-20261220T085102Z (after) | 10/10 | {after['verifier_ms_total']:.3f} ms | 6 | 0 |
| E006-20261220T085922Z (final) | 10/10 | {final['verifier_ms_total']:.3f} ms | 6 | 0 |

The miss was a present-tense account-balance assertion supported only by historical transaction data. The
fix rejects unqualified current financial-state assertions in narrative fields. It is a lexical guard with
limited coverage, not a general temporal reasoning guarantee. Timings are single local runs of the verifier,
excluding SDK evaluation and startup; the increase is not a statistically established performance change.

All outcomes and local Future AGI scores are preserved under `results/raw/e006_phase4/<run>/` with manifests.
This set is AI-authored, not independent held-out evidence. Static note evaluation does not validate live
planning or live prompt-injection resistance; scripted tests exercise permission boundaries separately.

E005 regression `E005-20261220T085530Z`: **17/17 planted hallucinations caught; 0/13 false rejects**.
The local Future AGI text metrics caught 11–12/17 and falsely flagged 6/13 good/abstaining examples with
claims-only prose scoring. The optional NLI model is absent, so SDK word-overlap heuristics remain a limitation.
The first E006 import attempted a blocked SDK metadata fetch before the prediction-loop blocker; subsequent
runs disable that fetch. No successful new download occurred. See `research/limitations.md` for scope details.

## E011: operational calibration

`E011-20261220T084901Z` reconstructs 30 blocks from verified E002/E004/E009 raw artifacts in memory.
The saved protocol fixes alternatives and the chronological split before calculation. Both partitions had
already appeared in E009; this is exploratory, not untouched validation. E006 data were not used.

| Alternative | Alerted / eligible blocks | Alert rate | Projected review minutes/day |
|---|---:|---:|---:|
| Default | 7/25 | 28% | 604.8 |
| Stricter thresholds | 5/25 | 20% | 432.0 |
| Longer empirical reference | 4/22 | 18.2% | 392.7 |
| Require two signals for queue | 1/25 | 4% | 86.4 |

The projection assumes 144 blocks/day, one case per alerted block and 15 minutes/case. At 360 review minutes
per analyst/day, the default implies 1.68 analyst-days. These are explicit planning assumptions, not measured
throughput. On the common later 15-block partition, default, stricter and longer-reference each alert on 3/15
blocks (not necessarily the same blocks). The two-signal rule suppresses all later alerts; lost detection value
is unknown. No production threshold changed. Alert rate is **not** a false-positive rate.

Digit profiles account for script type and cohort size; monetary and repetition features remain pooled.
Block-level output counts, script mix, coinbase outputs and distinct transaction counts are saved for review.
Benford features, applicability warnings and previous negative findings are preserved.

Results: `results/processed/e011_calibration/E011-20261220T084901Z/`.
PNG/SVG/PDF figures: `results/figures/phase4/P4FIG-20261220T085623Z/`, manifest-backed and not rendered in chat.

## E012 and analyst integration

`E012-20261220T085715Z` replays the real E008 screening case using a read-only source database copied into
memory. It verifies **11/11 claims**, records **37 local reference-value checks**, **21 numerical-value checks**
and **9 local spans** in {workflow['execution_seconds']:.3f} seconds, with zero network attempts and LLM calls.
The replay case stays pending; source database checksum is unchanged. This is historical deterministic replay,
not the required live LLM execution. Evidence: `results/raw/e012_offline_workflow/E012-20261220T085715Z/`.

The existing FastAPI/Jinja application now has all nine requested navigation areas, authenticated analyst
actions, viewer restrictions, request limiting, CSRF/origin checks, authenticated audit identity, bounded
offline investigation and protected case export. Displayed counts come from stored execution state. The
monitor page does not initiate live polling; synthetic and replay evidence are labelled. Original E008/E004
cases remain pending. Case decisions occur only in temporary test databases during automated tests.

Planner changes include structured reply validation, explicit untrusted-data boundaries, bounded retries,
planning deadlines, safe revision failure recovery and redacted provider failures. A duplicate claim ID can
no longer cause a rejected claim to re-enter the cleaned note. These checks do not establish universal
hallucination or prompt-injection resistance.

## Remaining work

1. Human review of `evals/e006/REVIEW.md`, followed by a genuinely independent scenario set for generalisation.
2. Configure a project-permitted free inference key locally, verify current availability and disabled billing,
   then run E010 and evaluate actual live planning, failure recovery and retrieved prompt-injection handling.
3. Configure Future AGI keys and verify hosted trace receipt in the service UI. Keep local/hosted claims separate.
4. Human decisions on the existing pending cases; no decisions were made on the user's behalf.
5. Review and approve the concrete local commit inventory. No commit or push has been performed.
6. Remote deployment, if later requested, needs separately reviewed TLS, hosting and multi-process controls.
   Larger backfills remain outside the approved download budget.

Resource states, safe local startup and reproduction commands: `docs/phase4_operations.md`.
No production readiness, validated fraud prevention or regulatory certification is claimed.
'''
    (REPO_ROOT / "docs/checkpoints/phase4_checkpoint.md").write_text(checkpoint, encoding="utf-8", newline="\n")
    print(json.dumps({"validation_manifest": run_id, "tests": tests["tests"], "checkpoint": "docs/checkpoints/phase4_checkpoint.md"}))


if __name__ == "__main__":
    run()
