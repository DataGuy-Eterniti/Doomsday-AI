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
