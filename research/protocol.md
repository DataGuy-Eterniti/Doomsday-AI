# Research protocol

## Phase 4 amendment (2026-12-20)

- E006 is now an AI-authored **provisional challenge set**, explicitly authorized by the user. Expected labels
  were frozen before execution (`evals/e006/freeze.json`) and are loaded only after predictions are persisted.
  It is not independent generalisation evidence. Human review remains pending. A later repeat after a fix is
  a regression comparison on the same frozen set, not a new held-out result.
- E006 tests candidate-note verification, including simulated conflicting responses and source outage.
  Live-agent decision quality and injection resilience cannot be inferred from these scores.
- E011 declares fixed alternatives and a chronological comparison in its saved protocol before computation.
  All blocks had previously appeared in E009, so both partitions are exploratory, not untouched validation.
  No production threshold was selected. E006 is never used for anomaly calibration.
- Review-capacity projections assume one case per alerted block, 144 blocks/day, 15 minutes/case and 360
  analyst minutes/day. These are explicit planning assumptions, not observed operational throughput.
- Source numerical evidence and earlier negative results are preserved. Local SDK results never imply hosted
  tracing. No live inference, new data download, sponsored credit or personal expenditure is authorized here.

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

- **Data.** A public labelled illicit or licit transaction dataset (candidates are in DATASET_REGISTER.md; licence must be
  verified first). Splits are temporal, with no future leakage.
- **Arms.** (A) baseline features; (B) A plus Benford features computed over each entity's or time-window's amounts;
  (C) B with shuffled Benford features (placebo control); (D) Benford features only.
- **Models.** CPU only: logistic regression, Isolation Forest (unsupervised) and gradient boosting.
  Hyperparameters are fixed before test evaluation.
- **Metrics.** Primary: PR-AUC on the test split. Secondary: recall at a fixed false-positive rate, calibration.
- **Statistics.** Bootstrap 95% confidence intervals (≥ 1,000 resamples) for the B − A difference, plus seeds × 5.
  Applicability gating is applied per window, and windows that fail are encoded as missing, never as zero.
- **Success criterion.** H2 is supported only if the B − A confidence interval excludes 0 *and* B beats C.

## Hallucination-control evaluation (E005, Phase 2)

- **Question (RQ4).** Do case-note hallucinations get caught before an analyst sees them? Planted types: wrong
  amounts, wrong or non-existent txids, identifier case, missing evidence, wrong numbers, right number with the wrong
  field, overclaiming, allegations, prohibited actions, and missing uncertainty.
- **Design.**
  - 30 scenarios (10 accept, 3 abstain, 17 reject) over a real evidence snapshot.
  - Expected labels sit in a separate file from the candidates.
  - Offline replay with network blocked.
- **Systems compared.**
  - The DOOMSDAYAI deterministic verifier.
  - Future AGI local metrics (`faithfulness`, `groundedness`, `hallucination_score`, `claim_support`; `equals` with
    `case_sensitive=True` on identifiers).
- **Pre-registered decision rule.** A note is rejected by the verifier if any claim is not VERIFIED or any narrative
  flag is raised. A Future AGI metric flags a note if its score is < 1.0.
- **Post-hoc analyses (labelled as such).** AUC; prose evidence context; claims-only output.
- **Fix protocol.** Any verifier change made after seeing results is recorded as a new labelled run (before →
  after). Each change gets a regression test, and the earlier runs are kept.
- **Known threat.** The scenarios and fixes have the same author. A held-out set is required before any claim about
  generalisation.

## Operational alert rate and sanctions screening (Phase 3)

- **RQ5.** How often do the signals fire on consecutive real blocks at their pre-set thresholds?
  - Measure: per-signal ALERT counts per *evaluable* block over a contiguous backfill (E009), at `SignalConfig`
    defaults.
  - Thresholds are never tuned on the same blocks used to report the rate. A future threshold change must be
    justified on one block range and reported on a different, later range.
- **Sanctions screening.** An exact, case-sensitive address match against the newest checksum-verified OFAC SDN
  XBT extract.
  - A hit is a *screening hit for analyst review*.
  - Coverage (outputs and screened inputs) and the list version are recorded with every result.
  - The real-case demonstration (E008) selects its address by a fixed rule stated before the run: the first listed
    address in sorted order with a small history.

## Reporting rules

- Report every arm and metric, including those that do not favour the hypothesis.
- No tuning on the test split.
- Every number in the submission must trace to a manifest that verifies.

## Changelog

- 2026-12-19 v1.0: initial protocol. E003 calibration evidence motivated `SMALL_N_MAD_UNRELIABLE = 1000`. This is
  a library-reporting rule, not a change to any hypothesis.
- 2026-12-19 v1.1: added the E005 hallucination-control protocol (RQ4). It was written after the E005 v1 run, so only
  the decision rule stated in the runner before that run counts as pre-registered.
- 2026-12-19 v1.2: added RQ5 (operational alert rate) and the sanctions screening protocol. E009 is a 30-block pilot of
  RQ5, and its high rate is reported as a negative finding.
