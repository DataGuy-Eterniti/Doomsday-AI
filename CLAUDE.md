# CLAUDE.md: persistent instructions for DOOMSDAYAI

## Phase 4 session update (2026-12-20)

Read `docs/checkpoints/phase4_checkpoint.md` for the current state. The user authorized AI drafting and
provisional execution of E006, superseding the human-only rule below; independence and human review
must still be reported as pending. Continue offline until credentials are available. Historical sponsored
balances are unverified and have not been activated. No commit, push, publish or deployment is authorized.
The UI now requires configured credentials; run only on loopback. See `docs/phase4_operations.md`.
The older Phase 1–3 descriptions below are historical where the Phase 4 checkpoint differs.

DOOMSDAYAI is an agentic financial crime detection and prevention-support engine for
fintechs, payment processors and crypto platforms. It is the Eterniti Squad entry to
**Future AGI Hacks** (track: Real Business Problems).
Internal submission target is **2027-01-05**. The final deadline is **2027-01-07 19:29 WAT**.

## Hard constraints (never violate)

- **$0 budget.** Do not launch paid inference, paid compute or paid APIs. `ALLOW_PAID_INFERENCE=false`.
  Use CPU, existing dependencies, and free public APIs within fair use. Do not reuse credits from previous competitions.
- **Do not push, deploy or publish** (GitHub, Vercel, artifacts, etc.) without explicit human approval.
  Do not commit unless asked. Do not create duplicate repositories.
- **Never expose credentials.** `.env` is git-ignored; only `.env.example` (empty values) is tracked.
  Never print, log or write keys into results, manifests or docs.
- **Do not spawn subagents.**
- **Never fabricate results.** Every reported number must come from a run whose manifest verifies.
  Report negative findings and failures as faithfully as successes.
- **Benford's Law deviations are anomaly indicators, not proof of fraud.** Every user-facing
  Benford output must carry `src.forensics.benford.CAVEAT` and the applicability status.
  Its incremental value must be established by controlled model comparison (ablation), not asserted.
- **Bitcoin connector is read-only and bounded.** Use HTTP GET only, allow-listed HTTPS hosts, a request
  budget, and rate limiting. Never add transaction broadcasting.
- **Preserve human authorship.** Record AI assistance in `research/ai_assistance.md`.
- **Avoid large downloads and storage use.** Ask before any download over 500 MB.

## Environment

- Windows 11, PowerShell, Python 3.12.10, virtualenv at `.venv` (do not recreate it).
- Run everything from the repo root with the venv interpreter: `.venv\Scripts\python.exe`.
- Package imports are rooted at the repo (`from src.forensics.benford import ...`). Run scripts as modules (`-m`).

## Commands

```powershell
.venv\Scripts\python.exe -m pytest                 # offline suite (network tests deselected)
.venv\Scripts\python.exe -m pytest -m network      # live Esplora API checks (tiny budget)
.venv\Scripts\python.exe -m experiments.e002_bitcoin_snapshot      # verified block snapshot
.venv\Scripts\python.exe -m experiments.e001_futureagi_reference_eval  # needs E002
.venv\Scripts\python.exe -m experiments.e003_benford                 # needs E002; renders figures
.venv\Scripts\python.exe -m tests.fixtures.fetch_fixtures            # regenerate test fixtures (--chain: heights 0-11)
.venv\Scripts\python.exe -m src.cli run-e2e [--demo-if-no-alert]        # E004 live end-to-end -> pending case
.venv\Scripts\python.exe -m src.cli cases list|show|audit|approve|dismiss --db data/state/<run>.sqlite
.venv\Scripts\python.exe -m experiments.e005_hallucination_evals record|build|run|validate [--eval-dir evals/e006] --label X
.venv\Scripts\python.exe -m experiments.e007_ofac_sanctions             # OFAC SDN -> XBT extract (50 MB cap)
.venv\Scripts\python.exe -m experiments.e008_sanctions_case             # real screening case -> pending case
.venv\Scripts\python.exe -m experiments.e009_backfill --blocks N --dry-run   # ALWAYS dry-run first; ~2 MB per new block
.venv\Scripts\python.exe -m experiments.e010_live_planner               # live LLM planner (free-tier key required)
.venv\Scripts\python.exe -m src.cli verify-tracing | ui --db <sqlite> [--db ...]
```

## Layout

| Path | Purpose |
|---|---|
| `src/connectors/bitcoin.py` | Bounded read-only Esplora client (budget, throttle, retries, size cap, audit log) |
| `src/connectors/bitcoin_raw.py` | Consensus block/tx parser with hash, Merkle root and proof-of-work verification |
| `src/forensics/benford.py` | First, second and first-two digit tests: chi², MAD (Nigrini), Z, SSD |
| `src/forensics/applicability.py` | Sample-size and applicability validation (Cochran minimums, magnitude span, duplication) |
| `src/forensics/stats.py` | Closed-form chi² / normal tails (cross-checked against SciPy in tests) |
| `src/evaluation/reference_match.py` | Future AGI `equals` wrapper and canonical txid matcher |
| `src/llm/` | Settings from `.env` (no secrets in repr/logs); Groq/Gemini free-tier OpenAI-compatible providers; echo/scripted |
| `src/state.py` | SQLite state: blocks, outputs, polls, signals, cases, append-only audit_log, evidence cache |
| `src/monitoring/` | Block monitor (6 conf final, backfill, checkpoint, continuity, health) and live/replay sources |
| `src/detection/signals.py` | Per-block signals with evidence or INSUFFICIENT_EVIDENCE |
| `src/agents/` | Evidence store, tools and case memory, investigator (LLM or deterministic planner), claim verifier |
| `src/compliance/cases.py` | Case lifecycle pending -> approved/dismissed by a named human, with audit log |
| `src/observability/tracing.py` | Local spans; Future AGI OTel export only with both FI keys (unverified until seen in UI) |
| `src/cli.py` | CLI and `run-e2e` (E004) |
| `evals/e005/` | Hallucination eval set; the expected labels file is separate from candidates |
| `evals/e006/` | Held-out set: template and instructions ONLY. A human must write the scenarios, never the AI |
| `src/connectors/ofac.py`, `addresses.py` | OFAC SDN download/parse/lookup; address derivation from scripts |
| `src/detection/screening.py` | `sanctions_screening` signal (SCREENING_HIT is a hit for analyst review, never a finding) |
| `src/pipeline.py` | Shared investigator/case-opening helpers; `load_sanctions()` uses the newest verified E007 |
| `src/ui/app.py` | Analyst UI (no auth; localhost only) |
| `docs/HANDOFF.md` | Current state, next steps and gotchas for the next AI tool or person |
| `src/provenance.py` | Timestamps, SHA-256, deterministic gzip, run manifests, manifest verification |
| `experiments/` | Numbered experiments (E001, E002, ...). Each writes a manifest to `data/manifests/` |
| `configs/` | YAML configs for experiments |
| `research/` | Protocol, dataset register, experiment log, limitations, AI-assistance record, plotting |
| `results/figures/` | PNG/SVG/PDF figures rendered only from saved results JSON; listed in `FIGURES.json` |
| `docs/` | Architecture and checkpoint reports |

## Evidence rules

1. Every experiment uses a run id `EXXX-YYYYMMDDTHHMMSSZ` (UTC) and writes `data/manifests/<run>.json`,
   which records each artefact's SHA-256 and size plus the config and environment snapshot.
2. Raw API bytes go to `data/raw/` and tidy data to `data/processed/`. Both are git-ignored because blocks are
   immutable and re-fetchable by hash. Small evidence (request logs, verification, summaries) goes to the tracked `results/`.
3. Downstream experiments **must call `verify_manifest`** on their inputs before using them.
4. Do not edit or delete past evidence. If a run is superseded, add it to `data/manifests/SUPERSEDED.json` with a reason.
5. Log every run in `research/experiment_log.md`. Add new limitations and negative findings to `research/limitations.md`.
6. Figures always come from saved JSON (`research/plotting/`). Never plot in-memory or invented numbers.
   Label simulated data as simulated.

## Known gotchas

- Future AGI `equals` (`fi.evals.evaluate("equals", ...)`) is **case-insensitive by default** and does not trim
  whitespace. For case-sensitive identifiers pass `config={"case_sensitive": True}`. The input key is
  `expected_output`. The metric name `exact_match` does **not** exist in the local registry.
- Esplora labels pay-to-anchor outputs (`51024e73`) as `unknown`; our classifier labels them `p2a`.
- MAD conformity labels are unreliable below n ≈ 1,000 (E003 calibration). Chi-square has excess power above
  about 10,000. `benford_test` adds notes for both cases.
- `mempool.space` timed out from this network on 2026-12-19. `blockstream.info` works.
- Future AGI local `faithfulness`/`groundedness`/`hallucination_score`/`claim_support` cannot gate case notes (E005):
  they flag every whole note, and miss field swaps and overclaiming. The deterministic verifier is the gate.
  Give them prose evidence and claim sentences only if you use them at all.
- `.gitattributes` forces LF. Without it, `core.autocrlf=true` changes evidence bytes and breaks manifest checks.
- Signals: `amount_outliers.score` is -log10(p), threshold 4.0. `repeated_amounts` needs the count to exceed every
  reference max.
- Never approve or dismiss cases on the analyst's behalf; that decision belongs to a human.
- No sponsored or third-party credits (Modal, HF, Mistral, OpenRouter, etc.). LLM providers: free-tier Groq or Gemini only.
- Ask before any download over **50 MB** (Phase 3 rule; stricter than the 500 MB rule above). The full 500-block
  backfill is about 1.0 GB and needs approval.
- OFAC SDN.XML redirects to a pre-signed S3 URL: never log or save URLs with query strings (`redact_url`).
- Sanctions wording: "exact match with an address published on the OFAC SDN list ... for analyst review". The listing
  may postdate the transaction (the classic SDN file has no designation dates).
- `MonitorConfig` is frozen: use separate monitors for different raw-save settings.
- Write test/fixture files with `newline="\n"`; Windows text mode adds CRLF.
- PowerShell writes files with a UTF-8 BOM by default. Write project files from Python or with the editor tools.

## Code conventions

- Type hints, dataclasses, `to_dict()` that returns JSON-serialisable output (no numpy scalars).
- Use pure functions and inject dependencies (HTTP session, sleep, clock) so tests run offline and deterministically.
- New network code needs offline tests with a fake session. Mark any live test `@pytest.mark.network`.
