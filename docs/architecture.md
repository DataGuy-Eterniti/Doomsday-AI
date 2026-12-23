# DOOMSDAYAI technical architecture

Status as of the Phase 3 checkpoint (2026-12-19). Each component is labelled
**[implemented]**, **[partial]** or **[planned]**. Only implemented components have tests and evidence.

## 1. Design goals

1. **No manual uploads.** Data enters through connectors to existing infrastructure: public blockchains,
   processor webhooks, ledger databases and message queues. CSV upload is not a supported path.
2. **Evidence first.** Each alert and investigation step cites verifiable artefacts (hashes, txids, manifests).
   The system supports human investigators and does not make accusations.
3. **Bounded and safe.** Connectors are read-only, rate-limited and budgeted. There is no paid inference by default.
4. **Measured, not asserted.** Each detector's contribution is quantified with controlled comparisons and
   checked continuously with Future AGI evaluations.

## 2. Component view

```mermaid
flowchart LR
  subgraph Sources
    BTC[(Bitcoin mainnet<br/>Esplora API)]
    PSP[(Processor webhooks /<br/>ledger DB)]:::planned
    HIST[(Labelled illicit-tx<br/>datasets)]:::planned
  end
  subgraph Ingestion
    CONN[connectors/bitcoin.py<br/>bounded read-only client]
    VERIFY[connectors/bitcoin_raw.py<br/>hash + Merkle + PoW verification]
    PSPC[connectors/psp_*]:::planned
  end
  subgraph Evidence
    PROV[provenance.py<br/>SHA-256 manifests]
    STORE[(data/raw, data/processed,<br/>data/manifests)]
  end
  subgraph Analysis
    BEN[forensics/benford.py<br/>+ applicability.py]
    ML[detection/ anomaly models]:::planned
    GRAPH[graph investigation]:::planned
    INTEL[historical intelligence]:::planned
  end
  subgraph Monitoring
    MON[monitoring/ block monitor<br/>6 conf, budget, SQLite checkpoint]
    SIG[detection/signals.py<br/>empirical baselines]
  end
  subgraph Agents
    INV[agents/investigator.py<br/>planner + tools + case memory]
    VER[agents/verification.py<br/>re-fetch + claim checks]
    CASE[compliance/cases.py<br/>pending → approved/dismissed]
  end
  subgraph Assurance
    FAGI[evaluation/ + E005<br/>Future AGI local evals]
    TRACE[observability/tracing.py<br/>local spans; FI OTel if keys]
  end
  API[api/ FastAPI integration]:::planned
  UI[web/ command center]:::planned

  BTC --> CONN --> VERIFY --> PROV --> STORE
  CONN --> MON --> SIG --> INV
  BEN --> SIG
  INV --> VER --> CASE
  CONN -.re-fetch.-> VER
  INV -.spans.-> TRACE
  VER --> FAGI
  PSP --> PSPC --> PROV
  HIST --> INTEL
  STORE --> BEN & ML & GRAPH
  ML & GRAPH & INTEL --> INV
  CASE --> API --> UI
  classDef planned stroke-dasharray: 5 5,color:#666
```

## 3. Components

### 3.1 Bitcoin connector [implemented]
`src/connectors/bitcoin.py`, documented API: <https://github.com/Blockstream/esplora/blob/master/API.md>

- GET only. Hosts are allow-listed (`blockstream.info`, `mempool.space`) and must use HTTPS.
- Hard request budget per client. Minimum spacing between requests (default 0.5 s, 1.0 s in E002).
  Up to 3 retries with exponential backoff on 429/5xx. 8 MiB streamed response cap.
- Txids, hashes and heights are validated before any URL is built, so path injection is not possible.
- Every request is logged with UTC time, URL, status, byte count, latency and the response SHA-256.

### 3.2 Block verification [implemented]
`src/connectors/bitcoin_raw.py` parses consensus-serialised blocks, including SegWit (BIP-141/144), and checks:

1. `dSHA256(header)` equals the requested block hash.
2. The Merkle root recomputed from the parsed txids equals the header field.
3. The header hash satisfies the proof-of-work target in `bits`.
4. All bytes are consumed.

If all four pass, every amount used downstream is exactly what the network committed to.
A test shows that a 1-bit change to a historical output value breaks the Merkle check.

### 3.3 Provenance layer [implemented]
`src/provenance.py` provides run IDs, ISO-8601 UTC timestamps, SHA-256 hashing, deterministic gzip (mtime=0),
canonical JSON, environment snapshots (Python, key packages, git state), manifests and `verify_manifest`.

### 3.4 Benford forensics [implemented]
`src/forensics/benford.py` and `applicability.py`:

- Tests: first digit, second digit, first two digits.
- Statistics: Pearson χ² with closed-form p-values; MAD with Nigrini (2012) conformity bands;
  per-digit Z with continuity correction; SSD.
- Applicability gate: Cochran minimum n (110 / 59 / 1146), recommended n, orders of magnitude (P1 to P99),
  excluded-value fraction, value duplication, right skew and round-number share. Status is one of
  `applicable`, `applicable_with_warnings` or `not_applicable`.
- Every result carries the project caveat. Notes flag small-n MAD bias and large-n χ² excess power.

### 3.5 Evaluation [implemented: reference matching]
`src/evaluation/reference_match.py` wraps the Future AGI `agent-learning-kit` local metric `equals` and adds a
validating canonical txid matcher. Later phases will add evaluations of investigation reports:
groundedness against cited evidence, hallucinated-txid detection and task completion.

### 3.6 Phase 2 components [implemented]

| Component | File | Behaviour |
|---|---|---|
| Model providers | `src/llm/` | Groq or Gemini free tier through the OpenAI-compatible API; keys come from `.env` and never appear in errors or logs. Paid providers are refused unless `ALLOW_PAID_INFERENCE=true`. No key means the deterministic planner. Call budget is `LLM_MAX_CALLS`. |
| Block monitor | `src/monitoring/` | Polls the tip and ingests only final blocks (6+ confirmations). Backfills on first run, then works from a SQLite checkpoint. Skips duplicates, checks prev-hash continuity and verifies every block. Per-poll request budget; health status; offline replay source. |
| Signals | `src/detection/signals.py` | `benford_theoretical` (INFO only, never alerts), `empirical_digit_profile` (Jensen–Shannon divergence vs a rolling per-script-type baseline, bootstrap threshold), `amount_outliers` (robust log z plus a Poisson tail), `repeated_amounts` (robust z AND above every reference max). Each returns a score and evidence, or INSUFFICIENT_EVIDENCE. |
| Evidence store | `src/agents/evidence.py` | Bounded, cached tx/block/address fetches in SQLite (immutable items cached; addresses have a 10-minute TTL; unconfirmed txs are never cached). `fresh=True` bypasses the cache for verification. |
| Tools and case memory | `src/agents/tools.py` | `get_signals`, `fetch_block`, `fetch_tx`, `fetch_address_history`, `verify_claim`. A per-case evidence list (E1…, each with SHA-256) and a tool-call budget. Errors come back as observations, not crashes. |
| Investigator | `src/agents/investigator.py` | Uses the LLM planner (JSON tool-call protocol, one revision pass after verification feedback) or the deterministic planner. Produces a structured note (JSON plus text) in which every claim carries `refs` (type, id, field, value). |
| Claim verifier | `src/agents/verification.py` | Re-fetches every cited item. Outcomes: VERIFIED / CONTRADICTED / UNSUPPORTED / UNVERIFIABLE. Identifiers are case-sensitive. Numbers and ids in the text must be backed by references; field binding; allegation, overclaiming, action and uncertainty policy. Unsupported claims are removed. If nothing verifies, the note becomes "insufficient evidence". |
| Case store | `src/compliance/cases.py` | Cases start `pending`. Only a named human analyst with a reason can move a case to `approved` or `dismissed`, and those states are final. The audit log is append-only (SQLite triggers). |
| Tracing | `src/observability/tracing.py` | Local spans are always recorded (AGENT, TOOL, LLM, GUARDRAIL, CHAIN). Future AGI OTel export happens only when both FI keys are present, and is reported as unverified until spans are seen in the UI. |
| CLI | `src/cli.py` | `run-e2e`, `monitor`, `signals`, `investigate`, `cases list/show/audit/approve/dismiss`. |

### 3.7 Phase 3 components [implemented]

| Component | File | Behaviour |
|---|---|---|
| OFAC SDN connector | `src/connectors/ofac.py` | Bounded GET of the official SDN.XML. Every redirect hop is checked against a host allow-list (including OFAC's GovCloud S3 bucket). Pre-signed URLs are redacted. Hard 50 MB cap. Parses XBT ids, keeping published case and reporting invalid ids. `SanctionsList` does exact, case-sensitive lookup and checks the extract checksum on load. |
| Address derivation | `src/connectors/addresses.py` | Base58Check and bech32/bech32m from standard scripts. Stored in `outputs.address` (migrated in place for older DBs). |
| Screening signal | `src/detection/screening.py` | `sanctions_screening` → `SCREENING_HIT` / NORMAL / INSUFFICIENT_EVIDENCE. Screens all block outputs, plus bounded input pages (Esplora prevouts, 25 transactions per request). Records coverage and list version. |
| Agent additions | `src/agents/tools.py`, `investigator.py`, `verification.py` | `screen_address` tool. `fetch_tx` and address history screen what they return. `sanctions` reference type in the verifier. Screening note template and disclaimer. LLM failure falls back to the deterministic planner (recorded). The per-case `planner_log` holds every LLM thought and action, the plan, verifier feedback and revisions. |
| Pipeline helpers | `src/pipeline.py` | Shared investigator construction, the verified sanctions-list loader, and investigate → verify → pending case → evidence files (including `<case>.planner_log.json`). Cases open on ALERT or SCREENING_HIT. |
| Analyst UI | `src/ui/app.py` (`python -m src.cli ui`) | Case queue (pending / approved / dismissed), case detail (every claim with its cited evidence, claimed vs source values and verification outcome; plan, planner log and tool calls; audit log), and approve/dismiss forms that write the audit log through `CaseStore.decide`. FastAPI and Jinja2 with autoescaping, no JavaScript. **No authentication yet.** |
| Backfill | `experiments/e009_backfill.py` | A contiguous range of final blocks, oldest first. Reuses verified local raw blocks. `--dry-run` states the budget. Hard request and MB caps. Per-signal alert rates. |
| Tracing check | `verify_tracing` in `src/observability/tracing.py` (`python -m src.cli verify-tracing`) | Emits and flushes a 3-span test trace when FI keys exist, and reports the session id to look up in the UI. Never marks export as verified by itself. |

### 3.8 Planned components
| Component | Plan | Phase |
|---|---|---|
| ML anomaly detection | CPU models (Isolation Forest, robust z-scores, gradient boosting where labels exist) on per-tx and per-address features. Benford features added as an ablation arm | 2 |
| Historical illicit-tx intelligence | Public labelled datasets (candidates: Elliptic / Elliptic++; licence review required) | 2 |
| Graph investigation | Transaction-graph expansion from flagged txids (bounded hops), with clustering heuristics documented as heuristics | 3 |
| Fintech integration API | FastAPI (already installed): `/v1/screen/tx`, `/v1/investigations`, webhooks | 3 |
| Command center | `web/` dashboard for alerts, evidence chain and report review | 4 |
| Processor connectors | Webhook receiver and read-only ledger DB connector (Postgres), with synthetic sandbox data for demos | 3 |

## 4. Data flow and evidence chain (implemented paths)

Agent path (Phase 2, `python -m src.cli run-e2e`):

```
live poll (final blocks) ─▶ verify block ─▶ SQLite outputs ─▶ signals (+ evidence)
   └─▶ ALERT ─▶ investigator: plan ▸ tools (bounded, cached) ▸ case memory ▸ draft note
   └─▶ verifier: re-fetch every cited item ▸ remove or flag unsupported ▸ final note
   └─▶ case = pending ─▶ named analyst approves or dismisses (audit log) ─▶ E004 manifest
```

Phase 1 research path:

```
tip height ─▶ heights (≥6 confirmations) ─▶ hash ─▶ raw block ─▶ verify (hash, Merkle, PoW)
   └─▶ cross-check vs API (/txids order, metadata, enriched values) ─▶ tidy CSVs
   └─▶ manifest (SHA-256 of all) ─▶ E001 / E003 verify manifest ─▶ analysis ─▶ summary JSON ─▶ figures
```

## 5. Security and privacy

- There are no secrets in code. `.env` is git-ignored. Keys are read without mutating the environment (except FI
  keys, which are set for the current process only when tracing is enabled) and are never logged.
- Only pseudonymous public ledger data is stored. Since Phase 2 this **includes addresses**: the evidence cache and
  case notes hold address statistics and transaction JSON. No off-chain identity or attribution is stored or inferred.
- With an LLM key configured, tool observations (public ledger data) are sent to the chosen free-tier provider. No
  key, no transmission.
- Outputs are labelled anomaly indicators, not determinations of wrongdoing.
