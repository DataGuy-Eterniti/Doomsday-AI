# Phase 1 development checkpoint

**Date:** 2026-12-19 · **Team:** Eterniti Squad · **Internal target:** 2027-01-05 (17 days left) ·
**Final deadline:** 2027-01-07 19:29 WAT

## Summary

Phase 1 is complete. All 12 assigned items are done, and every result below comes from executed runs whose SHA-256
manifests verify. Phase 1 delivers the system's foundations: verified live Bitcoin ingestion, a gated Benford
forensics library, offline Future AGI evaluation and a provenance layer. It does not yet include detection models,
the agent, the API or the UI.

## Deliverables

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Inspect workspace, git, dependencies | ✅ | Empty skeleton; no commits; `pip freeze` matched the lock (131 packages); `pip check` clean |
| 2 | CLAUDE.md | ✅ | `CLAUDE.md` |
| 3 | README and architecture | ✅ | `README.md`, `docs/architecture.md` |
| 4 | Research documentation structure | ✅ | `research/` (protocol, datasets, experiment log, limitations, AI assistance) |
| 5 | Future AGI evaluation experiment | ✅ | E001, manifest verified |
| 6 | Bounded read-only Bitcoin connector | ✅ | `src/connectors/bitcoin.py`, `bitcoin_raw.py`, 56 tests |
| 7 | Genuine transactions with reproducible evidence | ✅ | E002: 6 blocks cryptographically verified, 27,669 txs |
| 8 | Benford library | ✅ | `src/forensics/benford.py`, `stats.py` |
| 9 | Sample-size and applicability validation | ✅ | `src/forensics/applicability.py` |
| 10 | Automated tests | ✅ | 189 offline and 2 live, all passing |
| 11 | Raw evidence, timestamps, checksums | ✅ | `data/manifests/`, `data/provenance/`, `results/raw/` |
| 12 | Checkpoint report | ✅ | this file |

## Test results

```
pytest (offline):          189 passed, 2 deselected
pytest -m network (live):    2 passed
  test_benford.py           98   digits, expected values, chi²/normal tails vs SciPy, MAD bands, detection
  test_bitcoin_connector.py 36   allow-list, injection, budget, retries, size cap, throttle, GET-only
  test_bitcoin_raw.py       20   genesis and block 170 verification, tamper detection, SegWit txid/weight
  test_reference_match.py   15   Future AGI equals behaviour, canonical txid matcher
  test_applicability.py     14   Cochran minimums, range, duplication, skew, round numbers
  test_provenance.py         6   checksums, deterministic gzip, manifest tamper detection
```

## Key results

- **Bitcoin connectivity (E002).** Blockstream Esplora: 43 requests out of a 60-request budget, 12.5 MB downloaded,
  about 82 s. Blocks 980,788–980,793 all passed hash, Merkle and PoW checks plus API cross-checks
  (0 mismatches in 300 enriched txs).
- **Future AGI (E001).** agent-learning-kit 0.3.8 local `equals`: correct txid scored 1.0 and incorrect scored 0.0
  (baseline replicated), with 0 network connections and $0 cost. Two documented behaviours: case-insensitive by
  default (a false match on case-sensitive Base58) and no whitespace trimming. On 8 txid probes the canonical
  matcher agreed with ground truth 8/8 and FAGI's default 7/8. These are hand-built probes, not a population estimate.
- **Benford (E003).**
  - Calibration on simulated data confirms H1: MAD bands mislabel exact Benford samples 91% of the time at n = 100,
    and χ² rejects a practically conforming distribution 99% of the time at n = 30,000.
  - Real Bitcoin output values are nonconforming (first-digit MAD 0.0196, n = 51,561), and this holds after
    removing the top-10 repeated amounts.
  - Treat this as a negative finding for naive use. Phase 2 needs empirical, stratified baselines.
- **Figures.** 4 figures × PNG/SVG/PDF in `results/figures/`, rendered from saved JSON and indexed in `FIGURES.json`.

## Resource consumption

| Resource | Used |
|---|---|
| Money | **$0.00**: no paid APIs, inference or compute; no API keys used |
| Compute | Local CPU only. E002 took about 82 s (network-bound), E003 about 55 s, and the test suite about 10–20 s |
| Network | About 12.6 MB total: 43 requests (E002), 6 (fixtures), about 10 (live tests and checks), and pip packages from the local cache |
| Disk | +11 packages in the venv (scipy, matplotlib, pytest and dependencies; venv now 1.1 GB). Data: `data/raw` 7.9 MB and `data/processed` 2.8 MB (both git-ignored), `results` 2.6 MB, fixtures 27 KB |
| Large downloads | None |

## Estimated project completion

About **20%** of the total scope. Foundations (ingestion, verification, provenance, one forensic method,
evaluation harness) are done. The higher-value components remain: ML detection, labelled intelligence,
graph investigation, the agent, the API and the command center.

| Phase | Scope | Target |
|---|---|---|
| 2 | Labelled dataset (after licence check), ML anomaly baselines, H2 ablation with Benford features against empirical baselines, continuous monitoring loop over new blocks | 2026-12-26 |
| 3 | Investigation agent with evidence-cited reports, Future AGI report evaluations, graph expansion, FastAPI integration, processor connector with sandbox data | 2027-01-01 |
| 4 | Command center UI, end-to-end demo, submission write-up, final evidence freeze | 2027-01-05 |

## Research evidence readiness

| Aspect | Status |
|---|---|
| Dataset provenance | Ready for D1 and D2 (hashes, timestamps, reproduction command) |
| Experimental configs | Ready (YAML in `configs/`, recorded in each manifest) |
| Baselines | Instrument baselines ready (synthetic controls, calibration). **Detection baselines not started** |
| Negative findings | Documented (5 items in `research/limitations.md`) |
| Figures | Ready for Phase 1 |
| Reproducibility | Seeded; the E003 re-run reproduced all numbers exactly. Blocks are re-fetchable by hash |
| Claim support for "detects financial crime" | **Not yet.** Needs labelled data and the H2 ablation |

## Remaining blockers and open decisions (need a human)

1. **Labelled illicit-transaction dataset.** Choose a dataset (for example Elliptic or Elliptic++) and confirm its
   licence allows use in the competition. Phase 2's H2 test cannot start without it.
2. **Git.** The repository has no commits. Phase 1 work is untracked. Recommend reviewing and making an initial local
   commit (not pushed).
3. **Future AGI cloud features.** Only local metrics have been used. Turing or cloud evals would need
   `FI_API_KEY`/`FI_SECRET_KEY` and confirmation that usage is free under the hackathon terms.
4. **API redundancy.** The `mempool.space` fallback timed out from this network. Continuous monitoring currently
   depends on `blockstream.info`.
5. **Project licence** is not chosen.
6. **Human review** of AI-assisted code and documentation (`research/ai_assistance.md`).

## Recommended next phase (Phase 2)

1. Resolve blocker 1 and register the dataset in `research/DATASET_REGISTER.md`.
2. Build a continuous, bounded block monitor (polling the tip with a budget per hour) on the existing connector, with
   per-window manifests.
3. Replace "conformity to the theoretical Benford curve" with **deviation from an empirical baseline** (per script type
   and time window). Phase 1 evidence shows raw on-chain amounts never conform.
4. Implement CPU anomaly baselines (Isolation Forest, robust z-scores) and run the pre-registered H2 ablation
   (arms A–D, bootstrap confidence intervals, placebo control).
5. Extend Future AGI evaluation from reference matching to claim-level groundedness for agent reports.
