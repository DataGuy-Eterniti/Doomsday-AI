# DOOMSDAYAI handoff

## Current state: Phase 4 offline increment, 2026-12-20

Read `docs/checkpoints/phase4_checkpoint.md`, `docs/phase4_operations.md` and
`docs/phase4_commit_inventory.md` first. Phase 4 is **not accepted as complete**: genuine live LLM execution,
hosted trace receipt and independent human-reviewed evaluation remain outstanding. The user explicitly
authorized provisional AI-authored evaluation and instructed us to continue offline without credentials.

Changes include authenticated local analyst access, nine workspace areas, offline alert investigation and
case export, bounded planner recovery, local Future AGI checks on investigation results, frozen E006
before/after evidence, E011 calibration and E012 real-case historical replay. No original case was decided.
Nothing was committed, pushed, published or deployed. The proposed commit inventory needs approval.

Use `.venv\Scripts\python.exe -m pytest --basetemp=.test-tmp/<new-directory> -o cache_dir=.test-tmp/cache`.
Create `.test-tmp` first. Use a new temp directory per run. The normal OS temporary directory was inaccessible.
The `checkpoints/` Git exclusion was corrected to `/checkpoints/` so documentation checkpoints are included.
E006 must use `experiments.phase4_e006`, which understands its fault fixtures; not the old E005 harness.

## Historical handoff: end of Phase 3

For the next AI coding tool or engineer. Read this, then `CLAUDE.md` (binding rules), then
`docs/checkpoints/phase3_checkpoint.md`. Every claim here can be checked against a manifest in `data/manifests/`.

## 1. What this is

DOOMSDAYAI is Eterniti Squad's entry to **Future AGI Hacks** (Track: Real Business Problems). The final deadline is
**2027-01-07 19:29 WAT**; the internal target is 2027-01-05.

**Product.** A compliance analyst at a crypto exchange or fintech gets signals on confirmed Bitcoin blocks:
- statistical anomalies;
- OFAC sanctions screening hits.

An agent investigates each signal with bounded tools and writes a case note in which every claim cites a
txid, address, block or signal field. A deterministic verifier re-fetches every cited item and removes anything that
does not match. The case waits as **pending** until a named human approves or dismisses escalation.

**Judging (25% each):**
- the business problem;
- works live end to end;
- hallucination control;
- agent design (tools, memory, planning, human approval).

**Bonus +10:** Future AGI tracing and evals in the demo, including a fix driven by an eval. That fix exists (E005); see §5.

## 2. Hard rules (from the team; never break them)

- **$0 budget.**
  - No paid inference or compute.
  - No sponsored or third-party credits (Modal, HF, Mistral, OpenRouter, …).
  - LLMs: free-tier Groq or Gemini only; `ALLOW_PAID_INFERENCE=false`.
- **Downloads.** Ask before any download over **50 MB**.
- **Git and publishing.**
  - Never push, deploy or publish.
  - Never create remote repos.
  - Commit only when the team explicitly asks.
- **Credentials.**
  - Never print, log or commit keys.
  - `.env` is git-ignored.
  - Never record pre-signed URLs with their query strings.
- **Agents.** No subagents.
- **Evidence.**
  - Never fabricate results.
  - Every reported number needs a run whose manifest verifies.
  - Report negative findings.
- **Benford.** Benford and statistical signals are anomaly indicators, not proof.
- **Sanctions.** A sanctions match is a "screening hit for analyst review", never a determination of wrongdoing.
- **Case decisions.** Never approve or dismiss cases on a human's behalf. There is no automated blocking, freezing,
  accusation or filing.
- **E006.** `evals/e006` scenarios must be written by a human, not by an AI.
- **Authorship.** Record AI assistance in `research/ai_assistance.md`.

## 3. Environment

- Windows 11; Python 3.12.10; venv at `.venv` (do not recreate). Run from the repo root as modules:
  `.venv\Scripts\python.exe -m ...`
- Write files with LF line endings. `.gitattributes` enforces `eol=lf`, and evidence checksums depend on it. Avoid
  PowerShell `Set-Content` (it adds a BOM).
- **Network:**
  - `blockstream.info/api` works; `mempool.space` timed out from this network.
  - OFAC: `sanctionslistservice.ofac.treas.gov`, redirecting to OFAC's GovCloud S3 bucket.

## 4. Repository state

- **Commits (local only, no remote):**
  - `8be1d9d`: Phase 1, forensics foundation.
  - `09d2548`: Phase 2, analyst workflow.
- **Phase 3 is uncommitted** (57 paths: new connectors, screening, UI, experiments E007–E010, tests and docs). It is
  waiting for team approval to commit.
- **Tests:** `.venv\Scripts\python.exe -m pytest` gives **330 passed** (about 60 s). `-m network` adds 2 live tests.
- **Git-ignored local state needed for demos:**
  - `data/state/E008-20261219T144218Z.sqlite` (the real sanctions case);
  - `data/state/E004-20261219T141541Z.sqlite` (the Phase 2 demonstration case);
  - `data/state/E009-20261219T144510Z.sqlite` (the backfill with 8 ALERT signals, no cases opened);
  - raw blocks under `data/raw/`.

  All are reproducible from the experiments.

## 5. Key results (verified)

| Run | Result |
|---|---|
| E002 | 6 mainnet blocks, cryptographically verified (Phase 1) |
| E004 | Live monitor → signals → agent → verifier → pending case. No ALERT live, so it ran as a labelled demo case: 5/5 claims verified |
| E005 | 30 planted-hallucination scenarios. Verifier v1 caught 15/17; the eval exposed "right number, wrong field" and "proves" overclaiming; v2 catches **17/17 with 0/13 false rejects** (the eval-driven fix). Future AGI local faithfulness/groundedness cannot gate notes (they flag everything on whole notes) |
| E005-20261219T145313Z | Regression on the Phase 3 verifier: still 17/17 and 0/13 |
| E007 | OFAC SDN 12/18/2026: 531 Bitcoin addresses, 65 entries; 1 TRON id mislabelled XBT on the official list |
| **E008** | **Real case:** block 617123, 5 screening hits (SDN uid 36216, HYDRA MARKET); agent note 11/11 claims verified; case **pending** |
| E009 | 30-block backfill pilot: **28% of evaluable blocks raised ≥1 ALERT** at default thresholds (negative finding; baselines too short) |

## 6. Code map

```
src/connectors/bitcoin.py      bounded read-only Esplora client (GET only, allow-list, budget, retries, size cap)
src/connectors/bitcoin_raw.py  block/tx parser + hash/Merkle/PoW verification; TxOutput.address
src/connectors/addresses.py    script -> address (Base58Check, bech32, bech32m)
src/connectors/ofac.py         OFAC SDN download (allow-listed redirects, 50 MB cap, URL redaction), parse, SanctionsList
src/state.py                   SQLite: blocks, outputs(+address), polls, signals, cases, append-only audit_log, cache
src/monitoring/                BlockMonitor (6-conf finality, backfill, continuity, health), live/replay sources
src/detection/signals.py       benford_theoretical (INFO), empirical_digit_profile, amount_outliers, repeated_amounts
src/detection/screening.py     sanctions_screening (SCREENING_HIT), bounded input-page screening
src/agents/evidence.py         cached bounded evidence store (tx/block/address), summaries
src/agents/tools.py            tools + CaseMemory (steps, evidence E1.., planner_log)
src/agents/investigator.py     LLMPlanner (JSON tool protocol, 1 revision) | DeterministicPlanner; fallback; notes
src/agents/verification.py     ClaimVerifier: re-fetch, case-sensitive ids, numbers, field binding, policy checks
src/compliance/cases.py        CaseStore: pending -> approved/dismissed by named human + reason; audit log
src/pipeline.py                make_investigator, load_sanctions (newest verified E007), investigate_and_open
src/observability/tracing.py   local spans; Future AGI OTel only with FI keys; verify_tracing()
src/llm/                       settings (.env, no secrets in repr), Groq/Gemini OpenAI-compatible, scripted/echo
src/ui/app.py                  analyst UI (FastAPI + Jinja2; NO AUTH; localhost only)
src/cli.py                     run-e2e, monitor, signals, investigate, cases, verify-tracing, ui
experiments/e001..e010         one module per experiment; each writes data/manifests/<run>.json
```

## 7. Commands

```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m src.cli ui --db data/state/E008-20261219T144218Z.sqlite --db data/state/E004-20261219T141541Z.sqlite
.venv\Scripts\python.exe -m experiments.e010_live_planner           # after a free-tier LLM key is in .env
.venv\Scripts\python.exe -m src.cli verify-tracing                  # after FI_API_KEY + FI_SECRET_KEY are in .env
.venv\Scripts\python.exe -m experiments.e009_backfill --blocks N --dry-run   # ALWAYS dry-run and get approval if > 50 MB
.venv\Scripts\python.exe -m experiments.e005_hallucination_evals validate --eval-dir evals/e006
.venv\Scripts\python.exe -m src.cli run-e2e                         # live poll -> signals + screening -> cases
```

## 8. Next steps, in priority order

1. **Live LLM planner (criterion: agent design).** Once the team adds a key, run E010.
   - Inspect `<case>.planner_log.json`.
   - If the LLM's notes fail verification, record the failure, improve the prompt (`SYSTEM_PROMPT` in
     `investigator.py`) and re-run as a new labelled run. Do not edit past evidence.
   - Free-tier limits: keep `LLM_MAX_CALLS` low.
2. **Future AGI tracing (bonus).** After FI keys arrive:
   - run `verify-tracing`;
   - have a human confirm the session id in the Future AGI UI;
   - log it in `research/experiment_log.md`;
   - then run E008 or E010 again with tracing on, for the demo.
3. **Alert rate (criterion: business problem).**
   - The 28% rate is unusable for triage.
   - Options:
     - a longer baseline (needs the backfill approval);
     - per-signal minimum effect sizes;
     - alert only when 2+ signals agree;
     - suppress known recurring patterns (6,250,000-sat batches).
   - Any change must be chosen on one block range and reported on a later, different range (`research/protocol.md`,
     RQ5). Never tune on the reported blocks.
4. **E006 held-out evals.** These need a human-written `candidates.jsonl` and `expected.jsonl`. Then run with
   `--eval-dir evals/e006`.
5. **Demo polish.**
   - In the UI: link each claim's evidence id to the tool-call row.
   - Show signal evidence (hits table) on the case page.
   - Optional: open cases from E009 ALERTs with `python -m src.cli investigate <signal_id> --db data/state/E009-...sqlite`.
6. **Before any deploy (not approved yet):** authentication, analyst identity, CSRF protection and read-only
   evidence links. A free-tier host must not receive keys unless the team approves.

## 9. Gotchas

- `fi.evals.evaluate("equals")` is case-insensitive by default. Pass `config={"case_sensitive": True}` for identifiers.
- `MonitorConfig` is a frozen dataclass.
- In `amount_outliers`, the score is −log10(p) and the threshold is 4.0.
- The classic SDN XML has **no designation dates**. A hit may predate the listing; say so.
- Raw blocks do not include input addresses. Input screening needs Esplora prevouts (25 transactions per request,
  bounded).
- `Path.read_text` in Python 3.12 has no `newline` argument (`write_text` does).
- A test run may appear to take hours if the machine sleeps. The real runtime is about 60 s.
- The verifier binds numbers to nearby field words (fee, height, inputs, outputs, transactions, score…). A claim like
  "fee of N" must cite the `fee` field.

## State on 2026-12-24 (final validation)

- Submission pack: [submission.md](submission.md). Hosting comparison and publish steps: [deployment.md](deployment.md) (not deployed).
- E024: interrupted attempt and the ledger-based rerun procedure in [e024_recovery.md](e024_recovery.md). Do not rerun without a new owner authorization.
- E022 waits for human labels (`evals/e022/labelling.html`); E023 hosted checks need approval. `python -m src.cli verify-manifests` checks evidence integrity.
