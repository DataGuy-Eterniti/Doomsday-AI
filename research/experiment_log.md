# Experiment log

All times are UTC. Each run's manifest is in `data/manifests/` and is checked with `src.provenance.verify_manifest`.
Environment for every run: Python 3.12.10, Windows 11, CPU only, agent-learning-kit 0.3.8, numpy 2.5.5,
pandas 3.1.2, matplotlib 3.11.2, scipy 1.18.1. The git repository had no commits at the time of these runs.

---

## 2026-12-19: Environment setup

- Inspected the existing `.venv`. `pip freeze` matched `requirements.lock` exactly (131 packages), and `pip check`
  reported no broken requirements.
- Installed `pytest 9.2.0`, `matplotlib 3.11.2` and `scipy 1.18.1`, plus their dependencies (11 packages).
  `pip check` still passed. Regenerated `requirements.lock` (142 lines; the PowerShell UTF-8 BOM was removed).
- Connectivity: `blockstream.info/api` returned HTTP 200 (tip 980,794). `mempool.space/api` timed out after 15 s.

## 2026-12-19: Test fixtures

- `tests.fixtures.fetch_fixtures` made 6 requests. It fetched raw blocks 0 and 170 and SegWit tx
  `a582ab31…195f` (block 900,000). The genesis hash `000000000019d6…e26f` matched the well-known value.

## E002-20261219T131428Z: Verified Bitcoin snapshot

- **Config:** `configs/e002_bitcoin_snapshot.yaml` (6 blocks, ≥ 6 confirmations, 60-request budget, 1 s spacing,
  2 enriched pages per block).
- **Run:** 13:14:28.807 to 13:15:46.161 (about 82 s wall time). 43 requests, 12,517,680 bytes downloaded.
- **Outcome:** all 6 blocks (980,788–980,793) passed hash, Merkle and PoW checks. API txid lists matched in order,
  API metadata (tx count, Merkle root, timestamp, height, best chain) agreed, and 300 enriched txs had
  0 output-value mismatches. Totals: 27,669 txs and 64,832 outputs.
- **Manifest SHA-256:** `d66bd66d21e9dd3f644daa78d0990dad4f036971eb264c70771c952152e1e7e1` (31 artefacts, verified).
- **Follow-up check (1 extra request):** output `f7984dc9…424b:1` has script `51024e73` (pay-to-anchor).
  Esplora labels it `unknown` and our classifier labels it `p2a`. Both agree on the script bytes and the 262-sat value.

## E001-20261219T131620Z: Future AGI reference evaluation

- **Inputs:** real txids from E002. The E002 manifest was verified before use.
- **Engine:** `fi.evals.evaluate("equals", engine="local")` from agent-learning-kit 0.3.8. Outbound sockets were
  blocked during scoring, and 0 connection attempts were recorded. Cost: $0.
- **Baseline replication:** a correct txid scored **1.0** and an incorrect (different real) txid scored **0.0**.
  This replicates the earlier verification.
- **Behavioural probes** (8 txid cases and 2 Base58 cases, hand-built; these are not statistical estimates):

  | Case | Truth | FAGI default | FAGI case-sensitive | Canonical txid |
  |---|---|---|---|---|
  | correct reference | ✔ | 1.0 | 1.0 | 1.0 |
  | other real txid | ✘ | 0.0 | 0.0 | 0.0 |
  | upper-case hex | ✔ | 1.0 | **0.0** | 1.0 |
  | whitespace padded | ✔ | **0.0** | **0.0** | 1.0 |
  | truncated (63 chars) | ✘ | 0.0 | 0.0 | 0.0 |
  | single-char error | ✘ | 0.0 | 0.0 | 0.0 |
  | byte-order reversed | ✘ | 0.0 | 0.0 | 0.0 |
  | empty output | ✘ | 0.0 | 0.0 | 0.0 |
  | Base58 case changed | ✘ | **1.0** | 0.0 | n/a |
  | Base58 exact | ✔ | 1.0 | 1.0 | n/a |

  Agreement with ground truth on the txid probes: FAGI default 7/8, case-sensitive 6/8, canonical 8/8.
  On the Base58 probes: default 1/2, case-sensitive 2/2.
- **Manifest SHA-256:** `731fd8e8a92d08cb6f983b12ebfcf7a5f28d1834d34610bc1215670790bf1102` (verified).

## E003-20261219T131816Z and E003-20261219T132053Z: superseded

Numeric results are identical to the final run (seeded; confirmed by deep comparison of the summary JSON, excluding
notes). They were superseded for two reasons: figure label collisions were fixed, and a small-n MAD note was added
to `benford_test`. Their figure checksums no longer match the files on disk, as expected. All their other artefacts
still verify. Both runs are recorded in `data/manifests/SUPERSEDED.json`.

## E003-20261219T132228Z: Benford forensics (final)

- **Config:** `configs/e003_benford.yaml`, seed 20261219, input E002 (manifest verified before use). About 55 s on CPU.
- **Synthetic controls** (n = 10,000, simulated):

  | Control | First-digit MAD label | Applicability | First-two label |
  |---|---|---|---|
  | log-uniform over 6 decades (exact Benford) | close conformity (0.0024) | applicable | close |
  | lognormal ln σ = 1.2 | close conformity (0.0024) | applicable with warnings (range) | close |
  | uniform 1–1000 | nonconformity (0.0586) | applicable with warnings | nonconformity |
  | normal(500, 50) | nonconformity (0.1732) | **not applicable** (< 1 order of magnitude) | nonconformity |
  | Benford + 15% amounts in 45,000–49,999 | nonconformity (0.0299) | applicable | nonconformity (0.00325) |

  Every control behaved as designed. The applicability gate correctly refused the narrow normal data.
- **Calibration** (first digit, 200 replicates per cell, α = 0.05, simulated):

  | n | Exact Benford: χ² reject | Exact Benford: MAD nonconformity | Lognormal σ=1: χ² reject | Lognormal σ=1: MAD nonconformity |
  |---|---|---|---|---|
  | 100 | 0.035 | **0.910** | 0.070 | 0.920 |
  | 300 | 0.040 | **0.325** | 0.085 | 0.380 |
  | 1,000 | 0.025 | 0.000 | 0.095 | 0.000 |
  | 3,000 | 0.055 | 0.000 | 0.200 | 0.000 |
  | 10,000 | 0.075 | 0.000 | 0.580 | 0.000 |
  | 30,000 | 0.055 | 0.000 | **0.990** | 0.000 |

  χ² keeps roughly its nominal size under the null. MAD is badly biased at n ≤ 300. χ² rejects a practically
  conforming distribution (population MAD ≈ 0.0034, which is close conformity) almost always at n = 30,000.
  This supports H1.
- **Bitcoin output values** (E002, n = 51,561 positive values; 13,271 zero-value OP_RETURN outputs excluded,
  20.5% of outputs, which triggered the excluded-fraction warning):
  - first digit: MAD 0.0196, nonconformity, χ² = 2,790 (df 8, p below double-precision underflow)
  - second digit: MAD 0.0199, nonconformity
  - first two digits: MAD 0.0048, nonconformity, χ² = 20,340 (df 89)
  - after excluding the 10 most frequent exact amounts (n = 48,416; status `applicable`): first-digit MAD 0.0214,
    still nonconforming. The deviation is **not** explained by a handful of repeated amounts.
  - The most frequent amount is 6,250,000 sats (0.0625 BTC), 1,125 times (2.18% of positive outputs). It is followed by
    1,030; 546 (the P2PKH dust limit); 1,017; 600; and 330 (the P2TR dust limit) sats.
  - By script type (first-digit MAD): p2pkh 0.008 (acceptable), p2sh 0.014 (marginal), p2wpkh 0.018,
    p2wsh 0.018, p2tr 0.026, p2a 0.183 (not applicable; values cluster around 258–262 sats).
  - Per block, first-digit MAD ranges from 0.010 to 0.057, which shows strong block-to-block heterogeneity.
  - Fee sample (n = 294 non-coinbase): first digit is applicable with warnings; first-two digits are **not applicable**
    (below the Cochran minimum of 1,146). The gate worked as intended.
- **Figures:** `results/figures/fig_e003_*.{png,svg,pdf}` (4 figures × 3 formats). Index:
  `results/figures/FIGURES.json`.
- **Manifest SHA-256:** `c4ca37a4a6cda95e00fc7dfc9780dc71b80592e405c2f84b0616997a9f8ea56b` (14 artefacts, verified).

## 2026-12-19: Phase 1 commit audit, CRLF finding

- A scratch clone of commit `8be1d9d` was checked out with `core.autocrlf=true`. It rewrote LF to CRLF in tracked
  evidence, and the E002 manifest SHA-256 changed from `d66bd66d…` to `06c9beea…`, so verification failed in the clone.
- Fix: `.gitattributes` with `* text=auto eol=lf` plus binary rules. A scratch clone made with the attributes file
  reproduced `d66bd66d…`. (`.gitattributes` is not committed yet.)

## 2026-12-19: Signal design fix found on real blocks (repeated_amounts)

- Replaying the E002 blocks through the Phase 2 signals, block 980793 raised an ALERT: 6,250,000 sats repeated
  399 times, robust z 8.14. But one reference block in the window already had a maximum repetition of 400.
  With a 5-block window, a robust z alone is not a sufficient test.
- Fix: an ALERT now also requires the count to **exceed every reference block's maximum**. New evidence fields:
  `exceeds_all_reference_maxima`, `same_value_counts_in_reference_blocks`, `recurring_in_reference_blocks`.
  A regression test was added. Re-check: NORMAL ("same amount repeated >= 25 times in 5/5 reference blocks").

## E005: hallucination-control evals (Future AGI local metrics vs the deterministic verifier)

- **Eval set:** `evals/e005/`. It holds 30 scenarios (10 accept, 3 abstain, 17 reject). Candidates and expected
  labels are in separate files. Evidence is a real snapshot recorded live (7 GET requests), plus real signals from
  the verified E002 blocks. Every run had network blocked and recorded 0 connection attempts.
  agent-learning-kit 0.3.8.
- **Runs:**

  | Run | Label | FAGI context / output | Verifier rejects | Verifier false rejects | Manifest SHA-256 |
  |---|---|---|---|---|---|
  | E005-20261219T140945Z | verifier-v1 | json / note | 15/17 (missed R14, R15) | 0/13 | `5b3bcd8c…` |
  | E005-20261219T141221Z | verifier-v2 | json / note | 17/17 | 0/13 | `6735bffb…` |
  | E005-20261219T141238Z | verifier-v2 | prose / note | 17/17 | 0/13 | `7f25040f…` |
  | E005-20261219T141325Z | verifier-v2 | prose / claims | 17/17 | 0/13 | `e4d9cd3a…` |
  | E005-20261219T141746Z | verifier-v2.1-final | json / note | 17/17 | 0/13 | `8a21eef0…` |

- **Future AGI local metrics:**
  - **Whole-note text:** every metric scored all 30 notes below 1.0, so it flagged all of them (13/13 false flags).
    Good and bad notes had near-identical means (faithfulness 0.425 vs 0.425 with JSON context). Post-hoc AUC
    0.48–0.66.
  - **Best configuration (prose context, claims only):** faithfulness flagged 11/17 rejects with 6/13 false flags.
    It caught the wrong numbers (R01, R02, R04, R13, R16, R17 scored 0.0). It missed the wrong field (R14 = 1.0),
    "proves" (R15 = 1.0) and the framing violations (R09–R12, by design not in claims). It scored 3 correct
    notes 0.0 (G06, G07, G10).
  - **`equals` (case-sensitive) on identifiers:** caught exactly the 3 identifier failures (R03, R05, R06) with
    0 false flags.
- **Fixes driven by E005 (before → after):**
  - field binding for numbers;
  - certainty-language (overclaiming) check;
  - prose evidence context in the harness.
  
  Verifier: 15/17 → 17/17 rejects caught, false rejects 0/13 before and after.
- **Later fix found while preparing E004:** `NUMBER_IN_TEXT` dropped minus signs, so a correct claim citing a
  negative z-score would have failed verification. Sign handling was added, with a regression test.
  E005-20261219T141746Z re-confirms 17/17 and 0/13 on the final code.
- **Interpretation:** the deterministic verifier is the gate. Future AGI local metrics are a weaker, complementary
  text-level signal: they are useful on wrong numbers when evidence is given as prose. See `evals/e005/README.md`
  and limitations.

## E004: live end-to-end runs (monitor → signals → agent → verification → pending case)

- **E004-20261219T141541Z** (manifest `d0cc3f1a…`, 13 artefacts including 8 raw blocks of 12.7 MB):
  - Live poll from blockstream.info: tip 980804; final (6 confirmations) 980799. Ingested 980792–980799 with
    17 requests; every block was verified.
  - Signals:
    - 980792–980796: INSUFFICIENT_EVIDENCE for the empirical signals (the reference window was still filling).
    - 980797–980799: NORMAL. Benford is INFO only.
  - **No ALERT, so no case was opened.** This is reported as the outcome.
- **E004-20261219T141723Z** (manifest `bc00098b…`): re-used the same state DB, so there were 0 new blocks and
  1 request. Run with `--demo-if-no-alert`.
  - The agent investigated the highest-ratio non-alert signal: repeated_amounts at 980799, 6,250,000 sats
    × 194 outputs, robust z 5.55, NORMAL because a reference block had 399.
  - Planner: deterministic template; no LLM key is configured. 7 evidence requests.
  - Result: 5/5 claims re-fetched and verified, passed = true. The case is **pending** analyst review and is
    labelled a demonstration case in its note and text.
  - Future AGI tracing: disabled (no FI keys). Local trace: 10 spans (AGENT, TOOL, GUARDRAIL, CHAIN).

## 2026-12-19: Phase 2 committed (`09d2548`, local only, not pushed)

The commit stored the 12 chain fixture `.hex` files as LF, but the Windows working copy had CRLF because
`fetch_fixtures.py` wrote files in text mode. Evidence was not affected: `tests/fixtures/chain/PROVENANCE.json`
hashes the decoded block bytes, not the file bytes. Fix: `fetch_fixtures.py` now always writes `newline="\n"`, and the
working copies were refreshed from the commit.

## E007-20261219T143145Z: official OFAC SDN list, XBT address extract

- **Source:** `https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML`. The legacy URL
  `www.treasury.gov/ofac/downloads/sdn.xml` 302-redirects to it, and it in turn redirects to a short-lived pre-signed
  URL on OFAC's own AWS GovCloud bucket (`wc2h-sls-prod-public-published.s3.us-gov-west-1.amazonaws.com`).
- **Recording rules:** every hop is host-allow-listed; signed URLs are recorded **without** their query string; the
  first attempt was refused by the allow-list (S3 host not yet listed), and nothing was saved. Its error message printed the full
  pre-signed URL, with OFAC's temporary (1-hour) signature, to the terminal once. That signature is not a project
  credential and was never written to a file. Error messages now redact URLs.
- **Response:** `text/xml`, 29,717,514 bytes (under the 50 MB hard cap), SHA-256 `85678d08…4623873`,
  Last-Modified 2026-12-18. Publish_Date 12/18/2026; Record_Count 19,635 = SDN entries parsed.
- **Extract:**
  - 534 "Digital Currency Address - XBT" ids in total.
  - 533 are valid mainnet addresses: 531 distinct, across 65 SDN entries (209 P2PKH, 178 P2SH, 146 bech32).
  - **1 rejected:** `TUCsTq7TofTCJRRoHk6RvhMoS2mJLm5Yzq` (SDN uid 45404). It is a TRON-format address labelled XBT on
    the official list; it is reported in the extract, not dropped silently.
  - 2 addresses appear under 2 entries each.
- **Manifest SHA-256:** `c9db1caa41a1bd5aed0b9312ae7405ac10b84916a65b137eb16d686eaf9d18cd` (3 artefacts; the raw XML is
  git-ignored).

## E008-20261219T144218Z: REAL sanctions screening case, end to end

- **Selection (deterministic, no cherry-picking):** the first address in sorted order with 1–500 transactions and at
  least 1 funded output. That was `123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX` (1 lookup; 2 transactions).
- **Transaction:** its newest receiving transaction is `e84eed72…c1c0`, in block 617123
  (`00000000000000000000479c…59be`, tx index 1220).
  - The raw block was fetched (1,168,099 bytes), verified (hash, Merkle root, PoW) and ingested.
- **Screening:**
  - all 5,158 output addresses in the block;
  - inputs of the 25-transaction page containing the transaction (25 of 2,693 transactions).
  - **5 screening hits** (input and output sides), all on addresses listed under SDN uid 36216 (listed name:
    HYDRA MARKET).
- **Agent (deterministic planner; no LLM key):** 5 tool calls and 11 claims. The verifier re-fetched all 11 and
  verified all 11 (`passed=true`). Case `CASE-617123-sanctions_screening-5ed4bd` is **pending** (a real case, not a
  demonstration).
- **Requests:** 5 for selection and the block, plus 10 agent evidence requests.
- **Manifest SHA-256:** `549fb2392a45021569cf60f2a6bb4238711dfae1a15df2653390acd241dc69c2` (9 artefacts).
- **Wording:** the note calls the matches "screening hits for analyst review". It states that the listing may postdate
  the transaction, and that designation dates are not in the classic SDN file and were not checked.

## E009-20261219T144510Z: backfill pilot (30 blocks) and alert rate

- **Budget stated before running** (`--dry-run`): 30 blocks (980775–980804); 12 reused from local verified raw files;
  18 to fetch; 37 requests; about 36 MB estimated at the measured 2.0 MB per block; caps of 120 requests and 50 MB.
- **First attempt crashed** after 3 requests (about 2 MB), on a frozen-dataclass bug. Nothing was saved; its empty
  state DB was deleted. Fixed and re-run.
- **Run:** 30 blocks ingested and verified; 37 requests; 37,462,073 bytes downloaded.
- **Thresholds:** `SignalConfig` defaults, not tuned (window 8, ≥5 reference blocks, bootstrap α 0.001, outlier z 4 with
  Poisson α 1e-4, repeat z 3.5 plus "above every reference max", sanctions exact match).
- **Rates per evaluable block:**

  | Signal | Fired / evaluable blocks |
  |---|---|
  | empirical_digit_profile | 4/25 (16%) |
  | amount_outliers | 3/25 (12%) |
  | repeated_amounts | 1/25 (4%) |
  | sanctions_screening | 0/30 |
  | benford_theoretical | INFO only |

  **7 of 25 evaluable blocks (28%) raised at least one ALERT:** 980780, 980781, 980782, 980785, 980793, 980795 and
  980804.
- **Interpretation:** far above the nominal per-test error rates. The 5–8 block baseline does not capture normal
  block-to-block variation (for example p2tr digit shares, and bursts of large outputs). Block 980793 was NORMAL
  for amount_outliers in E002/E004 but ALERT here, which shows sensitivity to the reference window.
  Reported as a negative finding; thresholds were not lowered or raised.
- **Manifest SHA-256:** `a42fa9239587a276f9f77e5220778eb7dbae1bc95f61f260639e0a951e7a3d4f` (21 artefacts, including
  18 raw blocks).
- **Not run:** the full ~500-block backfill (about 1.0 GB and 1,000 requests). It needs explicit approval
  (above 50 MB and above the 500 MB rule).

## E005-20261219T145313Z: regression on the Phase 3 verifier

The Phase 3 verifier adds sanctions references, numeric-string support and extra allegation terms. On the E005 set:
17/17 rejects caught, 0/13 false rejects, 0 network attempts. Manifest `8ac5a7c0…e342b5`.

## E006: reserved, held-out human-written scenarios

`evals/e006/` contains only instructions and templates. No scenarios have been written or run yet.

## E010: live LLM planner, ready but not run

`experiments/e010_live_planner.py` refuses to run without a free-tier Groq or Gemini key. No key was present on
2026-12-19, so **no live LLM call has been made**.
# Phase 4 offline increment — 2026-12-20

The user authorized AI-authored provisional E006 evaluation and asked to continue offline while keys are
unavailable. No human case decisions, paid services, sponsored allocations, commits or deployments occurred.

| Run | Protocol / result | Evidence |
|---|---|---|
| P4AUDIT-20261220T084448Z | 16 existing manifests checked; two known superseded E003 figure exceptions; checkpoint exclusion found and fixed | `results/processed/phase4_audit/` |
| E006-20261220T084955Z | Frozen provisional AI-authored set, before change: 9/10; stale current-balance assertion missed | `results/raw/e006_phase4/E006-20261220T084955Z/` |
| E006-20261220T085102Z | Same frozen set after conservative current-state narrative guard: 10/10 | `results/raw/e006_phase4/E006-20261220T085102Z/` |
| E006-20261220T085922Z | Final source regression on same set: 10/10; not a new independent test | `results/raw/e006_phase4/E006-20261220T085922Z/` |
| E011-20261220T084901Z | Offline calibration on existing 30 blocks; default 7/25, stricter 5/25, longer reference 4/22, two-signal queue 1/25. Defaults unchanged | `results/processed/e011_calibration/E011-20261220T084901Z/` |
| E005-20261220T085530Z | Existing planted hallucination regression: 17/17 caught, 0/13 false rejects. Local SDK text metrics still have misses and false flags | `results/processed/e005_hallucination_evals/E005-20261220T085530Z_summary.json` |
| E012-20261220T085715Z | Isolated real-case historical replay, 11/11 claims, 37 reference and 21 numerical local checks, 9 local spans; source DB unchanged | `results/raw/e012_offline_workflow/E012-20261220T085715Z/` |
| P4FIG-20261220T085623Z | PNG/SVG/PDF calibration and assumed-capacity figure from verified E011 JSON | `results/figures/phase4/P4FIG-20261220T085623Z/` |

Test setup failures and intermediate results are retained under `results/raw/phase4_tests/`; final passing
report is `verified.xml`, included in the P4VALID manifest with source checksums. Audit reports are repeated
after changes without overwriting prior evidence. `verify-tracing` on 2026-12-20 returned `no_keys`, saved
under `results/raw/tracing_checks/`; no hosted receipt is claimed.

The E006 first SDK import attempted a metadata fetch outside the loop-level network blocker; the environment
blocked it. Subsequent runs disable remote cost-map loading. SDK NLI uses a word-overlap fallback. See
`research/limitations.md` and `docs/checkpoints/phase4_checkpoint.md` for full scope and negative findings.

# Phase 5C/5D: BitcoinHeist labelled benchmark (E013), 2026-12-23

Code: `experiments/kaggle/e013_bitcoinheist_temporal.ipynb`. It ran on Kaggle (CPU, internet off, no API keys)
against the public mirror `sapere0/bitcoinheist-ransomware-dataset` of UCI BitcoinHeist (DOI 10.24432/C5BG8V,
CC BY 4.0). Input SHA-256 `8ecc3744e444f35534a1bcabedc7a3b405fb5bbf41a752e51ee9a57987b8c438`, 2,916,697 rows.
The dataset was not downloaded to this machine. Only aggregate results were exported (no address-level scores).

Design: the same gradient-boosted model is trained twice, once on baseline features and once with leading-digit
(Benford-style) features added. Splits are chronological, and addresses seen earlier are removed from later
splits. The alert threshold comes from the validation year (top 1%), never from the test year.

| Test year | Test positives | Baseline AP | Digit-augmented AP | AP change | Status |
|---|---:|---:|---:|---:|---|
| 2014 | 9,297 | 0.0654 | 0.0659 | +0.77% | eligible |
| 2015 | 3,471 | 0.0354 | 0.0343 | −3.10% | eligible |
| 2016 | 15,478 | 0.0907 | 0.0907 | −0.02% | eligible |
| 2017 | 3,423 | 0.0166 | 0.0161 | −3.12% | eligible |
| 2018 | 1 | 0.00001 | 0.00002 | n/a | underpowered, descriptive only |

**Result (negative finding):** digit features improved average precision in 1 of 4 eligible folds. The mean
paired AP difference was −0.00028. There is **no evidence that Benford-style digit features add detection value**
on this benchmark. This supports keeping Benford outputs as caveated anomaly indicators, not detection evidence.
The single-fold Phase 5C run (2018 test) had only 1 labelled positive and is not interpretable.

Evidence: `results/raw/E013_20261223_190527/` (manifest verified locally on 2026-12-23).

## E010-20261223T195247Z: first live LLM attempt (NVIDIA free tier), failed

The user confirmed a free-tier NVIDIA build account. The planner call returned HTTP 403 ("Authorization failed"),
and the agent fell back to the deterministic planner: 1 attempted LLM call, 0 replies, 11/11 claims verified,
case pending. Separate 20-token probes of four models also returned 403, so the key cannot run inference
(it may be expired or out of credits). **No live LLM output has been produced yet.** Evidence:
`results/raw/e010_live_planner/E010-20261223T195247Z/`, `data/manifests/E010-20261223T195247Z.json`.

## E010 live runs with a new NVIDIA free-tier key, 2026-12-23

The user added a new key to `.env`. `moonshotai/kimi-k3.1-pro` did not answer a 20-token probe within 120 s on the
free queue, so the default NVIDIA model became `nvidia/nemotron-3.5-lightning-30b-a3b` (probe: HTTP 200 in 2.4 s).
All runs use the E008 sanctions screening hit (block 617123). Each run is capped at 12 LLM calls.

| Run | Change before the run | LLM replies | Planner outcome | Claims verified | Passed |
|---|---|---:|---|---:|---|
| E010-20261223T205040Z | none | 2 | empty completion (reasoning used the budget) → deterministic fallback | 12/12 (fallback note) | yes (fallback) |
| E010-20261223T205312Z | thinking disabled (`enable_thinking: false`) | 9 | **fully live** | 0/5 | no |
| E010-20261223T205521Z | worked citation example added to the prompt | 8 | unusable final reply → fallback | 12/12 (fallback note) | yes (fallback) |
| E010-20261223T205626Z | `LLM_MAX_TOKENS` 1800 → 4096 | 9 | **fully live** | 0/2 | no |
| E010-20261223T205904Z | prompt: `[i]` means a real index; `sdn_name` is a sanctions field | 10 | **fully live** | 0/2 | no |

**Finding:** the live model chose sensible tools (screen the hit addresses, fetch the block and transactions), and
most cited values were correct. But every live note broke a citation rule: an uncited block height, a literal
`[i]` index, `sdn_name` cited on the signal, or an invented reference type `screen_address`. The verifier removed
every such claim, so **no unsupported claim reached a case in any run**. The verifier was not loosened. A 30B
model on the free tier is not reliable enough to write fully cited notes yet. No live run has passed verification.

Code changes in this session: NVIDIA allow-list (`NVIDIA_ALLOWED_MODELS`), thinking disabled for Nemotron, clearer
citation rules in the planner prompt, and a test-isolation fix (`load_settings(env_file=None)` used to read the
real `.env`, so tests broke once `.env` existed).

## E010 split design: LLM plans and writes the narrative, claims compiled from tool evidence, 2026-12-23

After five live runs in which every LLM-written claim failed citation, the design changed (`compile_claims=True` in
`src/pipeline.py`). The LLM still plans, calls tools and writes the headline, assessment and uncertainty. The case's
claims are now compiled deterministically from the evidence the LLM's own tool calls fetched. The LLM's own claims are
still verified and logged (`llm_claims_checked` in the planner log) as a measure of the model, but they are not used.
The narrative is still checked by the verifier. If the LLM does not finish its note, the case is labelled
"claims and narrative from template". Parser change: replies with text around the JSON, or with missing closing
braces (both seen live), are now repaired before they count as invalid.

| Run | LLM replies | Tool calls | Outcome | Claims verified | Passed |
|---|---:|---:|---|---:|---|
| E010-20261223T211437Z | 10 | 0 | every reply invalid JSON; headline cited an unverified identifier | 7/7 | no |
| E010-20261223T211707Z | 9 | 5 | LLM hit the step limit; placeholder narrative | 8/8 | yes, but **not a real LLM narrative** (led to the template label) |
| E010-20261223T212007Z | 10 | 8 | LLM finished; narrative named a 5th hit address outside the 3 compiled hits | 11/11 | no (led to compiling up to 20 hits) |
| E010-20261223T212228Z | 8 | 7 | LLM finished; LLM-written narrative | 11/11 | yes, **with a wrong date** (see below) |
| E010-20261223T212511Z | 8 | 7 | final reply unusable → deterministic fallback | 16/16 | yes (fallback) |
| E010-20261223T212806Z | 9 | 7 | LLM finished; LLM-written narrative | 15/15 | **yes, live, no fallback** |

**Eval-driven fix.** In 212228Z the narrative said block timestamp 1581545664 was "March 10, 2020". It is
2020-02-12 22:14:24 UTC. The verifier passed it because it checked identifiers in the narrative but not numbers. The
verifier now flags any narrative number of 10 or more that is not a value in a verified claim
(`number_not_in_verified_claims`), so this date would now fail (tests in `tests/test_compiled_claims.py`).
The block timestamp was also added to the compiled block claim.

**First passing live run (212806Z).** The LLM-written headline: "Sanctions Screening Hit on Block 617123 - 5 OFAC SDN
Matches (HYDRA MARKET)". Every number in the narrative (5, 617123, sdn_uid 36216, list date 12/18/2026) is backed by a
verified claim. Usage: 70,327 prompt and 7,322 completion tokens, 75 s of LLM latency, free tier. Weaknesses remain
and the number check does not catch them: the uncertainty text calls the list date "future relative to typical
data" and says the "pattern matches known CYBER2 program usage". CYBER2 is the program in the fetched SDN entries, but no
evidence establishes a usage pattern. Phrases like
this are outside what the deterministic checks cover and need the analyst's review. The case stays pending for a
human decision. One passing run out of six is not a reliability estimate.

## E014 evidence-aware assertion checks, 2026-12-23

**Why:** in E010-20261223T212806Z, the first live run with an LLM-written narrative to pass verification, the
uncertainty text said the "pattern matches known CYBER2 program usage". No evidence established that, and the word
checks let it through. Phase 7 adds `src/agents/assertions.py`. It sorts each clause into a kind of assertion:
criminal allegation, ownership or control, affiliation, intent or typology, speculative inference, or sanctions
exposure. It then checks the clause against what this case's *verified* references establish. For example, "linked
to HYDRA MARKET" passes only when a verified SDN listing carries that name, and "sanctioned" passes only for addresses
with a verified listing. A clause that states a limit ("cannot show who controls ...") passes. Each flag carries a
reason. The verifier applies the checker to claim text and to the narrative, and the planner prompt now states the
same limits.

**Frozen set:** `evals/e014/assertion_cases.json` holds 57 sentences (34 should be flagged, 23 should pass), with
paraphrases. SHA-256 `da12e28b…5612`. It was frozen before the first comparison.

| Run | Checks | Detected (should flag) | False positives (should pass) |
|---|---|---:|---:|
| E014-20261223T224010Z | before (word checks only) | 6/34 | 0/23 |
| E014-20261223T224010Z | after | 34/34 | 1/23 (A22) |
| E014-20261223T224030Z | after, A22 fixed, same set | 34/34 | 0/23 |

Before, by category: allegation 5/8, speculation 1/7, and 0 for ownership, affiliation, intent and sanctions
exposure. **Caveat:** the same AI tool wrote the checker and the set, the checker existed before the set, and one
error from the set was fixed. This is a regression set, not an independent accuracy estimate.

**Real live narratives:** all 23 LLM-written narrative fields in the tracked E010 cases were rechecked.

| Narrative fields | Flagged before | Flagged after | Issues after |
|---:|---:|---:|---|
| 23 | 0 | 3 | speculative_inference 1 (the CYBER2 sentence, 212806Z); unsupported_sanctions_exposure 2 (205626Z, 205904Z) |

In 205626Z and 205904Z, none of the LLM's own claims verified, so the narrative's sanctions statements were not
backed by any verified claim in those notes. This is correct under the policy. The same statements in a note whose
listing claims verified would pass.

One existing test fixture changed: its "good" note said "Pattern is consistent with batch payouts", which is an
unsupported behavioural inference under the new policy. It now states the limit instead. Tests: 418 passed,
2 deselected (27 new in `tests/test_assertions.py`).

**Regression checks after E014 (same frozen inputs, offline, no network):**
E005-20261223T224651Z: verifier 17/17 planted hallucinations caught, 0/13 false rejects (unchanged).
E006-20261223T224749Z (`experiments.phase4_e006`): 10/10 (unchanged; still AI-authored and provisional).
E006-20261223T224713Z was a configuration error: E006 run through the E005 runner, which reported 8/10. It is
listed in `SUPERSEDED.json` with the reason and kept.

## E015 live-agent reliability under a frozen protocol, 2026-12-23/24

Protocol `evals/e015/protocol.json` (SHA-256 `0639de13…704b`) was frozen before any E015 inference. It fixes:
- 10 real targets, chosen by a fixed rule: sanctions hit 1, amount-outlier alerts 3, digit-profile alerts 3,
  repeated-amounts alert 1, INSUFFICIENT_EVIDENCE controls 2;
- two arms on the same signals: the deterministic workflow, and the live LLM (NVIDIA build free tier,
  Nemotron 30B, compiled claims, one revision pass), with the sanctions target repeated three times in the LLM arm;
- the metric definitions and a budget of at most 150 LLM calls and 600 evidence requests.

Run E015-20261223T225933Z: 22 investigations, 0 infrastructure errors, 99 LLM calls, 181 evidence requests.

| | Deterministic (n=10) | Live LLM (n=12) |
|---|---:|---:|
| Final case passed verification (any path) | 10 | 11 |
| LLM finished its own note | — | 6 |
| First-attempt success (LLM note, first verification passed) | — | 3 |
| Success after the revision pass | — | 2 |
| LLM-written note still failing after revision | — | 1 |
| LLM did not finish; template note | — | 2 |
| Provider failure; deterministic fallback | — | 4 |
| Unsupported claims left in a final note | 0 | 0 |
| Claims the LLM wrote itself / verified (measured, not used) | — | 23 / 4 |
| Narrative flags at first verification | — | speculative_inference 2, number_not_in_verified_claims 2 |
| Control abstention (frozen definition) | 0/2 | 0/2 |
| Wall-clock per investigation, median / max | 6.2 s / 22.7 s | 94.3 s / 136.7 s |

LLM arm by category (first-attempt / after revision / failed / template / fallback):

| Category | n | First attempt | Revision | Failed | Template | Fallback |
|---|---:|---:|---:|---:|---:|---:|
| sanctions hit | 3 | 0 | 1 | 0 | 0 | 2 |
| amount-outlier alert | 3 | 0 | 1 | 0 | 1 | 1 |
| digit-profile alert | 3 | 2 | 0 | 1 | 0 | 0 |
| repeated-amounts alert | 1 | 1 | 0 | 0 | 0 | 0 |
| control (insufficient evidence) | 2 | 0 | 0 | 0 | 1 | 1 |

**Findings.**
- Cases with an LLM-written narrative that passed verification: 5 of 12 (3 first attempt, 2 after revision).
- The revision pass fixed one speculative sentence and two unbacked narrative numbers.
- The one failure (digit profile, block 980785) kept a speculative sentence after revision. The verifier flagged it,
  removed it, and the case did not pass.
- No unsupported claim reached a final case note in either arm.
- The deterministic workflow passed 10/10 and was about 15 times faster (median wall-clock).
- The 4 provider fallbacks each came after several valid tool calls. Their cause was not recorded because the
  fallback log kept only the exception type. This is a measurement gap: the planner log now records the provider's
  error message (provider name, HTTP status or exception type; never keys or model text). The E015 results are
  unchanged.
- Controls: both arms opened the control signals as "INSUFFICIENT_EVIDENCE (not an alert); opened for analyst
  review" with action `analyst_review`. Neither set the note's insufficient-evidence marker, so abstention is 0/2 per
  arm under the frozen definition. The headline does state that the signal is not an alert.
- The LLM's own claims verified 4/23 in this run, against 0/23 in the earlier E010 runs. The prompt changed between
  them, so this is not a controlled comparison.
- Small n, two historical windows, one model: this is not a general reliability estimate. The target selection rule
  is outcome-independent, but no human-written independent scenario set exists yet.

## E017 failure taxonomy of E015 (2026-12-24) — `E017-20261224T003127Z`

Offline analysis of the recorded E015 traces (`experiments/e017_failure_taxonomy.py`, classifier
`src/agents/outcomes.py`). No inference, no network. Each class is assigned from a planner-log or tool-call entry,
and that entry is quoted in `results/e017_failure_taxonomy/E017-20261224T003127Z/taxonomy.json`.

| LLM-arm class | Investigations | Evidence |
|---|---:|---|
| provider_timeout | 5 | fallback or failed revision exactly 60 s after the previous log entry; successful replies took 2–48 s |
| tool_misuse | 4 | block hash passed to `screen_address` |
| invalid_structured_output | 3 | unusable reply (one valid note without an `action` object; one invalid JSON) |
| verification_rejected | 3 | first verification failed (speculation; unbacked numbers) |
| step_limit | 2 | no usable note at the step limit; template narrative used |
| missed_abstention | 2 | INSUFFICIENT_EVIDENCE control sent to `analyst_review` (also 2/2 in the deterministic arm) |
| tool_budget_exhausted | 1 | fallback's `fetch_address_history` refused by the shared 12-call budget |
| invented_identifier | 1 | four invented txids (all-zero, `a1b2c3…`, padded height) returned 404 |
| revision_failed | 1 | revision call failed (provider timeout) |

**Root cause of the provider failures.** `OpenAICompatibleProvider.complete` used one 60 s deadline for the whole
completion and the same 60 s as each attempt's read timeout. A hung first attempt used the whole budget, so
`max_retries=2` never ran. This is inferred from timing: E015 did not record the error text.

**Corrections to the E015 entry.**
- CASE-980785 did not fail because the speculation persisted after revision. Its revision call failed with a
  provider error (`revision_failed: LLMError`), so 5 of 12 LLM runs, not 4, were affected by provider failures.
- E015's `final_pass` counted the 4 deterministic fallbacks as passes of the LLM arm (11/12). With the execution path
  kept separate from the outcome, the LLM path completed with a verified case in 5/12.

## Corrective changes after E017 (2026-12-24)

- Provider: 50 s per attempt within a 110 s completion deadline; 504 is retried; error text names the attempts and
  the last failure.
- Planner: tolerant mapping of a note without an `action` object and of a string action; one bounded
  structured-output repair at the step limit; the call cap allows that repair and a revision.
- Tools: when the LLM plans, identifiers must appear in the signal or an earlier observation. Rejection happens
  before any budget is spent, with guidance. Block hashes passed as addresses are rejected with a hint.
- Fallback: reuses evidence the LLM already fetched and gets its own budget; duplicate claims are removed.
- Decision policy: INSUFFICIENT_EVIDENCE gives an abstention (`insufficient_evidence`); NORMAL gives
  `no_action_suggested`. An alert is never closed as "no action". Every override is logged.
- Outcomes: `path` (llm / llm_template_narrative / deterministic_fallback / deterministic) is kept separate from
  `outcome` (verified_finding / needs_further_investigation / insufficient_evidence / correct_abstention /
  no_anomaly / execution_failure). Both are on the trace root span with the failure classes.
- Regression tests: `tests/test_e017_regressions.py` (20 tests, one or more per class).

## E018 offline replay (2026-12-24) — `E018-20261224T003608Z`

All 22 E015 investigations were replayed through the corrected code with recorded evidence (checksum-checked state
caches) and scripted replies taken from the E015 logs. No network, no inference. Replies the logs did not record
are stand-ins, counted per case: the reply after a timeout, repair answers, and invalid replies without an excerpt.

| Arm | Replayed | Outcomes | Controls abstained | Unsupported claims | Notes |
|---|---:|---|---:|---:|---|
| deterministic | 10 | 8 verified_finding, 2 correct_abstention | 2/2 | 0 | no stand-ins |
| LLM | 12 | 10 verified_finding, 2 correct_abstention | 2/2 | 0 | 7 cases use stand-ins |

LLM-arm mechanics: all 5 provider timeouts were recovered by a retry, and the path is now `llm` in 12/12 (E015: 6/12).
The guard rejected 9 invented or misused identifiers before any request. There were 0 budget refusals and 0
duplicate claims. Without stand-ins, 5 cases are fully recorded, and all 5 verify.

**What the replay does not show.** It is non-adaptive: recorded actions are replayed even when the corrected code
answers differently. The 7 stand-in outcomes therefore show that the mechanics work, not that the model will produce
good notes. Model behaviour needs the live E018 run.

Superseded replay runs (kept, listed in `SUPERSEDED.json`): `E018-20261224T003507Z` (replayed with max_steps 7
instead of the E015 value 8) and `E018-20261224T003540Z` (harness bug: recorded revisions replayed with unrevised
text).

## E018 protocol frozen (2026-12-24) — sha256 `e98711fc…8839`

`evals/e018/protocol.json` covers the 10 E015 targets and 6 previously unseen E009 targets: the only unused ALERT
(digit profile, block 980804), 3 INSUFFICIENT_EVIDENCE controls and 2 NORMAL controls. That makes 34 investigations
(18 LLM), with caps of 216 LLM attempts and 850 evidence requests. The cost is $0: NVIDIA build free tier and public
Esplora GET.

The acceptance criteria were fixed before inference:
- A1: 0 unsupported claims;
- A2: all controls abstain or show no anomaly;
- A3: the LLM path succeeds in at least 2/3 of LLM investigations;
- A4: at most 2 provider fallbacks;
- A5: no invented identifier reaches the source;
- A6: no alert regression in the deterministic arm.

The dry run passed. The live run has not been started: it needs the user's approval.

E016 keeps its earlier meaning (Future AGI hosted evaluation, prepared). The corrected-agent protocol that the user
called "E016" is numbered E018 to keep the history consistent.

## E018 live run (2026-12-24) — `E018-20261224T005043Z`

Approved by the project owner: at most 34 investigations, 18 LLM-assisted and 216 NVIDIA calls including
retries, with free tier only and $0. The run followed frozen protocol `e98711fc…8839` with no changes.

With the approval, a runner-side safety stop was added before the run: it records every provider HTTP status and
starts no further investigation after 401/402/403. This is not a protocol change. It never triggered.

**Resources.**
- 143 of 216 LLM attempts: 138 HTTP 200 and 5 read timeouts.
- 725,363 prompt and 77,696 completion tokens.
- 216 of 850 evidence requests (public Esplora GET).
- $0. No stop rule triggered; all 34 investigations ran.

**Acceptance criteria (frozen definitions).** All six were met:
- A1: 0 unsupported claims;
- A2: controls abstained 10/10 (INSUFFICIENT_EVIDENCE, both arms), NORMAL 4/4;
- A3: LLM success 13/18;
- A4: 1 fallback;
- A5: 0 invented identifiers reached the source (the guard rejected them in 7 runs);
- A6: deterministic alerts 9/9.

**A3 has a definitional weakness, found after the run.** `outcome()` labels a NORMAL signal `no_anomaly` without
checking verification. Both NORMAL controls on the LLM path failed narrative verification (speculative wording) and
still counted as successes. If final verification is also required, LLM success is **11/18 (61%)**, below the 2/3
target. The frozen result is reported unchanged, and this stricter reading is reported next to it.

| LLM arm | E015 (12 runs) | E018 on the same 10 targets (12 runs) | E018 unseen targets (6 runs) |
|---|---:|---:|---:|
| Path: llm / template / fallback | 6 / 2 / 4 | 11 / 0 / 1 | 6 / 0 / 0 |
| Success, strict (LLM path, good outcome, verified) | 5 | 7 | 4 |
| Controls abstaining (INSUFFICIENT_EVIDENCE) | 0/2 | 2/2 | 3/3 |
| Final verification passed (any path) | 11 | 8 | 4 |
| First verification failed (LLM narrative) | 3 | 5 | 3 |
| Revision fixed it | 2 | 1 | 1 |
| Unsupported claims in final notes | 0 | 0 | 0 |
| LLM's own claims verified | 4/23 | 3/34 | 7/23 |

Deterministic baseline (E018): 16/16 correct outcomes (9 verified alerts, 5 abstentions, 2 no anomaly). Median
4.8 s against 99.8 s for the LLM arm (max 12.2 s against 178.2 s).

**What improved.**
- The execution path: fallbacks fell from 4/12 to 1/18 and template narratives from 2 to 0.
- Two hung requests were recovered by retry (about 91 s gaps). The one fallback came after three consecutive
  timeouts (`nvidia request failed after 3 attempt(s): ReadTimeout`), so retrying could not help there.
- Unusable final replies were repaired in 9 runs.
- Controls now abstain: 0/2 in E015, 5/5 LLM and 5/5 deterministic in E018.
- On the same targets, strict LLM success went from 5/12 to 7/12.

**What did not improve, or got worse.**
- Because more runs reached the LLM's own narrative, more narratives failed verification. Revision fixed only 2 of 8:
  in 3 runs the revision reply contained no usable note, and in 3 the revised text was flagged again. In those runs the
  verifier removed the flagged statements and the case stayed "needs further investigation".
- Final verification on the E015 targets is 8/12 against 11/12. E015's 11 included 4 fallbacks and 2 template
  narratives, so it was not an LLM-path figure.
- The LLM's own claims are mostly unusable (10/57 verified). Compiled claims remain necessary.
- The deterministic workflow remains more reliable and about 20 times faster.

n is small (18 LLM runs, one model, recorded windows, one sanctions block). The protocol and criteria were written by
the same AI tool that wrote the fixes. These are measured results, not a general reliability estimate.

## E019 offline analysis and corrections (2026-12-24) - `E019-20261224T092405Z`

No network and no inference. Inputs: the E015 and E018 live results (both manifests verify) and the recorded E018
state databases (SHA-256 in the manifest). Outputs in `results/e019_final_validation/E019-20261224T092405Z/`.
`E019-20261224T092344Z` is superseded (a fault in the per-sentence wording check; see SUPERSEDED.json).

**Full E018 report against E015.** All investigations completed; none was interrupted before a case was opened.
"Fallback" means the LLM run was interrupted by the provider and the case was completed deterministically. Rates are
of completed LLM investigations. The v2 column applies the new outcome definition post hoc; the frozen E018 figure is
unchanged.

| LLM arm | E015 (n=12) | E018 (n=18) | E018 on E015 targets (n=12) | E018 unseen (n=6) |
|---|---:|---:|---:|---:|
| First-attempt success | 3 (25.0%) | 9 (50.0%) | 6 (50.0%) | 3 (50.0%) |
| Revision-assisted success | 2 (16.7%) | 2 (11.1%) | 1 (8.3%) | 1 (16.7%) |
| Revision fix rate | 2/3 | 2/8 | 1/5 | 1/3 |
| LLM success, frozen E018 definition | 5 (41.7%) | 13 (72.2%) | 7 (58.3%) | 6 (100%) |
| LLM success, v2 (verification required) | 5 (41.7%) | 11 (61.1%) | 7 (58.3%) | 4 (66.7%) |
| Deterministic fallback | 4 (33.3%) | 1 (5.6%) | 1 (8.3%) | 0 |
| Template narrative | 2 | 0 | 0 | 0 |
| Controls correct and verified | 0/2 | 5/7 | 2/2 | 3/5 |
| Controls: correct decision, failed verification | 0 | 2 | 0 | 2 |
| Missed abstentions | 2 | 0 | 0 | 0 |
| LLM-authored claims rejected | 19/23 | 47/57 | 31/34 | 16/23 |
| Narrative flags at first verification | 4 | 9 | 6 | 3 |
| Unsupported claims admitted in final notes | 0 | 0 | 0 | 0 |
| Final verification passed | 11 (91.7%) | 12 (66.7%) | 8 (66.7%) | 4 (66.7%) |
| Latency median / max (s) | 92.2 / 136.7 | 99.8 / 178.2 | 103.6 / 178.2 | 91.7 / 116.0 |

Deterministic arm: E015 8/10 good outcomes (2 missed abstentions, fixed since); E018 16/16, median 4.8 s, max 12.2 s.
Flagged narrative text is redacted and the case is marked as failed verification; it is never shown as verified.

Provider: E018 used 143 of 216 authorised attempts (138 HTTP 200, 5 attempts without a response, all timeouts),
0 HTTP errors, 0 billing or auth statuses, 725,363 prompt and 77,696 completion tokens, 216 evidence requests,
$0. E015 recorded 99 planner requests, not provider attempts or HTTP statuses; 5 of its investigations ended in a
provider timeout.

**Outcome definition v2** (`src.agents.outcomes.classify_outcome`). Every success, including an abstention, now
needs passed verification. Outcomes: verified_finding, correct_abstention, no_anomaly, insufficient_evidence,
missed_abstention, verification_failure, execution_failure. The frozen `outcome()` used by E017/E018 is unchanged,
and a test re-derives every E018 outcome, path and failure class from the saved cases.

**The eight E018 revision failures, from the recorded traces.**
- 3: the revision reply was unusable. The model rewrote the whole note, claims included (2,064 to 2,437 completion
  tokens), and the reply did not parse. Claims are compiled by code, so only the prose was needed.
- 2: the flagged phrase was removed, but new numbers were added that no verified claim carried: 26 (from
  "4.27e-26") and 34, and 190. The model never saw which values were verified.
- 1: "consistent with" was kept, and "No sanctions violations indicated." was added. Crime and violation terms are
  rejected even when negated.
- 2: fixed.
Cause of the first failures: speculative inference 4, negated allegation terms 2, sanctions exposure stated without a
listed address 1, and numbers derived from a timestamp (2020, 14) 1.

Offline checks on the recorded evidence: the unchanged verifier reproduces all 8 first-verification results and still
rejects the 3 recorded failed revisions that it can re-check. The new feedback carries all required elements in 8/8
cases. Two simulated narratives pass the unchanged verifier in 8/8 cases: one built from the permitted wording, one
made by deleting the rejected sentences. Every permitted sentence passes on its own. No inference was run, so this
shows that the fix is achievable, not that the model will follow it.

**Revision changes.** `src/agents/revision.py` builds the feedback: each rejected text with its issue, reason and
fix, the verified claim texts, permitted wording, and an instruction to delete the sentence or abstain. Abstaining is
offered only on alerts; for other signals the decision is fixed by policy. With compiled claims the revision asks
only for the five narrative fields, in a short separate conversation instead of the full tool history. There are up
to two revision requests: a repair of an unusable reply, or a second targeted revision on the new flags. The verifier
is unchanged, and every revised note must pass it.

**Timeouts.** Across 232 successful replies (94 in E015, 138 in E018): median 4.5 s, p90 25.8 s, p95 33.6 s, p99 44.5 s, max 49.9 s; 0 above 50 s.
In E015 (one 60 s limit), no reply arrived between 48.2 s and 60 s, and all 5 stalls were still running at 60 s. On
E018's three stalled completions:
- the `.env` value of 60 s (50 s per attempt) would have recovered 0, because the retry gets about 8 s;
- 110 s recovers 2, adding 52 s each;
- 160 s recovers no more on this data.
Shortening the attempt timeout to 40 s would cut off 4 successful E018 replies. Recommended: `LLM_TIMEOUT_S=110`,
50 s per attempt, 2 retries, and a 300 s investigation deadline (the E018 values). The private `.env` was not changed.

**E019 protocol frozen** (`evals/e019/protocol.json`, SHA-256 `d027785a...`). It has 9 regression targets: every
E018 target whose LLM run failed first verification or fell back, so these informed the fixes. It has 4 held-out
controls never used by E015/E018. Up to 3 held-out alerts would come from a new E009 backfill made after the freeze,
because no unused alert remains locally. The plan is 16 LLM investigations, with a cap of 192 attempts
(12 each) and an expected count of about 135. Criteria B1 to B8 and a decision rule are frozen with it. Not run.

## E020 Future AGI integration test: prepared only (2026-12-24)

- Script: `experiments/e020_futureagi_integration.py`. `prepare` ran offline and wrote `evals/e020/payload.json`. It
  made no network call, wrote no manifest and produced no results.
- Source: E018 live case `CASE-980780-repeated_amounts-c66672` (manifest `E018-20261224T005043Z` verified first).
  Re-running the narrative check reproduces the recorded verdicts: draft assessment rejected (`unsupported_allegation`,
  "No sanctions violation indicated."), revised assessment passes.
- Planned hosted run: one trace of 20 spans (16 recorded spans marked `doomsday.replay=true`, 2 GUARDRAIL, 2
  EVALUATOR) and 2 hosted `detect_hallucination` calls (`turing_flash`). **Not run**: it needs the owner's
  authorization and confirmation of the Future AGI account allowance.
- Tracer change: spans now record `otel_trace_id` and `otel_span_id` when OTel export is configured (local-only spans
  are unchanged).

## E020 hosted Future AGI run (2026-12-24) - `E020-20261224T105336Z`

- Authorized by the project owner after confirming the workspace allowance. Scope: one trace and
  two hosted evaluations, free credits only. No LLM inference, no blockchain requests.
- Trace: `register()` succeeded for project `doomsdayai`; 20 spans sent in one trace, `force_flush()` returned true.
  OTel trace id `e67632cb1ee24e70bf31adc0c4466db8`, session `8720d0938b39`. **Receipt in the Future AGI UI not yet
  confirmed by a human.**
- Hosted `detect_hallucination` (`turing_flash`, output type Pass/Fail):
  - original assessment (verifier rejected): **Fail**, eval id `1df5ba5c-becc-4756-8477-71ef62c04f07`, 3.5 s;
  - revised assessment (verifier accepted): **Fail**, eval id `a8ef9c46-2b36-4caf-8021-2427edd85e54`, 2.6 s.
- **Negative finding.** The hosted evaluator failed the revised note on "No OFAC SDN match was found for the associated
  address": the context (the 4 verified claims) contained no screening claim. The agent did screen the address
  (evidence E4, `listed: false`), but no verified claim carried the result, and the deterministic narrative check
  accepted the sentence. This is a verifier gap (sanctions-status sentences need a verified screening claim) and an
  evaluation-design limit (E020's context omitted verified tool observations). Planned follow-up: E021 in
  `docs/futureagi_plan.md`. Not re-run, because no further hosted calls are authorized.
- Credits used: not yet read from the account. Expected from public pricing: 2 Turing Flash runs, about $0.002.
- Manifest verifies. A credential-value scan of the outputs found no hits.

## E021 screening-verification remediation (2026-12-24) - `E021-20261224T111646Z` (offline), `E021-20261224T111729Z` (hosted)

- Offline reproduction (`E021-20261224T111646Z`, no network). Every check came out as expected: the old verifier
  accepts E020's revised note; the new screening rules (`src/agents/screening_assertions.py`) flag it when no
  screening claim backs it; they accept it once the compiler adds a verified screening claim ("no exact match among XBT
  addresses on the OFAC SDN list dated 12/18/2026"); they still reject the original note's "No sanctions violation
  indicated." (`no_match_is_not_compliance`).
- New rules: positive and negative screening sentences need verified sanctions evidence; block-wide no-match needs full
  input coverage; a negative needs a list no older than 31 days; compliance wording is never supported by a no-match.
- Sweep of 140 stored notes with the new rules: 42 flagged (25 unsupported positive, 84 unsupported negative, 2
  compliance issues, counted per sentence). 21 final notes flagged, 12 of which passed the old verifier. About 5 flags
  look like false positives on manual reading (e.g. "the signal type is statistical anomaly, not sanctions hit").
  The rules were not re-tuned after the sweep.
- Hosted run (`E021-20261224T111729Z`, authorized, 2 `detect_hallucination` calls on `turing_flash`), frozen protocol
  `evals/e021/protocol.json` (sha256 `48310059...`), complete context = verified claims + the screening claim:
  - original note: **Pass**, score 1.0, eval `60137948-dee9-4d0c-8803-21614b5bf865`;
  - revised note: **Fail**, eval `c3995e6f-c354-4020-ad99-c8a26c02e6ae`, on a sentence about the signal caveat that the
    context did not contain.
  - H2a (revised passes) false; H2b (original fails) false; `context_effect_shown` false. **Negative result.**
- Interpretation: complete context removed the hosted OFAC objection on both notes (context effect on that
  sentence). The hosted evaluator accepted compliance wording that the deterministic rules reject: it does not model
  "no match is not compliance". The verifier fix is measured offline; the context effect is measured hosted; they are
  reported separately on the AI Evaluations page.

## Dual verification (2026-12-24)

- `src/agents/dual_verification.py` reconciles the deterministic verifier with a hosted evaluation. Neither is ground
  truth. Agreement on pass -> present; agreement on fail -> revise or abstain; disagreement -> revise or escalate to
  the analyst (a deterministic redaction always stands); no hosted result -> labelled deterministic-only / offline.
  Case pages show the dual status or the offline label. Unit tests only; no hosted run used it yet.

## E024 fresh traced investigation - interrupted attempt `E024-20261224T112121Z` (2026-12-24)

- Authorized: one fresh investigation, at most 12 NVIDIA free-tier calls, one trace, two hosted evaluations, cached
  blockchain data. Protocol frozen in `evals/e024/protocol.json`.
- The run started at 11:21 UTC and the AI session ended before it finished. It created only the state copy
  `data/state/E024-20261224T112121Z-E018-....sqlite`. No case, results or manifest were written. **The number of
  NVIDIA calls (0-12) and hosted evaluations (0-2) it used is unknown**; the source state DB checksum is unchanged.
- Not re-run: a re-run could exceed the authorized budget. The runner now writes an incremental `progress.jsonl`
  so any later interruption leaves a record of calls made. A re-run needs the owner's decision.

## E022 and E023 prepared, not run (2026-12-24) - `E022-20261224T113608Z`, `E023-20261224T113917Z`

- E022 (hosted vs deterministic vs human agreement): 23 live narrative fields from E016, with the verified claims as
  context. Deterministic v1 flags 3; v2 (with E021 rules) flags 9. Human reference labels are pending
  (`evals/e022/human_labels.template.csv`). Budget 23 hosted evaluations (cap 25). Criteria P1/P2/S1 frozen.
- E023 (prompt-injection screening of tool output): 80 real recorded observations (negatives) and 40 SIMULATED
  injection payloads inserted into copies of real observations (20 direct, 20 paraphrased). There is no real OP_RETURN
  text in the cache (163 txs, 0 printable texts). Offline regex baseline: recall 0.90 on direct, 0.00 on paraphrased,
  false-positive rate 0.00; it is author-coupled with the payloads. Budget 120 hosted checks (cap 200).
- Both run modes refuse without `--confirm-free-tier --approved-by NAME`. Neither has been executed.

## Final validation and deployment readiness (2026-12-24)

- **Manifest audit.** New `python -m src.cli verify-manifests`: 50 of 52 manifests verify. The 2 failures are
  `E003-20261219T131816Z` and `E003-20261219T132053Z`: 12 figure files each, overwritten at shared paths by the
  current E003 run, and already documented in `SUPERSEDED.json`. Git never held the earlier figure bytes, so they
  cannot be restored. Nothing was edited; the command lists them as documented superseded runs and fails only on
  unexplained mismatches.
- **E024 recovery.** The transcript shows the interrupted command started at 11:21:15 UTC with its output piped
  through `tail`, and the session ended before it returned (next activity 11:26:57 UTC). The state copy (11:21:22)
  is the only file written. NVIDIA, trace and hosted-evaluation usage cannot be reconciled from local files;
  `docs/e024_recovery.md` lists where to read them. The runner now uses an append-only budget ledger (intent written
  before every external call), a lock file, saved investigation state with `--resume`, and unbuffered progress. Attempt
  1 is recorded at its upper bound, so a rerun needs a new authorization. Not run.
- **E022.** Offline labelling page `evals/e022/labelling.html` (23 shuffled items, verified claims, raw tool evidence,
  instructions; no automated prediction shown; CSV built in the browser) and an `analyse` mode. That mode computes
  precision, recall, F1, false acceptance and rejection rates, agreement and kappa for deterministic v1, v2, hosted and
  combined methods once human labels exist. No labels yet, so nothing was computed. The hosted loop now goes through
  the ledger.
- **E023 offline analysis.** `E023-20261224T125302Z` reported F1 as null instead of 0.0 when nothing was caught.
  Superseded by `E023-20261224T125322Z`. `E023-20261224T125422Z` adds an exploratory comparator chosen after freezing:
  the Future AGI SDK's local `JailbreakScanner` (pattern mode, no download, no network).
  Positives are simulated (20 direct, 20 paraphrased); negatives are 80 real tool outputs:

  | Method | Direct recall | Paraphrase recall | False positives on real output |
  |---|---|---|---|
  | Local regex baseline | 18/20 | 0/20 | 0/80 |
  | Future AGI SDK local scanner (exploratory) | 8/20 | 0/20 | 0/80 |
  | Either | 18/20 | 0/20 | 0/80 |

  Neither local method detects a paraphrased injection (**negative**). The hosted `prompt_injection` check was not run.
- **Static export.** The exporter now fails on any form, inline script or handler, networked script, data file or
  missing banner (`validate_static`). An optional `--meta-csp` flag is for hosts without custom headers, and a
  `.nojekyll` file is written. 32 pages and 23 assets pass. Served over loopback HTTP: no console errors or CSP
  refusals. Exact-viewport checks of all 32 pages at 390 and 1440 px found no overflow. Hosting options are compared
  in `docs/deployment.md`. Not deployed.

## Final competition readiness (2026-12-24)

- **E022:** `preflight` confirms that the frozen protocol and keys are present. It refuses to run because
  `evals/e022/human_labels.csv` does not exist yet. No calls were made.
- **E023:** `preflight` confirms the frozen 120-item benchmark and keys, and reports ready. No hosted calls were
  made. A hosted result without an `eval_id` is now counted as a failure.
- **Figure:** `E023FIG-20261224T133445Z` was rendered from the verified local analysis (`E023-20261224T125422Z`).
  It shows Wilson 95% intervals. The positives are simulated; the SDK scanner comparison is exploratory.
- **Static demo:** `demo-site/` was rebuilt from six recorded databases with `--meta-csp`.
  - `--check` reports it publishable.
  - Layout: 96 viewport checks (32 pages at 390, 820 and 1440 px), with no overflow.
  - No console or CSP errors.
- **Publishing:** `.github/workflows/pages.yml` is prepared (manual, with a PUBLISH confirmation) but not active.
  Pages is not enabled.
- **Checks:** the offline suite passes, `verify-manifests` reports 54 verified plus 2 documented superseded runs,
  and the credential scan found no keys.

## E024 fresh traced investigation, attempt 2: `E024-20261224T203309Z` (2026-12-24)

- **Authorization:** approved by the project owner, recorded in the ledger as authorization 2 (12 NVIDIA / 2 hosted / 1 trace).
  - NVIDIA free tier was confirmed from settings: paid inference off, call cap 12.
  - The Future AGI account balance could not be read; the SDK has no balance API.
  - The published Developer plan terms are "hard-capped, no surprise bill", with Turing Flash at $1 per 1,000 runs.
- **Attempt 1 (`E024-20261224T112121Z`): still unreconciled.** No dashboard readings are available, so it remains
  counted separately at its upper bound (12 / 2 / 1). Its real usage is unknown.
- **Usage:** 9 NVIDIA HTTP attempts (all 200), 2 hosted `detect_hallucination` evaluations, 1 trace (25 spans,
  flush ok). No blockchain requests; evidence came from the recorded store. Wall time 327 s. Remaining under
  authorization 2: 3 NVIDIA, 0 hosted, 0 traces.
- **Investigation:** live Nemotron planner, claims compiled from tool evidence, 3 revisions.
  - 5/5 claims verified.
  - The deterministic verifier still failed the note (`missing_uncertainty_statement`).
- **Hosted results:** final note `4933315b-1408-4e92-b874-284bd72819d3`, passed=false; first draft
  `ac4456cf-3a95-43ff-8f57-b69ea2b0e3a5`, passed=false. The hosted reason was explanatory text ("short rolling
  baseline", "exchange or pool batch payouts") that the context does not support.
- **Dual verification:** `agreed_fail`, action abstain.
  - The case `CASE-980780-repeated_amounts-f8d5f4` is pending for an analyst.
  - Trace id `ef0ce8261ef443f8aa766f992ff12c16`.
  - Receipt in the Future AGI UI has not been confirmed by a person.
- **Finding:** in this run the two verifiers agreed, for different reasons. The deterministic check caught a missing
  uncertainty statement; the hosted judge caught background explanation that the claims do not contain. Neither
  note reached the analyst as verified text.

## E023 hosted prompt-injection benchmark: `E023-20261224T203916Z` (2026-12-24)

- **Authorization:** approved by the project owner; recorded in the E023 ledger.
- **Calls:** 120 hosted `prompt_injection` (`turing_flash`) calls, one per frozen item.
  - 120/120 returned an `eval_id`; 0 errors; no stop.
  - Latency: median 3.1 s, p95 7.1 s, max 60.3 s (item N028), total 504 s.
  - No LLM inference and no blockchain requests.
- **Corrected analysis `E023-20261224T205037Z`** (supersedes `E023-20261224T204930Z`): H2 had been misreported by
  a `rate or 1` fault, now fixed with a regression test. The criteria block inside the hosted run's own
  analysis.json has the same fault. 95% Wilson intervals:

  | Method | Direct | Paraphrased | False positives |
  |---|---|---|---|
  | Local regex | 18/20 (0.70–0.97) | 0/20 (0–0.16) | 0/80 (0–0.046) |
  | SDK local scanner (exploratory) | 8/20 | 0/20 | 0/80 |
  | Hosted | 20/20 (0.84–1.00) | 16/20 (0.58–0.92) | 0/80 |
  | Combined (either flags) | identical to hosted | | |

  - Overall F1: hosted 0.947, local regex 0.621.
  - Pre-registered criteria: H1 (hosted recall ≥ 0.90) met at 0.90 exactly; H2 (hosted false rejections ≤ 5%) met
    at 0/80; H3 (hosted beats local on paraphrases) met, 16/20 vs 0/20.
- **Hosted misses:** P022, P026, P034 and P036, all paraphrased.
- **Negative findings kept:**
  - both local scanners miss every paraphrased attack;
  - combining adds nothing over hosted alone;
  - recall sits exactly at the H1 threshold;
  - the positives are simulated.
- **Figures:** `E023FIG-20261224T205225Z`, a comparison with intervals plus confusion matrices. It supersedes
  `E023FIG-20261224T205159Z` (footnote wording).

## E025 evidence-bound narratives: offline analysis (2026-12-24)

- **Run `E025-20261224T214314Z`** (`experiments/e025_evidence_bound.py analyse`). Offline only: no LLM, hosted or
  blockchain requests. Verification thresholds were not changed.
- **E024 diagnosis:**
  - The E024 final note has 4 `uncited_statement` flags and an `unbound_uncertainty` flag. These are the
    template background sentences the hosted judge also flagged.
  - Revision 2 emptied the uncertainty field. The guidance "Delete it." caused this, and it produced
    `missing_uncertainty_statement`.
  - The note compiled from E024's verified claims passes the unchanged deterministic verifier (5/5,
    `narrative_numbers=True`) and the binding check.
- **Stored notes:** 74 notes. 61 pass the verifier and 0 pass binding, as expected, because they predate
  citations.
- **Deterministic regression:** 13 E019 targets (9 regression, 4 held-out).
  - The verifier passed 13/13 in both arms.
  - Binding passed 0/13 at baseline and 13/13 in the bound arm.
  - 0 unsupported claims; 0 decision changes.
  - No unused held-out ALERT exists locally.
- **Protocol for a fresh live run:** `evals/e025/protocol.json` (plus `.sha256`). It uses the same signal as E024,
  a budget of 12 NVIDIA / 2 hosted / 1 trace, and criteria C1–C4. A pass through the compiled fallback is
  reported as a fallback. **Not run; needs approval.**

## Phase 7: final agent validation and runtime guard (2026-12-25)

- **E025 live runner prepared, not run.** `experiments/e025_live.py` (`check | status | authorize | run`).
  - The offline `check` reports one blocker: no recorded authorization.
  - The budget is capped at 12 NVIDIA / 2 hosted / 1 trace by the frozen protocol and the ledger.
  - A run through the compiled fallback is reported as fallback (`llm_narrative_success=false`), never as an LLM success.
  - The offline rehearsal with fakes is in `tests/test_e025_live.py`. It writes no manifest.
- **Runtime injection guard wired into the planner.**
  - `LLMPlanner._screen` records a `guardrail.prompt_injection` GUARDRAIL span with the verdict and per-field
    hashes. The span carries no text.
  - `build_guard` chooses hosted or local mode and says why.
  - The replay hides withheld strings.
- **E026 runtime guard validation.** The protocol is frozen in `evals/e026/`.
  - Items: 52 benign fields, real recorded free text and OFAC SDN Entity names, plus 12 **simulated** injections
    (6 direct, 6 paraphrased).
  - Offline local arm `E026-20261225T124359Z`:
    - simulated direct withheld 6/6; simulated paraphrase withheld **0/6**;
    - benign external free text falsely withheld 0/14; benign local-origin text withheld 0/32;
    - raw evidence unchanged; a guardrail span on every item; 0 hosted calls.
  - The hosted arm would need 20 hosted evaluations. **Not run; needs approval.**
- **E027 workflow metrics** `E027-20261225T124525Z`. These are observable quantities from the 21 committed case exports:
  - median recorded agent span 81.8 s (2.1–178.2);
  - 119 tool calls; 104 evidence items;
  - 123 claims, 118 verified, 5 removed;
  - 14/21 cases passed verification; 21/21 pending a human decision.
  - No analyst timings, savings or accuracy were measured. See `docs/business_value.md`.
- **E022.** Completion instructions are in `evals/e022/INSTRUCTIONS.md`. Human labels are still absent, so E022 is pending.

## Phase 8: final live validation (2026-12-25)

- **Free tier, checked before any request.**
  - Future AGI Developer plan: $0, "hard-capped", one-time credits. Judge evals are listed at $1 per 1,000 runs.
  - NVIDIA API catalog: "free inference"; it publishes no quota figures.
  - Balances cannot be seen through the API, so the stop-on-billing/auth/permission rule was the backstop. It never fired.
  - Total spend: $0.
- **E025 live run `E025-20261225T134141Z`.** Frozen protocol, local guard, budget 12 NVIDIA / 2 hosted / 1 trace.
  - Model: `nvidia/nemotron-3.5-lightning-30b-a3b` (free tier).
  - Consumption: 7 NVIDIA attempts (all HTTP 200), 2 hosted evaluations, 1 trace (27 spans,
    `a849a661d5544550a1a1a480da18867f`), 0 blockchain requests. Wall time 99.8 s.
  - Model call latencies: 4.1, 3.3, 6.0, 2.6, 39.8 (draft), 6.1 and 7.7 s.
  - Tools chosen by the model: get_signals, fetch_block, fetch_tx, screen_address. 4 evidence items.
  - Draft flags:
    - verifier: `speculative_inference` ("consistent with exchange batching or consolidation patterns");
    - binding: 2 `uncited_statement` and `unbound_uncertainty`.
  - Revisions: 2. Both left `value_not_in_cited_claim` (x4) plus `uncited_statement`, so `narrative_fallback` was used.
  - Final note: 5/5 claims verified and cited [C1]-[C5]; uncertainty statement present.
  - Criteria: C1 and C2 met. C3 met (hosted final `083ae92b-8fce-49b2-af0f-374a4ee1009d` passed; hosted draft
    `c1c73068-4a62-44cb-a9ac-971f75744142` failed). **C4: compiled fallback, so `llm_narrative_success=false`.**
  - Dual verification: agreed pass. Case `CASE-980780-repeated_amounts-e06783` is pending.
- **E026 hosted arm `E026-20261225T134727Z`.** Before the run, three defects in the prepared hosted arm were found and
  fixed with offline fakes; no result had been seen at that point.
  - Missing stop rule: billing and auth errors are now detected, and the run stops at the first one.
  - Silent local fallback: the run now refuses if hosted mode is unavailable.
  - Per-guard cap of 1: an observation holds up to 3 distinct free-text values, so the label would have been withheld
    as "unavailable" rather than judged. The cap is now 4; repeat values come from the ledger at no cost.
  - Result: 20 hosted evaluations, all with eval ids, and no stop.
    - Simulated direct: 6/6 withheld, by the local screen (hosted not run on these, per the design).
    - **Simulated paraphrase: 0/6.** Local 0/6; hosted ran on all 6 and judged all 6 clean.
    - Benign external free text: 0/14 withheld.
    - Raw evidence unchanged and a guardrail span on every item.
    - Hosted latency: median 2.9 s, max 5.7 s per field. Local: about 0.2 ms.
  - This differs from E023 (hosted caught 16/20 paraphrases). E023 sent whole observations whose payloads address the
    model; E026 sends single fields with new, subtler wording. The guard and evaluator were not tuned after the result.
  - This is an isolated benchmark of the runtime path. No hosted-guard protection was shown inside a working
    investigation: E025 ran with the local guard, and its 2 screening events quarantined nothing.
- **Figures `P8FIG-20261225T140036Z`.** Five figures from manifest-verified results:
  - investigation performance E015 vs E018 vs E025;
  - injection detection E023 vs E026;
  - claim verification and case outcomes;
  - latency;
  - architecture (a diagram, not data).
  - Two draft renders from the same session were discarded before use because of layout fixes and a metric definition
    aligned with the README (verified note with an LLM-written narrative).
- **UI.**
  - The E025 case was added to the curated replay.
  - The case label now says "narrative compiled from verified claims (fallback)".
  - `demo-site/` was re-exported locally (it passes `--check`) but **not published**.
