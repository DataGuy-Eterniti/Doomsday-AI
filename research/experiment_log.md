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
