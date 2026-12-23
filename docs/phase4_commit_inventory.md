# Proposed local commit inventory

**Approval pending. Nothing is staged, committed, pushed, published or deployed by this session.**

Proposed commit: `Complete Phase 3 evidence and Phase 4 offline operational validation`.

This combines preserved, previously uncommitted Phase 3 work with the Phase 4 increment: **122 files** (25 modified, 97 new).
Current full-file content totals approximately 2.52 MB, excluding this generated inventory. This is not a Git pack-size estimate.

## Audit and exclusions

- Final scan: `data/manifests/P4AUDIT-20261220T090300Z.json` and its report under `results/processed/phase4_audit/`. All proposed content existing at scan time was read by the scanner; only the scan outputs and this inventory were added afterward.
- No credential-pattern matches, restricted data paths or files over the 5 MB review threshold were flagged. Pattern scanning cannot prove the absence of every secret or private datum.
- `.env`, raw downloads, processed bulk data, SQLite state, model files and workspace test scratch remain excluded. The empty-value `.env.example` is intentionally included.
- `docs/checkpoints/` is now included after correcting the overly broad Git exclusion. Earlier reports are preserved unchanged.
- Included ledger transactions and addresses are public blockchain evidence. The official OFAC extract intentionally includes published SDN names and identifiers; it is screening-source data, not newly inferred attribution.
- E006 cases are disclosed AI-authored synthetic candidates over existing public evidence. Test passwords and analyst names are explicit fixtures, not deployed credentials.
- No new external dataset, archive or sponsored resource was acquired. Prohibited/private bulk datasets are not part of this inventory.
- Twenty-five manifests were checked in the final audit. The only two exceptions are already documented superseded E003 figure sets; current numerical and Phase 4 artifacts verify.
- Intermediate failed test reports are retained as evidence alongside the final 361-pass report. Two live-network tests remain excluded.

## Groups

| Directory / file group | Paths |
|---|---:|
| .env.example | 1 |
| .gitignore | 1 |
| CLAUDE.md | 1 |
| README.md | 1 |
| data | 15 |
| docs | 8 |
| evals | 7 |
| experiments | 11 |
| requirements.txt | 1 |
| research | 6 |
| results | 43 |
| src | 19 |
| tests | 8 |

## Exact proposed paths

New = untracked; modified = changed from the current local HEAD. Sizes are current full-file sizes, not diff sizes.

| State | Path | Bytes |
|---|---|---:|
| modified | `.env.example` | 1017 |
| modified | `.gitignore` | 319 |
| modified | `CLAUDE.md` | 10491 |
| modified | `README.md` | 11534 |
| new | `data/manifests/E005-20261219T145313Z.json` | 5991 |
| new | `data/manifests/E005-20261220T085530Z.json` | 6399 |
| new | `data/manifests/E006-20261220T084955Z.json` | 1341 |
| new | `data/manifests/E006-20261220T085102Z.json` | 1340 |
| new | `data/manifests/E006-20261220T085922Z.json` | 1340 |
| new | `data/manifests/E007-20261219T143145Z.json` | 1951 |
| new | `data/manifests/E008-20261219T144218Z.json` | 4547 |
| new | `data/manifests/E009-20261219T144510Z.json` | 7651 |
| new | `data/manifests/E011-20261220T084901Z.json` | 3488 |
| new | `data/manifests/E012-20261220T085715Z.json` | 1553 |
| new | `data/manifests/P4AUDIT-20261220T084448Z.json` | 952 |
| new | `data/manifests/P4AUDIT-20261220T090300Z.json` | 952 |
| new | `data/manifests/P4FIG-20261220T085623Z.json` | 1611 |
| new | `data/manifests/P4VALID-20261220T090236Z.json` | 1569 |
| new | `data/provenance/E007-20261219T143145Z.json` | 1487 |
| new | `docs/HANDOFF.md` | 11435 |
| modified | `docs/architecture.md` | 12822 |
| new | `docs/checkpoints/phase1_checkpoint.md` | 7431 |
| new | `docs/checkpoints/phase2_checkpoint.md` | 10482 |
| new | `docs/checkpoints/phase3_checkpoint.md` | 8116 |
| new | `docs/checkpoints/phase4_checkpoint.md` | 9031 |
| new | `docs/phase4_commit_inventory.md` | generated inventory |
| new | `docs/phase4_operations.md` | 5832 |
| new | `evals/e006/README.md` | 4489 |
| new | `evals/e006/REVIEW.md` | 1410 |
| new | `evals/e006/candidates.jsonl` | 7583 |
| new | `evals/e006/candidates.template.jsonl` | 663 |
| new | `evals/e006/expected.jsonl` | 3020 |
| new | `evals/e006/expected.template.jsonl` | 357 |
| new | `evals/e006/freeze.json` | 1030 |
| modified | `experiments/e005_hallucination_evals.py` | 32475 |
| new | `experiments/e007_ofac_sanctions.py` | 3794 |
| new | `experiments/e008_sanctions_case.py` | 7530 |
| new | `experiments/e009_backfill.py` | 7624 |
| new | `experiments/e010_live_planner.py` | 5016 |
| new | `experiments/e011_calibration.py` | 5899 |
| new | `experiments/e012_offline_workflow.py` | 3787 |
| new | `experiments/phase4_audit.py` | 4007 |
| new | `experiments/phase4_e006.py` | 5954 |
| new | `experiments/phase4_finalize.py` | 11945 |
| new | `experiments/phase4_freeze.py` | 6219 |
| modified | `requirements.txt` | 945 |
| modified | `research/DATASET_REGISTER.md` | 10143 |
| modified | `research/ai_assistance.md` | 3839 |
| modified | `research/experiment_log.md` | 20804 |
| modified | `research/limitations.md` | 11785 |
| new | `research/plotting/phase4.py` | 2838 |
| modified | `research/protocol.md` | 7147 |
| new | `results/figures/phase4/P4FIG-20261220T085623Z/FIGURES.json` | 1109 |
| new | `results/figures/phase4/P4FIG-20261220T085623Z/calibration_capacity.pdf` | 20155 |
| new | `results/figures/phase4/P4FIG-20261220T085623Z/calibration_capacity.png` | 107038 |
| new | `results/figures/phase4/P4FIG-20261220T085623Z/calibration_capacity.svg` | 67925 |
| new | `results/processed/e005_hallucination_evals/E005-20261219T145313Z_summary.json` | 3881 |
| new | `results/processed/e005_hallucination_evals/E005-20261220T085530Z_summary.json` | 4235 |
| new | `results/processed/e007_ofac_sanctions/E007-20261219T143145Z/xbt_addresses.json` | 130044 |
| new | `results/processed/e011_calibration/E011-20261220T084901Z/block_results.json` | 953290 |
| new | `results/processed/e011_calibration/E011-20261220T084901Z/protocol.json` | 1471 |
| new | `results/processed/e011_calibration/E011-20261220T084901Z/summary.json` | 6659 |
| new | `results/processed/phase4_audit/P4AUDIT-20261220T084448Z.json` | 18415 |
| new | `results/processed/phase4_audit/P4AUDIT-20261220T090300Z.json` | 31253 |
| new | `results/processed/phase4_validation/P4VALID-20261220T090236Z/source_checksums.json` | 11344 |
| new | `results/processed/phase4_validation/P4VALID-20261220T090236Z/summary.json` | 1517 |
| new | `results/raw/e005_hallucination_evals/E005-20261219T145313Z/scenario_results.json` | 44761 |
| new | `results/raw/e005_hallucination_evals/E005-20261220T085530Z/scenario_results.json` | 44471 |
| new | `results/raw/e006_phase4/E006-20261220T084955Z/predictions.json` | 21762 |
| new | `results/raw/e006_phase4/E006-20261220T084955Z/summary.json` | 2425 |
| new | `results/raw/e006_phase4/E006-20261220T085102Z/predictions.json` | 21962 |
| new | `results/raw/e006_phase4/E006-20261220T085102Z/summary.json` | 2516 |
| new | `results/raw/e006_phase4/E006-20261220T085922Z/predictions.json` | 21960 |
| new | `results/raw/e006_phase4/E006-20261220T085922Z/summary.json` | 2516 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/CASE-617123-sanctions_screening-5ed4bd.json` | 63038 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/CASE-617123-sanctions_screening-5ed4bd.planner_log.json` | 3325 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/CASE-617123-sanctions_screening-5ed4bd.txt` | 4952 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/audit_log.json` | 396 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/request_log.json` | 5585 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/signal.json` | 4694 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/summary.json` | 2451 |
| new | `results/raw/e008_sanctions_case/E008-20261219T144218Z/trace.json` | 3391 |
| new | `results/raw/e009_backfill/E009-20261219T144510Z/request_log.json` | 12308 |
| new | `results/raw/e009_backfill/E009-20261219T144510Z/signals.json` | 61631 |
| new | `results/raw/e009_backfill/E009-20261219T144510Z/summary.json` | 5610 |
| new | `results/raw/e012_offline_workflow/E012-20261220T085715Z/investigation.json` | 92054 |
| new | `results/raw/e012_offline_workflow/E012-20261220T085715Z/summary.json` | 711 |
| new | `results/raw/phase4_tests/auth-regression.xml` | 37524 |
| new | `results/raw/phase4_tests/baseline.xml` | 47427 |
| new | `results/raw/phase4_tests/final.xml` | 40736 |
| new | `results/raw/phase4_tests/full.xml` | 39634 |
| new | `results/raw/phase4_tests/targeted.xml` | 9342 |
| new | `results/raw/phase4_tests/verified.xml` | 40109 |
| new | `results/raw/tracing_checks/2026-12-19T144906.882Z.json` | 264 |
| new | `results/raw/tracing_checks/2026-12-20T085626.155Z.json` | 264 |
| modified | `src/agents/investigator.py` | 28369 |
| modified | `src/agents/tools.py` | 9286 |
| modified | `src/agents/verification.py` | 22290 |
| modified | `src/cli.py` | 13370 |
| modified | `src/compliance/cases.py` | 4314 |
| new | `src/connectors/addresses.py` | 2737 |
| modified | `src/connectors/bitcoin_raw.py` | 8954 |
| new | `src/connectors/ofac.py` | 9484 |
| new | `src/detection/screening.py` | 4505 |
| new | `src/evaluation/investigation.py` | 2320 |
| modified | `src/llm/providers.py` | 7042 |
| modified | `src/monitoring/monitor.py` | 8249 |
| modified | `src/observability/tracing.py` | 8136 |
| new | `src/pipeline.py` | 4019 |
| modified | `src/state.py` | 6100 |
| new | `src/ui/__init__.py` | 22 |
| new | `src/ui/app.py` | 16009 |
| new | `src/ui/dashboard.py` | 11609 |
| new | `src/ui/security.py` | 5399 |
| modified | `tests/fixtures/fetch_fixtures.py` | 3653 |
| new | `tests/test_addresses.py` | 3106 |
| new | `tests/test_phase3_tools.py` | 3229 |
| new | `tests/test_phase4.py` | 10116 |
| modified | `tests/test_provenance.py` | 1891 |
| new | `tests/test_screening.py` | 12667 |
| modified | `tests/test_signals.py` | 7464 |
| new | `tests/test_ui.py` | 4606 |

Approval authorizes a local commit only. It does not authorize pushing, publishing, deployment, paid inference, sponsored-credit use or a larger backfill.
