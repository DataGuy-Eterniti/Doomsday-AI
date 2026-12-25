# Limitations, threats to validity and negative findings

## Negative findings (reported as results, not hidden)

1. **Raw Bitcoin output values do not conform to Benford's Law** (E003: first-digit MAD 0.0196, n = 51,561). The
   nonconformity persists after removing the 10 most frequent amounts, varies strongly between blocks
   (MAD 0.010–0.057), and differs by script type. *Implication:* pooled Benford tests on raw on-chain amounts
   would flag essentially every block. A useful anomaly signal must compare against an **empirical baseline**
   (per script type, entity or time window), not against the theoretical Benford curve alone. This changes the
   Phase 2 feature design.
2. **Nigrini MAD bands are unreliable at small n.** On exactly Benford simulated data, 91% (n = 100) and 32.5% (n = 300)
   of samples were labelled "nonconformity" (E003). The library now warns below n = 1,000.
3. **χ² is over-powered at large n.** It rejected a near-Benford lognormal (population MAD ≈ 0.0034) in 99% of
   replicates at n = 30,000. A significant χ² on large data is not, by itself, a meaningful finding.
4. **The Future AGI `equals` metric gives a false match on case-sensitive identifiers by default.** A lower-cased
   Base58 address scored 1.0 (E001). It also gives a false miss on whitespace-padded but correct references.
   *Mitigation:* use `case_sensitive=True` for case-sensitive identifiers, and use the canonical txid matcher for txids.
5. **Two E003 runs were superseded** after figure fixes. They are kept and listed in `data/manifests/SUPERSEDED.json`.

6. **Future AGI local hallucination metrics do not separate good from bad case notes on whole-note text** (E005).
   `faithfulness`, `groundedness`, `hallucination_score` and `claim_support` (engine `local`, kit 0.3.8) flagged all
   30 notes, including all 13 correct or abstaining notes. Post-hoc AUC was 0.48–0.66. Two harness choices help:
   giving evidence as prose sentences, and scoring only the claim sentences. Then faithfulness catches wrong
   numbers (6 of 6 planted numeric errors scored 0.0). It still misses a correct number attached to the wrong field
   (R14) and "proves" overclaiming (R15), and it scores 3/10 correct notes 0.0.
   *Implication:* these metrics cannot gate case notes. The deterministic verifier does.
7. **Verifier v1 missed two hallucination types** (E005): right number, wrong field; and overclaiming certainty.
   Both are fixed in v2 and covered by regression tests.
8. **The first live end-to-end run produced no ALERT** (E004-20261219T141541Z), so no case was opened. The
   agent stage was shown on live data only through an explicitly labelled demonstration case on a NORMAL signal
   (E004-20261219T141723Z).

9. **The empirical signals alert far too often for production triage** (E009). 7 of 25 evaluable consecutive
   blocks (28%) raised at least one ALERT, and `empirical_digit_profile` fired on 16% of blocks despite a 99.9%
   bootstrap bound. A 5–8 block rolling baseline does not capture normal variation. Results also depend on the
   window (block 980793 flipped from NORMAL to ALERT). The synthetic false-alert test in `tests/test_signals.py`
   passes, so synthetic calibration did **not** transfer to real blocks.
10. **The official OFAC list contains a non-Bitcoin id labelled XBT** (E007): `TUCsTq7…` (SDN uid 45404),
    TRON-format. It is reported in the extract and excluded from screening.

## Limitations of Phase 1 evidence

- **Small temporal window.** Six consecutive blocks (roughly 1 hour at the 10-minute target, on 2026-12-19). This is not
  representative of seasonal, weekly or market-regime variation.
- **Single API provider.** The Esplora instance is a third-party service. Cryptographic verification removes the need
  to trust its block *content*. Availability is still a dependency, and the `mempool.space` fallback was unreachable
  from this network.
- **Fee sample is small and likely biased.** Only the first 50 transactions per block (300 total). Miners typically
  order transactions by ancestor fee rate, so these positions probably over-represent high-fee transactions. It is not
  representative of all fees.
- **E001 probes are hand-built** (10 cases). They characterise metric behaviour and do not estimate accuracy on a
  population of agent outputs.
- **No ground-truth labels yet.** Nothing in Phase 1 measures crime-detection performance. RQ2/H2 remain untested.
- **Amounts are in satoshis.** Benford results on fiat-denominated amounts (BTC × price) may differ. This has not been
  tested.
- **Script-type labels** come from our classifier. They agree with Esplora on all 799 outputs in the enriched sample
  plus one targeted p2a check, but rarer types (bare multisig, nonstandard) have not been cross-validated.
- **Thresholds.** The recommended-n values (1,000 / 1,000 / 3,000) and the 5% duplication and 10% exclusion warning
  levels are project heuristics informed by the literature. Only the Cochran minimums are derived. The 1,000 threshold
  for first-digit MAD now has calibration support. The others do not yet.

## Threats to validity for later phases

- **Label leakage and temporal leakage** in illicit-transaction datasets. Temporal splits are mandatory.
- **Dataset licence restrictions** may prevent redistribution of derived artefacts.
- **Base-rate effects.** Illicit activity is rare, so precision at operational thresholds must be reported, not only
  AUC.
- **Ethics.** Pseudonymous data can sometimes be re-identified. We store no addresses in Phase 1, and outputs are
  framed as anomaly indicators that need human review.

## Limitations of Phase 2 evidence

- **E005 is small and author-built.** 30 scenarios were written by the same author who then fixed the verifier after
  seeing the v1 misses. The result shows the fixes work on these planted cases. It does not show that the verifier
  generalises. A held-out set written by someone else, plus real LLM-generated notes, is still needed.
- **No LLM-planned investigation has run yet.** No free-tier key is configured, so every agent run so far uses the
  deterministic planner. The LLM planner (Groq or Gemini, OpenAI-compatible) is covered only by offline tests with
  scripted responses.
- **Future AGI tracing is not verified.** Without FI keys it is a no-op. `init_tracing` reports `configured` only
  after `register()` succeeds, and even then `export_verified` stays false until spans are seen in the Future AGI UI.
- **The field-binding and overclaiming checks are English keyword heuristics.** A number is bound to the nearest
  field word within 30 characters in the same sentence. Paraphrases outside the lexicon (for example "miner reward"
  for a fee) are not bound. Such numbers are still checked against the cited values, just not against field meaning.
- **Signals use a short rolling window** (5–8 blocks, about 1 hour). Rare-but-legitimate patterns (exchange batch
  payouts, pool payouts) can look anomalous. The repeated-amount signal needs the count to exceed every reference
  maximum, which trades recall for fewer false alarms. Detection performance against labelled crime is still
  **untested** (BitcoinHeist deferred).
- **Address history is shallow.** `fetch_address_history` uses address stats plus the newest 25 confirmed
  transactions. High-activity addresses (for example one with over 1 million transactions in E004) are summarised,
  not traced.
- **No reorg handling** beyond waiting for 6 confirmations and a prev-hash continuity check. A continuity break
  stops ingestion and is recorded. It is not repaired automatically.

## Limitations of Phase 3 evidence

- **Screening coverage is partial on the input side.** Raw blocks do not carry the spent outputs' addresses.
  Inputs are screened only where prevouts were fetched: one 25-transaction page in E008, and whatever the agent's
  `fetch_tx` and address-history calls return. Output screening covers every output with a standard address.
  Coverage is recorded in every screening signal.
- **Exact-match screening only.** There is no clustering, no change-address heuristics and no multi-hop exposure.
  A transaction one hop from a listed address is not a hit.
- **Listing dates are unknown.** The classic SDN XML has no designation dates, so a hit may predate the listing
  (E008's block 617123 is from 2020). Every screening note states this.
- **The list is a point-in-time snapshot** (published 12/18/2026). Re-run E007 to refresh it. Screening always records
  the list version used.
- **The E008 case uses the deterministic planner.** The "real case" requirement is met for the pipeline, but not yet
  with an LLM planner.
- **The analyst UI has no authentication.** The analyst name is free text. Use it on localhost only; add
  authentication and identity before any deployment.
- **The backfill pilot is 30 blocks (about 5 hours of chain time).** The alert rates are not a population estimate.
  The full ~500-block run needs approval (about 1.0 GB).
- **Address derivation** (`src/connectors/addresses.py`) is checked against real Esplora values for P2PKH, P2SH,
  P2WPKH, P2WSH and P2TR, plus BIP vectors. Rarer forms (witness v2+, bare multisig) get no address.
# Phase 4 limitations — 2026-12-20

- Acceptance remains incomplete: no genuine live LLM execution, no verified hosted trace receipt, and no
  independent human-reviewed evaluation. User instructed offline continuation while credentials are absent.
- E006 is AI-authored. Its 9/10 to 10/10 before/after result is a provisional regression comparison, not an
  independent accuracy estimate. It primarily evaluates static notes; H10 acceptance alone does not establish
  live model prompt-injection resistance. Scripted tests establish tool permission boundaries only.
- The current-financial-state guard is a conservative lexical rule, not a general temporal reasoning proof.
- Local Future AGI NLI metrics use a word-overlap fallback because the optional model is unavailable. They
  remain unsuitable as the sole gate. E006 H01 text context was derived from the candidate's independently
  source-verified claim; its local overlap score is not independent corroboration.
- An SDK metadata fetch was attempted before the first E006 prediction-loop network blocker and failed in
  the environment. The report's zero attempts applies to its blocked prediction loop. Subsequent runs disable
  the SDK metadata fetch with `LITELLM_LOCAL_MODEL_COST_MAP=True`. No successful download occurred.
- E011 has only 30 previously seen, correlated blocks. Alert rate is not false-positive rate. Longer baselines
  have fewer eligible blocks; compare matched chronological subsets. Amount and repetition features remain
  pooled across script types and can respond to cohort mix. No labelled sensitivity/specificity is established.
- UI authentication uses HTTP Basic on loopback and environment-held credentials; remote exposure requires
  a separate reviewed TLS deployment. In-memory request limits and investigation locking assume one process.
  Public routes expose only a restricted landing page and health. No public inference is available.
- The UI performs historical investigations only. It does not start live monitoring. Original cache timestamps
  are preserved; historical verification is not a live source refresh. E012 uses an isolated in-memory copy.
- Planner deadlines bound admission of new calls and retry delays, but synchronous HTTP timeouts do not
  provide a hard cancellation guarantee for every pathological transport behavior.
- Original before-run verifier source was not separately snapshotted; frozen inputs, preserved outputs and
  the documented fix support the comparison, but are not a fully frozen executable environment.
- E013 (BitcoinHeist) is a retrospective benchmark on address-day records from 2011–2018, not live
  transactions. "White" means not known ransomware, not verified legitimate. Repeated addresses within a
  year make records dependent. 2018 has 1 labelled positive, so that fold is descriptive only. The run happened
  on Kaggle; its evidence folder uses the notebook's own manifest format, not `src.provenance` run manifests.

## E014 assertion checks (2026-12-23)

- The assertion checker is rule-based. It covers the categories and phrasings in `src/agents/assertions.py`. New
  paraphrases outside those patterns can still pass. The 34/34 result comes from an author-coupled set, not
  independent text.
- Benign alternative explanations ("consistent with batch payouts") are rejected unless they are phrased as limits.
  This is deliberately conservative and may remove useful analyst context.
- Entity names are matched to verified SDN names by prefix. Similar names (for example a parent and a subsidiary)
  could be accepted or rejected incorrectly.

## E015 live reliability (2026-12-24)

- On the free tier, the live LLM agent produced a verified case with its own narrative in 5 of 12 investigations. The
  deterministic workflow passed 10/10 and was about 15 times faster. The LLM's added value is the narrative, not
  reliability.
- 4 of 12 LLM investigations fell back after a provider failure whose cause was not recorded (logging since fixed).
- Control signals were opened as analyst-review cases rather than marked as insufficient evidence in both arms.
- n = 22 investigations on 10 targets from two historical windows; no independent human-written scenarios.

## E017 taxonomy and E018 replay (2026-12-24)

- The E015 provider-timeout diagnosis is inferred from timing: each failure came exactly 60 s after the previous log
  entry. The error text was not recorded in E015.
- The identifier guard only accepts identifiers that appear verbatim in the signal or in an observation. If a needed
  identifier is only in a truncated observation, the guard rejects it and the agent must work with less.
- The decision policy overrides the planner for non-alert signals. It encodes a rule ("a non-alert supports no
  finding") and does not measure judgement.
- The E018 replay is non-adaptive, and 7 of its 12 LLM outcomes depend on stand-in replies. It validates mechanics
  only; live behaviour is untested until the approved E018 run.
- Only one unused ALERT exists in the recorded windows. E018's unseen-target set is therefore mostly controls, and
  sanctions coverage is still a single block (617123).
- E017 classes and E018 criteria were written by the same AI tool that wrote the fixes. They are not an independent
  evaluation.
- Your local `.env` sets `LLM_TIMEOUT_S=60`. The E018 runner sets the timeouts from the frozen protocol, but other
  commands still use the `.env` value until it is changed to 110.

## E018 live run (2026-12-24)

- The frozen `no_anomaly` outcome ignores verification. Both NORMAL LLM controls failed narrative verification but
  counted as successes, so the strict LLM success is 11/18 (61%), below the 2/3 target that the frozen definition
  reports as met (13/18).
- Revision is weak: it fixed 2 of 8 failed narratives. The 3 runs where the revision reply had no usable note are not
  a taxonomy class yet (they show as verification_rejected only).
- One fallback came after three consecutive provider timeouts. A slow free tier can still defeat bounded retries.
- The LLM arm is about 20 times slower than the deterministic workflow, and its own claims verify 10/57. Its
  contribution is the narrative, which the verifier must keep checking.

## E019 offline analysis and corrections (2026-12-24)

- The revision improvements are tested offline only. The simulated narratives show the feedback can be followed in a
  way that passes the unchanged verifier; whether the free-tier model follows it is unknown until the E019 live run.
- The 9 E019 regression targets informed the fixes, so their results measure regression, not generalisation. No
  unused alert remains in the local data: held-out alerts need a new E009 backfill (about 48 MB), and without it
  E019's held-out stratum contains only controls.
- E019 is small (16 LLM investigations at most), so its revision criterion (B4) is reported as not assessable
  if fewer than 4 first verifications fail. Its criteria were written by the same AI tool that wrote the fixes.
- The timeout analysis treats stalls as censored at the attempt timeout. It assumes a stalled attempt stays stalled
  for a longer timeout (supported by E015: 0 of 5 finished within 60 s), and it cannot tell whether the triple stall
  in E018 would have recovered with a longer completion budget.
- The verifier rejects crime and sanctions-violation terms even when negated ("no sanctions violation indicated").
  This is deliberate and unchanged, and the revision feedback now says so. It does mean some honest negative
  statements are rejected.
- In both NORMAL E018 controls, the LLM described a different signal of the same block ("an amount_outliers alert")
  as if it were the signal under review. Outcome v2 now classes such notes as verification failures when the
  verifier flags them. A wrong-signal description that the verifier does not flag would not be caught.
- Re-running `experiments.e018_corrected_agent replay` now uses the E019 revision code, so it would not reproduce
  the E018 replay manifest exactly. The recorded E018 results are unchanged and remain the reference.

## Product refinement and Future AGI preparation (2026-12-24)

- Hosted Future AGI tracing and evaluation remain **undemonstrated**. E020 is prepared but has not been run. The
  workspace says so, and every evaluation it shows is local.
- E020 re-emits a recorded investigation as a replay. Its trace shows real recorded steps, but not a fresh live
  investigation; span attributes mark it as a replay and carry the original timings.
- One hosted evaluation pair (rejected vs corrected) is a demonstration of the integration, not a measurement of
  hosted-evaluator accuracy. Agreement with the deterministic verifier would need the larger E016 set.
- The workspace search is a substring match over stored cases, blocks, signals and claim references. It is not a
  full-text index and covers only the databases loaded at start-up.
- Responsive layout was checked by exact-viewport screenshots (1920, 1440, 1366, 820, 390 px) and a scripted overflow
  check in headless Edge only. It has not been tested on physical devices, other browsers or with a screen reader.
- The public read-only demo is a design (`docs/public_demo.md`). The static exporter it describes is not written.

## E020 hosted run (2026-12-24)

- The deterministic narrative check accepts a sanctions-status sentence ("No OFAC SDN match was found ...") with no
  verified screening claim behind it. Found by the hosted evaluator in E020; not fixed yet (E021).
- E020 gave the hosted evaluator only the verified claims as context. Its Fail on the revised note mixes a real
  citation gap with missing context. Two evaluations are a demonstration, not a measurement of evaluator accuracy.
- Trace receipt and credit consumption depend on a human reading the Future AGI UI; neither is confirmed yet.
  Developer-plan trace retention is 14 days, so the trace must be checked before about 2027-01-07.

## E021-E024 (2026-12-24)

- The E021 screening rules have about 5 likely false positives in 140 stored notes, for example sentences that
  mention sanctions only to say a signal is not a sanctions hit. They are deliberately strict and were not re-tuned.
- 12 final notes that passed the old verifier are now flagged. Earlier pass rates were measured with the weaker rules
  and are not comparable with any rate measured after E021.
- The hosted `detect_hallucination` evaluator passed "No sanctions violation indicated." given complete context. It
  cannot be the only gate for compliance wording.
- E021's hosted part is two evaluations on one case. It shows a context effect on one sentence; it does not measure
  evaluator accuracy.
- The interrupted E024 attempt used an unknown share of its authorized budget (at most 12 NVIDIA calls, 2 hosted
  evaluations). Any re-run counts against the same authorization unless the owner decides otherwise.
- E022 has no independent labels until a human fills the label sheet; agreement with the deterministic labels alone
  is author-coupled. E023 positives are simulated and written by the same author as the regex baseline.
- The static export banner and link check are tested offline; the exported site has not been deployed or
  reviewed by a person.

## Manifest integrity: superseded E003 runs (checked 2026-12-24)

- `E003-20261219T131816Z` and `E003-20261219T132053Z` fail re-hashing on 12 figure files each (4 figures x
  PNG/SVG/PDF). Cause: all three E003 runs wrote figures to the same paths in `results/figures/`, and the third run
  (`E003-20261219T132228Z`, current) overwrote them after a layout fix. Every other artefact of the two runs still
  verifies, and their numeric results match the current run. Git never held the earlier figure bytes, so they cannot
  be restored. The manifests are kept unchanged. `python -m src.cli verify-manifests` lists them as documented
  superseded runs and fails only on unexplained mismatches. Later experiments write figures under run-specific
  paths or record them in a single current run.

## Final validation (2026-12-24)

- The E023 comparison with the Future AGI SDK local scanner was chosen after the protocol was frozen. It is
  exploratory, and it is not evidence about Future AGI's hosted guardrails.
- On GitHub Pages the demo can carry a CSP only as a meta tag. `frame-ancestors` and `X-Frame-Options` cannot be
  set, so the pages could be framed by another site. They have no forms or actions.
- The likely E022 labeller is the project owner, who has seen earlier verifier results. The labels are independent of
  the automated methods' predictions on these items, but not of the project.
- The E024 ledger counts attempt 1 at its upper bound until it is reconciled from the provider dashboards. If less
  was spent, the true remaining budget is larger than recorded.

## Added 2026-12-24 (final experimental validation)

- **E023 hosted injection check:**
  - 36/40 recall rests on 40 simulated attacks.
  - Paraphrased recall is 16/20 with a 95% interval of 58–92%, and four paraphrases passed.
  - Overall recall equals the pre-registered H1 threshold (0.90) exactly, so one more miss would fail it.
  - The analysis that first reported H2 as failed had a falsy-zero fault (superseded, fixed).
- **E024 attempt 1** remains unreconciled: its NVIDIA, trace and evaluation usage is unknown, and it is counted at
  the upper bound.
- **Future AGI credit balance:** never read from the account. Only the published Developer-plan terms (hard cap, no
  overage) and the per-run list price were checked.
- **E024 attempt 2:** the fresh live note failed both verifiers. One fresh run is not a reliability measurement.
- **GitHub Pages:** cannot send anti-framing headers; `.nojekyll` is not uploaded by upload-pages-artifact v5
  (no effect on an Actions deployment).

## Added 2026-12-24 (interactive product upgrade)

- **Evidence-bound narratives (E025):**
  - Validated offline on deterministic notes only. No fresh LLM narrative has been tested under the bound
    rules yet.
  - The compiled fallback guarantees a bound note, but it is not an LLM narrative success, and it is reported
    separately.
  - Binding is lexical: it checks citations, numbers and identifiers, not meaning.
- **Runtime injection guard:**
  - In this build it is local-regex-only. E023 measured 18/20 direct and 0/20 paraphrased recall for this
    screen, so paraphrased injections pass it.
  - The hosted Future AGI check is implemented behind a ledger but has not been run at runtime.
  - The guard screens free text only. Structured fields go to the model unscreened; they carry no instructions
    but could still be wrong data.
- **Bounded live mode:**
  - Tested offline with a scripted provider only.
  - The E010 sanctions case cannot be run on recorded evidence (3 of its screened transactions were cached),
    so the only live target is the E024 signal.
  - On free hosts with ephemeral disks, the budget ledger would reset at restart.
- **Hosting:** the Hugging Face docs say Docker Spaces need a paid plan to create. Render free has 512 MB RAM
  (memory not measured for this app) and may restart at any time.
- **Replay UI:** it shows recorded steps with their recorded timing gaps compressed to 0.6–2.4 s. It is a replay,
  not a live run.

## Added 2026-12-25 (Phase 7)

- **The local injection screen misses paraphrased injections.** E026 withheld 0/6 simulated paraphrases (E023:
  0/20). Without the hosted check, the runtime guard is only a pattern screen, and its status says so. The hosted arm is untested at runtime.
- **E026 is author-coupled and small.** The simulated injections were AI-written for the test. Bitcoin tool output
  holds little real third-party free text, so only 14 benign items reach the free-text screen. A false-withholding
  rate of 0/14 does not show that the rate is low in general.
- **The guard sees text only after a tool returns it.** It controls what the model reads. It does not protect
  other consumers of raw evidence. The analyst still sees the raw text, by design.
- **E027 spans are not decision times.** They measure the agent's recorded work, mostly on stored evidence, and
  leave out human review. No manual baseline exists.
- **E025 live and E022 remain unrun.** E025 needs approval. E022 needs independent human labels and then approval.

## Added 2026-12-25 (Phase 8)

- **The evidence-bound LLM narrative has not passed live.** In the one E025 run, the draft and 2 revisions failed
  citation binding; the final narrative is the compiled fallback. One run is not a reliability estimate.
- **The runtime guard misses paraphrased injections even in hosted mode.** E026: 0/6 caught by local and hosted
  together; E023's 16/20 hosted result did not transfer to single-field runtime screening.
  - Each hosted check adds about 3 s per free-text field.
  - Hosted mode is not active by default.
  - E026 is small and its paraphrases are AI-written.
- **No live investigation was run with the hosted guard.** Runtime protection inside a working investigation was
  shown only for the local screen.
- **Mobile layout was checked at 520 px.** Headless Edge clamps narrower windows, so 390 px was not verified.
- **Remaining credit balances were not read.** Neither the Future AGI nor the NVIDIA balance is visible to the code,
  and the Future AGI dashboard has not been checked by a person.
