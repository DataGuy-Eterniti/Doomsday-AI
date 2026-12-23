# Phase 2 checkpoint: the analyst workflow (2026-12-19)

**Scope (revised Phase 2 brief, steps A–H).** A compliance analyst at a crypto exchange or fintech receives anomaly
signals on confirmed blocks. An agent investigates each signal and writes an evidence-cited case note. A verifier
re-checks every claim against the source. The analyst then approves or dismisses escalation.

Every number below comes from a run whose manifest verifies. Nothing has been committed or pushed since `8be1d9d`.

## 1. Status by step

| Step | Deliverable | Status | Evidence |
|---|---|---|---|
| A | Model provider abstraction (`src/llm/`) | **Done, offline only.** Groq/Gemini free-tier OpenAI-compatible providers; echo and scripted backends; keys from `.env`; paid providers refused; per-run call budget | 13 tests. No key configured, so **no live LLM call has been made** |
| B | Block monitor (`src/monitoring/`, `src/state.py`) | **Done, live.** 6-confirmation finality, backfill, SQLite checkpoint, duplicate skip, prev-hash continuity, per-poll request budget, health, offline replay | 12 tests; E004 live poll |
| C | Signals (`src/detection/signals.py`) | **Done, live.** Theoretical Benford (INFO only); empirical per-script-type digit profile (JSD + bootstrap); amount outliers (robust z + Poisson); repeated amounts. Each returns a score and evidence, or INSUFFICIENT_EVIDENCE | 18 tests; E004; a design fix found on real blocks |
| D | Investigation agent (`src/agents/`) | **Done.** Tools `get_signals`, `fetch_block`, `fetch_tx`, `fetch_address_history`, `verify_claim` (bounded, cached); per-case memory; LLM planner with one revision pass, or deterministic planner; JSON plus text note with refs on every claim | 14 tests; E004 demonstration case (deterministic planner) |
| E | Hallucination control (`src/agents/verification.py`) | **Done, evaluated.** Re-fetches each cited item, case-sensitive ids, value and field checks, allegation, overclaiming and action policy, removal, insufficient-evidence fallback | 37 tests; E005 17/17 rejects caught, 0/13 false rejects |
| F | Human approval (`src/compliance/cases.py`, CLI) | **Done.** pending → approved/dismissed by a named non-system analyst with a reason; final states; append-only audit log (SQLite triggers) | `test_agent.py` lifecycle test; 3 CLI tests |
| G | Future AGI tracing and evals | **Evals done** (E005, 5 runs). **Tracing wired but inactive and unverified:** no FI keys, so it is a no-op and only local spans are recorded | E005 manifests; `evals/e005/README.md` |
| H | One end-to-end command (`python -m src.cli run-e2e`) | **Done, live.** See §3. The live run raised no ALERT, so the agent stage ran on a labelled demonstration case | E004 manifests |

## 2. Files changed since commit `8be1d9d` (uncommitted)

**New source files:**
- `src/llm/{__init__,settings,providers}.py`
- `src/state.py`
- `src/monitoring/{__init__,sources,monitor}.py`
- `src/detection/signals.py`
- `src/agents/{evidence,tools,investigator,verification}.py`
- `src/compliance/cases.py`
- `src/observability/tracing.py`
- `src/cli.py`

**New experiments and evals:**
- `experiments/e005_hallucination_evals.py`
- `evals/e005/{README.md, evidence_snapshot.json, candidates.jsonl, expected.jsonl}`

**New tests:**
- `tests/test_{llm,monitor,signals,agent,verification,cli}.py`
- `tests/agent_fakes.py`
- `tests/fixtures/chain/` (block headers 0–11 and hashes, 35 KB; 24 requests)

**Modified:**
- `src/connectors/bitcoin.py`: `validate_address`, `address`, `address_txs`, and `UpstreamError.status`.
- `tests/test_bitcoin_connector.py`: 17 new offline tests for these.
- `tests/fixtures/fetch_fixtures.py`: `--chain`.
- `.env.example`: LLM and tracing variables.
- `.gitattributes` (new): LF line endings, to keep evidence checksums valid on Windows checkouts.

**Docs:**
- `README.md`, `CLAUDE.md`, `docs/architecture.md`.
- `research/{README,protocol,experiment_log,limitations,ai_assistance}.md`.
- `research/datasets.md` renamed to `research/DATASET_REGISTER.md`, with D4 (BitcoinHeist: verified, deferred), D5 and D6 added.
- This checkpoint.

**Evidence:**
- Manifests: `data/manifests/E004-*.json` (2) and `E005-*.json` (5).
- Results: `results/raw/e004_end_to_end/`, `results/raw/e005_hallucination_evals/`, `results/processed/e005_hallucination_evals/`.
- Git-ignored: `data/state/*.sqlite` and `data/raw/monitor/` (12.7 MB of raw blocks).

## 3. Test results

- `pytest`: **303 passed**, 2 deselected (network), in 33 s on CPU. Phase 1 had 189; Phase 2 adds 114.
  By module: verification 37, connector 53, signals 18, agent 14, llm 13, monitor 12, cli 3, plus the Phase 1 modules.
- `pytest -m network`: **2 passed** (live Esplora; tiny budget).
- All 7 new manifests (E004 ×2, E005 ×5) pass `verify_manifest`.

## 4. The real end-to-end run (E004)

**Command:** `python -m src.cli run-e2e`, then the same state DB with `--demo-if-no-alert`.

**E004-20261219T141541Z** (manifest SHA-256 `d0cc3f1a6c03988b8bc6c0fdbcff4243f0265357c5f35cb6e4478b8ae157b1d2`):
- Live tip 980804; final height 980799. Blocks 980792–980799 were ingested and verified with 17 GET requests.
- Signals:
  - the first 5 blocks: INSUFFICIENT_EVIDENCE for the empirical signals (the reference window was filling);
  - 980797–980799: NORMAL on all three empirical signals; Benford INFO only.
- **No ALERT, so no case was opened.** This is the faithful outcome of the run.

**E004-20261219T141723Z** (manifest SHA-256 `bc00098b9d2e202a1dbec4acc38bcdc2766b80cc1a6d780dbd43402250a35fd4`):
- No new final block (1 request). The agent investigated the strongest non-alert signal, labelled
  **DEMONSTRATION CASE** in the note, the text and the summary.
- Signal: `repeated_amounts` at 980799, 6,250,000 sats × 194 outputs, robust z 5.55 against a threshold of 3.5.
  It is NORMAL because a reference block had 399 repeats of that amount.
- Planner: `deterministic-template (no LLM)`. 7 evidence requests.
- Note: 5 claims, each re-fetched and **VERIFIED**; `passed = true`.
  - C1: signal status, height, sample size, score and threshold.
  - C2: repeated amount and count.
  - C3: block 980799 contains 4,900 transactions.
  - C4: tx `05887b37…e199`, with 50 inputs, 52 outputs, 702,139,568 sats total and a fee of 10,605 sats.
  - C5: address `bc1qr35h…pw3`, with 1,057,029 transactions.
- Case `CASE-980799-repeated_amounts-572987` is **pending**. The approve or dismiss decision is left to a human analyst:
  ```
  python -m src.cli cases show CASE-980799-repeated_amounts-572987 --db data/state/E004-20261219T141541Z.sqlite
  python -m src.cli cases approve|dismiss CASE-980799-repeated_amounts-572987 --analyst <name> --reason "<why>" --db ...
  ```
- Local trace: 10 spans (AGENT, TOOL, GUARDRAIL, CHAIN). Future AGI tracing: **disabled** (no FI keys).

## 5. Eval scores (E005: 30 scenarios on real data; network blocked, 0 connection attempts)

| System | Rejects caught (of 17) | False rejects (of 13 good or abstain) |
|---|---|---|
| DOOMSDAYAI verifier v1 (E005-20261219T140945Z) | 15 (missed R14 wrong field, R15 "proves") | 0 |
| DOOMSDAYAI verifier v2.1, final (E005-20261219T141746Z) | **17** | **0** |
| FAGI `faithfulness`, whole note | 17 | 13 (flags everything; AUC 0.51) |
| FAGI `faithfulness`, prose context, claims only (E005-20261219T141325Z) | 11 | 6 (AUC 0.60) |
| FAGI `hallucination_score` / `claim_support`, prose and claims | 12 | 6 (AUC 0.62) |
| FAGI `equals` (case-sensitive) on cited ids | 3 (exactly the id-case and non-existent-id cases) | 0 |

**The bonus-criterion fix, driven by an eval.** E005 v1 exposed two verifier gaps, R14 and R15. Fixes:
- field binding for numbers;
- a certainty-language check with negation handling.

Before → after: 15/17 → 17/17 rejects caught, with 0/13 false rejects both times. E005 also exposed a problem in
our harness: Future AGI metrics cannot read JSON evidence (every claim came back "neutral"). Prose context fixes this
for single-claim notes. Full method and per-scenario results: `evals/e005/README.md`.

## 6. Verified vs not verified

**Verified (with evidence):**
- live monitoring with block verification;
- signals on live blocks;
- the agent's tool use and case memory on live data (deterministic planner);
- re-fetch verification of every claim;
- the pending-case and audit flow;
- hallucination-control effectiveness on the 30 planted scenarios;
- Future AGI local-metric behaviour on the same scenarios;
- no network use during evals;
- no paid inference; $0 spent.

**Not verified:**
- **Any LLM-planned investigation.** No Groq or Gemini key is configured, so the LLM planner has only run against
  scripted test responses.
- **Future AGI cloud tracing.** No FI keys. We make no claim that it works.
- **An ALERT on live data.** None occurred in the 3 blocks evaluated live, so a real alert-driven case has not been
  observed yet.
- **Detection performance against labelled crime.** Not tested; BitcoinHeist is deferred.
- **Verifier generalisation** beyond the author-built eval set. A held-out set is needed.

## 7. Resources

- **Network:** E004 25 requests (17 + 1 + 7); E005 recording 7; chain fixtures 24; network tests 2.
- **Downloads:** about 12.7 MB of raw blocks plus 35 KB of fixtures.
- **Compute and cost:** CPU only. No paid APIs; no GPU; no new dependencies; `requirements.lock` unchanged.

## 8. Blockers and decisions for the team

1. **A free-tier LLM key** (`GROQ_API_KEY` or `GEMINI_API_KEY` in `.env`) is needed to demonstrate the LLM
   planner and run E005-style checks on real LLM-written notes. Without it, the "agent design" criterion rests on the
   deterministic planner.
2. **Future AGI keys** (`FI_API_KEY`, `FI_SECRET_KEY`) are needed for the tracing bonus. Spans must then be confirmed
   in the Future AGI UI before claiming that it works.
3. **Commit approval** is needed for the Phase 2 working tree: 84 new or modified paths plus the already-staged register rename, including `.gitattributes` and the
   register rename. Nothing will be pushed.
4. **The pending demonstration case** needs a human analyst's approve or dismiss decision, for the demo.
5. **Live ALERT coverage.** Run `run-e2e` periodically (each poll is bounded) to capture a real ALERT before the demo.
   Alternatively, demo on a replay of the E002 blocks with the pre-fix signal behaviour shown as the found-and-fixed
   issue.
6. **Held-out eval set.** A teammate should write 10–20 scenarios that the verifier author has not seen.
