# DOOMSDAYAI

**Agentic financial crime detection and prevention support for fintechs, payment processors and
cryptocurrency platforms.**

Eterniti Squad · Future AGI Hacks · Track: Real Business Problems

> Status: **Phase 1 complete** (2026-12-19). The foundations are built and tested: verified Bitcoin
> ingestion, Benford's Law forensics with applicability gating, Future AGI evaluation and a provenance
> layer. Detection models, the investigation agent, the API and the command center are planned.
> See [docs/checkpoints/phase1_checkpoint.md](docs/checkpoints/phase1_checkpoint.md).

## What it does (target system)

DOOMSDAYAI monitors financial activity through existing infrastructure, with no CSV uploads. It flags
statistical and behavioural anomalies and runs autonomous, **evidence-backed** investigations. Every
claim cites verifiable artefacts. Future AGI evaluations check the reliability of the agent's output.

| Capability | Status |
|---|---|
| Live Bitcoin blockchain integration (bounded, read-only, cryptographically verified) | Implemented |
| Benford's Law statistical forensics with sample-size and applicability validation | Implemented |
| Future AGI evaluation and reliability checks | Implemented (reference matching); report evals planned |
| Reproducible evidence: timestamps, SHA-256 manifests, verification | Implemented |
| Machine learning anomaly detection | Planned (Phase 2) |
| Historical illicit transaction intelligence | Planned (Phase 2) |
| Graph-based investigation | Planned (Phase 3) |
| Autonomous investigation agent | Planned (Phase 3) |
| Fintech integration API (FastAPI) | Planned (Phase 3) |
| Investigation command center (`web/`) | Planned (Phase 4) |

Architecture: [docs/architecture.md](docs/architecture.md).

## Phase 1 headline results (all from verified runs)

- **6 real mainnet blocks** (heights 980,788–980,793) were retrieved with 43 bounded requests. Every block
  passed header-hash, Merkle-root and proof-of-work verification, and matched the API's txid list and metadata.
  The snapshot holds 27,669 transactions and 64,832 outputs.
- **Future AGI `equals` (agent-learning-kit 0.3.8)** scored a correct real txid 1.0 and an incorrect one 0.0,
  with zero network connections. Two behaviours are documented: it is case-insensitive by default
  (a false match for case-sensitive Base58 references) and it does not trim whitespace.
- **Benford calibration (simulated controls).** χ² holds its nominal 5% false-positive rate, but it rejects a
  practically conforming distribution 99% of the time at n = 30,000. Nigrini's MAD bands mislabel exact Benford
  data as nonconforming 91% of the time at n = 100. This is why the library gates on sample size.
- **Bitcoin output values do not follow Benford's Law** (first-digit MAD 0.0196, n = 51,561). This reflects protocol
  and usage structure (zero-value OP_RETURN outputs, repeated fixed amounts, anchor outputs, round numbers).
  It is not evidence of crime. See [research/limitations.md](research/limitations.md).

![First-digit test on Bitcoin output values](results/figures/fig_e003_btc_first_digit.png)

## Quick start (Windows PowerShell)

```powershell
# existing environment; do not recreate
.venv\Scripts\python.exe -m pytest                         # 189 offline tests
.venv\Scripts\python.exe -m pytest -m network              # 2 live API tests
.venv\Scripts\python.exe -m experiments.e002_bitcoin_snapshot
.venv\Scripts\python.exe -m experiments.e001_futureagi_reference_eval
.venv\Scripts\python.exe -m experiments.e003_benford
```

No API keys are needed for Phase 1. Copy `.env.example` to `.env` only when a later phase needs keys.
`ALLOW_PAID_INFERENCE` stays `false`.

## Repository layout

```
src/            connectors/ forensics/ evaluation/ provenance.py   (agents/ api/ detection/ compliance/: planned)
experiments/    e001_*, e002_*, e003_*  (one module per experiment)
configs/        experiment YAML configs
tests/          offline unit tests + fixtures/ (real, checksummed) + opt-in network tests
data/           raw/ processed/ (git-ignored) · manifests/ provenance/ (tracked)
results/        raw/ processed/ figures/
research/       protocol, datasets, experiment log, limitations, AI assistance, plotting/
docs/           architecture, checkpoints
web/            command center (planned)
```

## Research integrity

- All results come from runs whose SHA-256 manifests verify. Superseded runs are listed in
  `data/manifests/SUPERSEDED.json` and kept, not deleted.
- Negative findings are reported in [research/limitations.md](research/limitations.md).
- Benford deviations are **anomaly indicators, not proof of fraud**. Their incremental value will be tested by
  controlled ablation ([research/protocol.md](research/protocol.md)).
- AI assistance is disclosed in [research/ai_assistance.md](research/ai_assistance.md).

## Licence and data

Bitcoin data is public ledger data retrieved from the open-source Esplora API
(see [research/datasets.md](research/datasets.md)). A project licence has not been chosen yet (open decision).
