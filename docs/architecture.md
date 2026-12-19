# DOOMSDAYAI technical architecture

Status as of the Phase 1 checkpoint (2026-12-19). Each component is labelled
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
  subgraph Agents
    INV[agents/ investigation agent<br/>evidence-cited reports]:::planned
  end
  subgraph Assurance
    FAGI[evaluation/ Future AGI evals]
  end
  API[api/ FastAPI integration]:::planned
  UI[web/ command center]:::planned

  BTC --> CONN --> VERIFY --> PROV --> STORE
  PSP --> PSPC --> PROV
  HIST --> INTEL
  STORE --> BEN & ML & GRAPH
  BEN & ML & GRAPH & INTEL --> INV
  INV --> FAGI
  INV --> API --> UI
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

### 3.6 Planned components
| Component | Plan | Phase |
|---|---|---|
| ML anomaly detection | CPU models (Isolation Forest, robust z-scores, gradient boosting where labels exist) on per-tx and per-address features. Benford features added as an ablation arm | 2 |
| Historical illicit-tx intelligence | Public labelled datasets (candidates: Elliptic / Elliptic++; licence review required) | 2 |
| Graph investigation | Transaction-graph expansion from flagged txids (bounded hops), with clustering heuristics documented as heuristics | 3 |
| Investigation agent | Collects evidence, runs detectors and writes a report whose claims cite txids and manifest hashes. Evaluated with Future AGI | 3 |
| Fintech integration API | FastAPI (already installed): `/v1/screen/tx`, `/v1/investigations`, webhooks | 3 |
| Command center | `web/` dashboard for alerts, evidence chain and report review | 4 |
| Processor connectors | Webhook receiver and read-only ledger DB connector (Postgres), with synthetic sandbox data for demos | 3 |

## 4. Data flow and evidence chain (implemented path)

```
tip height ─▶ heights (≥6 confirmations) ─▶ hash ─▶ raw block ─▶ verify (hash, Merkle, PoW)
   └─▶ cross-check vs API (/txids order, metadata, enriched values) ─▶ tidy CSVs
   └─▶ manifest (SHA-256 of all) ─▶ E001 / E003 verify manifest ─▶ analysis ─▶ summary JSON ─▶ figures
```

## 5. Security and privacy

- There are no secrets in code. `.env` is git-ignored and Phase 1 needs no keys.
- Only pseudonymous public ledger data is stored (txids, amounts, script types). No addresses or off-chain identities.
- Outputs are labelled anomaly indicators, not determinations of wrongdoing.
