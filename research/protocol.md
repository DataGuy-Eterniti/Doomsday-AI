# Research protocol

Version 1.0 · 2026-12-19 (Phase 1). Any change to hypotheses or primary metrics after data has been seen is
recorded in the changelog at the end with a reason.

## Research questions

- **RQ1 (instrument validity).** Under which data conditions do Benford digit tests give reliable conformity
  judgements, and how should a production system gate them?
- **RQ2 (incremental value).** Do Benford-derived features improve illicit-activity detection *beyond* a baseline
  of standard transaction features, under a controlled comparison?
- **RQ3 (evidence fidelity).** Can an autonomous investigation agent produce reports whose factual claims
  (txids, amounts, block heights) are verifiably correct, measured with Future AGI evaluations?
- **RQ4 (operational).** Can the system ingest live activity through existing infrastructure within $0 compute,
  with bounded and auditable access?

## Hypotheses

- **H1 (RQ1).** χ² goodness-of-fit is over-powered at large n (it rejects substantively conforming data), and MAD
  conformity bands are unreliable at small n. *Phase 1 status: supported on simulated controls (E003).*
- **H2 (RQ2).** Adding Benford features to a baseline anomaly or classification model yields a statistically
  significant gain in PR-AUC on held-out labelled data. *Null: no gain.* We treat a null result as a legitimate,
  reportable outcome.
- **H3 (RQ3).** Validating txid matching (canonicalisation plus format checks) agrees with ground truth more
  often than naive exact string matching on realistic agent output errors. *Phase 1: supported on 8 hand-built
  probes (E001). Not yet a statistical estimate.*

## Planned controlled comparison for H2 (Phase 2)

- **Data.** A public labelled illicit or licit transaction dataset (candidates are in datasets.md; licence must be
  verified first). Splits are temporal, with no future leakage.
- **Arms.** (A) baseline features; (B) A plus Benford features computed over each entity's or time-window's amounts;
  (C) B with shuffled Benford features (placebo control); (D) Benford features only.
- **Models.** CPU only: logistic regression, Isolation Forest (unsupervised) and gradient boosting.
  Hyperparameters are fixed before test evaluation.
- **Metrics.** Primary: PR-AUC on the test split. Secondary: recall at a fixed false-positive rate, calibration.
- **Statistics.** Bootstrap 95% confidence intervals (≥ 1,000 resamples) for the B − A difference, plus seeds × 5.
  Applicability gating is applied per window, and windows that fail are encoded as missing, never as zero.
- **Success criterion.** H2 is supported only if the B − A confidence interval excludes 0 *and* B beats C.

## Reporting rules

- Report every arm and metric, including those that do not favour the hypothesis.
- No tuning on the test split.
- Every number in the submission must trace to a manifest that verifies.

## Changelog

- 2026-12-19 v1.0: initial protocol. E003 calibration evidence motivated `SMALL_N_MAD_UNRELIABLE = 1000`. This is
  a library-reporting rule, not a change to any hypothesis.
