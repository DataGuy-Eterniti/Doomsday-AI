# DOOMSDAYAI

> **Current status: Phase 4 offline validation increment (2026-12-20), incomplete acceptance.**
> Authenticated local analyst workflow, provisional E006 evaluation, alert calibration, and local Future AGI
> investigation checks are implemented. Live LLM validation and hosted tracing remain blocked by credentials;
> independent evaluation remains pending. See [Phase 4 checkpoint](docs/checkpoints/phase4_checkpoint.md),
> [local operations](docs/phase4_operations.md), and [proposed commit inventory](docs/phase4_commit_inventory.md).
> Earlier phase descriptions and metrics below are retained as historical context.

**Agentic financial crime detection and prevention support for fintechs, payment processors and
cryptocurrency platforms.**

Eterniti Squad · Future AGI Hacks · Track: Real Business Problems

> Status: **Phase 3 checkpoint** (2026-12-19). A real sanctions screening case ran end to end on historical mainnet
> data: OFAC SDN list → screening hit → agent case note → 11/11 claims verified → pending analyst review in the UI.
> See [docs/checkpoints/phase3_checkpoint.md](docs/checkpoints/phase3_checkpoint.md) and the handoff notes in
> [docs/HANDOFF.md](docs/HANDOFF.md). Earlier: [phase2](docs/checkpoints/phase2_checkpoint.md),
> [phase1](docs/checkpoints/phase1_checkpoint.md).

## The business problem

A compliance analyst at a crypto exchange or fintech has to work through anomaly alerts. Each alert needs evidence
gathered from the chain, and an AI that invents a txid or an amount is worse than no AI at all. DOOMSDAYAI watches
confirmed blocks and raises statistical anomaly signals. An agent investigates each signal with bounded tools and
writes a case note in which **every claim cites a txid, address or block hash**. A verifier re-fetches every cited
item and removes anything that does not match. The case then waits for a named analyst to approve or dismiss
escalation. Nothing is blocked, frozen, accused or filed automatically.

## What it does (target system)

DOOMSDAYAI monitors financial activity through existing infrastructure, with no CSV uploads. It flags
statistical and behavioural anomalies and runs autonomous, **evidence-backed** investigations. Every
claim cites verifiable artefacts. Future AGI evaluations check the reliability of the agent's output.

| Capability | Status |
|---|---|
| Live Bitcoin blockchain integration (bounded, read-only, cryptographically verified) | Implemented |
| Benford's Law statistical forensics with sample-size and applicability validation | Implemented |
| Future AGI evaluation and reliability checks | Implemented: reference matching (E001) and case-note hallucination evals (E005) |
| Reproducible evidence: timestamps, SHA-256 manifests, verification | Implemented |
| Machine learning anomaly detection on labelled data | Planned (BitcoinHeist verified, download deferred) |
| Historical illicit transaction intelligence | Planned |
| Graph-based investigation | Planned (Phase 3) |
| Block monitor (6+ confirmations, SQLite checkpoint, request budget, health) | Implemented (Phase 2) |
| Empirical anomaly signals (rolling per-cohort baselines, outliers, repeated amounts) | Implemented (Phase 2) |
| Investigation agent (tools, case memory, planning; LLM or deterministic planner) | Implemented (Phase 2); LLM planner tested offline only, no key configured yet |
| Hallucination control (re-fetch and verify every cited claim) | Implemented (Phase 2); evaluated in E005 |
| Human approval (pending → approved/dismissed, append-only audit log) | Implemented (CLI, plus the analyst web UI in Phase 3) |
| OFAC SDN sanctions screening (official list, exact address match, coverage recorded) | Implemented (Phase 3); real case E008 |
| Backfill with stated request/byte budget | Implemented (Phase 3); 30-block pilot run, 500-block run awaiting approval |
| Future AGI tracing | Wired, with a one-command check (`verify-tracing`); inactive without FI keys and **not yet verified** |
| Fintech integration API (FastAPI) | Planned (Phase 3) |
| Investigation command center (`web/`) | Planned (Phase 4) |

Architecture: [docs/architecture.md](docs/architecture.md).

## Phase 3 headline results (all from verified runs)

- **A real sanctions screening case (E008).**
  - The official OFAC SDN list (published 12/18/2026) gave 531 distinct Bitcoin addresses.
  - A listed address was chosen by a fixed rule, and its historical transaction was traced to block 617123.
  - Screening that block found 5 hits on addresses listed under one SDN entry.
  - The agent's note had 11 claims, each re-fetched and verified. The case is pending human review.
  - Hits are worded as "screening hits for analyst review", never as findings of wrongdoing.
- **Alert-rate pilot (E009, 30 consecutive blocks).** At untuned default thresholds, 28% of evaluable blocks raised at
  least one statistical ALERT. That is too many for production triage, and it is reported as a negative finding.
  The baselines need a longer window (the 500-block backfill awaits approval).
- **The LLM planner is ready but not yet run live** (no free-tier key yet). The fallback and the per-case planner log
  are implemented and tested.

## Phase 2 headline results (all from verified runs)

- **Live end-to-end (E004).** 8 final mainnet blocks (980792–980799) were ingested and verified with 17 requests.
  No signal reached ALERT, so **no case was opened**, and that is reported as the outcome. A labelled
  demonstration case on the strongest non-alert signal (6,250,000 sats × 194 outputs in block 980799) then ran
  agent → verification: 5/5 claims re-fetched and verified; the case is pending analyst review.
- **Hallucination control (E005, 30 scenarios on real data).** The deterministic verifier caught 17/17 planted
  hallucinations with 0/13 false rejects. Verifier v1 caught 15/17; the eval exposed the "right number, wrong field"
  and "proves" gaps, which were then fixed.
- **Future AGI local metrics (E005).** On whole notes, `faithfulness`, `groundedness`, `hallucination_score` and
  `claim_support` could not separate good from bad notes (all 13 good or abstaining notes were flagged; AUC
  0.48–0.66). With prose evidence and claims-only scoring, faithfulness caught every wrong number but missed the field
  swap and the overclaim. They are complementary signals, not the gate.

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
.venv\Scripts\python.exe -m pytest                         # 330 offline tests
.venv\Scripts\python.exe -m pytest -m network              # 2 live API tests
.venv\Scripts\python.exe -m experiments.e002_bitcoin_snapshot
.venv\Scripts\python.exe -m experiments.e001_futureagi_reference_eval
.venv\Scripts\python.exe -m experiments.e003_benford

# Phase 2: analyst workflow
.venv\Scripts\python.exe -m src.cli run-e2e                                  # live poll -> signals -> agent -> verify -> pending case (E004)
.venv\Scripts\python.exe -m src.cli run-e2e --demo-if-no-alert               # labelled demo case if nothing alerts
.venv\Scripts\python.exe -m src.cli cases list --db data/state/<run>.sqlite
.venv\Scripts\python.exe -m src.cli cases show <CASE_ID> --db data/state/<run>.sqlite
.venv\Scripts\python.exe -m src.cli cases approve <CASE_ID> --analyst <name> --reason "<why>" --db data/state/<run>.sqlite
.venv\Scripts\python.exe -m experiments.e005_hallucination_evals run --label <label> [--fagi-context prose] [--fagi-output claims]

# Phase 3
.venv\Scripts\python.exe -m experiments.e007_ofac_sanctions                 # official OFAC SDN list -> XBT extract (~30 MB, 50 MB cap)
.venv\Scripts\python.exe -m experiments.e008_sanctions_case                 # real screening case end to end -> pending case
.venv\Scripts\python.exe -m experiments.e009_backfill --blocks 30 --dry-run # states the request/byte budget first
.venv\Scripts\python.exe -m experiments.e010_live_planner                   # needs GROQ_API_KEY or GEMINI_API_KEY
.venv\Scripts\python.exe -m src.cli verify-tracing                          # needs FI_API_KEY and FI_SECRET_KEY
.venv\Scripts\python.exe -m src.cli ui --db data/state/E008-20261219T144218Z.sqlite   # http://127.0.0.1:8000
```

No API keys are required. Without a key the agent uses the deterministic planner, and tracing stays local.
To use an LLM planner or Future AGI tracing, copy `.env.example` to `.env` and add a free-tier `GROQ_API_KEY` or
`GEMINI_API_KEY`, and/or `FI_API_KEY` plus `FI_SECRET_KEY`. `ALLOW_PAID_INFERENCE` stays `false`.

## Repository layout

```
src/            connectors/ forensics/ evaluation/ provenance.py state.py cli.py
                llm/ monitoring/ detection/ agents/ compliance/ observability/ ui/ pipeline.py
experiments/    e001_* … e010_*  (one module per experiment; E004 = src.cli run-e2e; E006 = held-out evals)
evals/          e005/ hallucination eval set · e006/ held-out set template (for a human to write)
configs/        experiment YAML configs
tests/          offline unit tests + fixtures/ (real, checksummed) + opt-in network tests
data/           raw/ processed/ state/ (git-ignored) · manifests/ provenance/ (tracked)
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
(see [research/DATASET_REGISTER.md](research/DATASET_REGISTER.md)). A project licence has not been chosen yet (open decision).
