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
