# Phase 3 checkpoint: making the live demo real (2026-12-19)

Every number below comes from a run whose manifest verifies. Phase 2 was committed locally as `09d2548` and is
not pushed. Phase 3 work is **uncommitted** in the working tree (57 paths).

## 1. Status by step

| Step | Status | Evidence |
|---|---|---|
| **A. LLM planner live** | **Code done; live run blocked: no key in `.env`.** Every LLM thought and action, the plan, verifier feedback and revisions go to a per-case `planner_log` (stored with the case, exported as `<case>.planner_log.json`, shown in the UI). An LLM failure falls back to the deterministic planner, with the reason recorded. Only free-tier Groq or Gemini is allowed; no sponsored credits. `experiments/e010_live_planner.py` is ready | Tests: `test_llm_planner_log_records_every_thought_and_tool_call`, `test_llm_failure_falls_back_to_deterministic_and_is_logged`. **No live LLM call has been made** |
| **B. Sanctions screening** | **Done, live, with a REAL case.** Official OFAC SDN.XML source verified (format, redirects, size, checksum); XBT extract with provenance; output screening of whole blocks; bounded input screening; screening inside the agent's tools; `sanctions` references in the verifier | E007, E008; `tests/test_screening.py` (12), `tests/test_addresses.py` (8) |
| **C. Backfill** | **Pilot done (30 blocks); full run awaits approval.** `--dry-run` states the budget first; local verified blocks are reused; hard request and MB caps | E009 |
| **D. verify-tracing** | **Done.** `python -m src.cli verify-tracing`: no-op report without keys (exit 2); with keys it emits and flushes a 3-span trace and prints the session id to find in the Future AGI UI | `tests/test_phase3_tools.py` (3 tracing tests); one real no-key check saved in `results/raw/tracing_checks/` |
| **E. Held-out evals** | **Template and instructions only, by design.** `evals/e006/README.md`, two template files, and a `validate` command. The runner accepts `--eval-dir evals/e006` (run id E006). No scenarios were written by the AI | `test_validator_accepts_well_formed_set_and_reports_problems` |
| **F. Analyst UI** | **Done (local).** Queue (pending/approved/dismissed), case detail (claims with cited evidence, claimed vs source values, outcome per reference, plan, planner log, tool calls, evidence index, audit log), and approve/dismiss forms that write the audit log. FastAPI and Jinja2 (already installed), no JavaScript. **No authentication; not deployed** | `tests/test_ui.py` (3: decisions, refusals, HTML escaping) |

## 2. One real case end to end (E008-20261219T144218Z, manifest `549fb239…dc69c2`)

1. **List.**
   - OFAC SDN list published 12/18/2026 (E007; 29.7 MB; SHA-256 `85678d08…`).
   - 533 valid XBT ids, 531 distinct addresses, 65 SDN entries. 1 TRON-format id labelled XBT was rejected and reported.
2. **Selection (fixed rule, stated before the run).**
   - The first listed address in sorted order with 1–500 transactions: `123WBUDmSJv4GctdVEz6Qq6z8nXSKrJ4KX` (2 transactions).
   - Its newest receiving transaction: `e84eed72ad475ade56ddc5dfd7ec76b644588acb78a6fd02ee4db020fe82c1c0`, block 617123.
3. **Ingestion.** The raw block (1.17 MB) was verified (hash, Merkle root, PoW) and stored.
4. **Signal.**
   - `sanctions_screening` = **SCREENING_HIT**, with 5 hits, all on addresses listed under SDN uid 36216 (listed name:
     HYDRA MARKET).
   - Coverage: 5,158 output addresses, plus the inputs of 25 of 2,693 transactions.
5. **Agent (deterministic planner).** Tool calls:
   - `get_signals`
   - `fetch_block`
   - `fetch_tx` ×2
   - `fetch_address_history`
6. **Verifier.** 11/11 claims re-fetched and VERIFIED; `passed=true`. The claims cover:
   - the input/output of each hit (address and value);
   - the OFAC match (listed, SDN uid, name, list date);
   - the block;
   - two transactions;
   - the history of the chosen address.
7. **Case.** `CASE-617123-sanctions_screening-5ed4bd` is **pending**. This is a real case, not a demonstration. Review it with:
   `python -m src.cli ui --db data/state/E008-20261219T144218Z.sqlite`
8. **Wording.**
   - The note says "exact match with an address published on the OFAC SDN list … for analyst review".
   - It states that the listing may postdate the transaction (designation dates are not in the classic SDN file;
     block 617123 is from 2020).
   - It does not claim any wrongdoing.
9. **Cost.** 15 Esplora requests (5 for selection and the block, 10 for agent evidence). E007 itself was 2 HTTP hops.

## 3. Live planner evidence

**None yet.** `.env` has no `GROQ_API_KEY` or `GEMINI_API_KEY`, so `experiments.e010_live_planner` refuses to start and
nothing is sent. When a key is added, one command runs the LLM planner on:
- the real E008 screening hit;
- the strongest E009 ALERT.

It works on copies of their state DBs and records thoughts, tool calls, tokens, latency, verification before and
after revision, and any fallback.

## 4. Backfill alert rate (E009-20261219T144510Z, manifest `a42fa923…e3d4f`)

- **Budget stated before running:** 30 blocks, 37 requests, about 36 MB. **Actual:** 30 blocks (980775–980804),
  37 requests, 37.5 MB.
- **Thresholds:** `SignalConfig` defaults, not tuned.

| Signal | Threshold | Fired / evaluable blocks |
|---|---|---|
| empirical_digit_profile | JSD > max(leave-one-out, bootstrap 99.9%) per script-type cohort | 4/25 (16%) |
| amount_outliers | Poisson p < 1e-4 for robust-z > 4 outputs (score −log10 p > 4) | 3/25 (12%) |
| repeated_amounts | robust z > 3.5 AND count ≥ 25 AND above every reference max | 1/25 (4%) |
| sanctions_screening | ≥ 1 exact match | 0/30 |
| benford_theoretical | never alerts (INFO) | – |

**7 of 25 evaluable blocks (28%) raised at least one ALERT.** This is too high for triage. It is reported as a
negative finding, and thresholds were not lowered or raised. The pilot shows a short rolling baseline does not
capture normal variation. A longer backfill (≈500 blocks, ≈1.0 GB, ≈1,000 requests) needs your approval.

## 5. Tests

- `pytest`: **330 passed**, 2 deselected, in 60 s. Phase 3 added 27 tests:
  - screening 12;
  - addresses 8;
  - UI 3;
  - tracing and validator 4.
- `pytest -m network`: 2 passed (at Phase 2; the live connector is unchanged).
- **E005 regression on the Phase 3 verifier** (E005-20261219T145313Z): 17/17 rejects caught, 0/13 false rejects,
  0 network attempts.
- **Manifests:** all Phase 3 manifests verify (E005 regression, E007, E008, E009).

## 6. Verified vs not verified

**Verified:**
- the OFAC source, format, size and checksum;
- address extraction and derivation (cross-checked against Esplora and BIP vectors);
- a real screening hit on mainnet data;
- the agent case note with 11/11 claims verified by re-fetch;
- the pending case plus audit log, visible in the UI;
- the UI decision path (tests);
- the backfill budget enforcement and the measured alert rate;
- the planner log and LLM fallback (offline tests);
- `verify-tracing` (no-key path, live; flush path with a fake exporter).

**Not verified:**
- any live LLM call or LLM-written case note;
- Future AGI trace export;
- the held-out eval (no scenarios yet);
- detection quality on labelled data;
- the full backfill;
- UI deployment and authentication;
- input-side screening beyond the sampled pages.

## 7. Blockers and decisions

1. **LLM key.** Add `GROQ_API_KEY` (or `GEMINI_API_KEY`) to `.env`, then run `python -m experiments.e010_live_planner`.
2. **FI keys.** Add `FI_API_KEY` and `FI_SECRET_KEY`, run `python -m src.cli verify-tracing`, and confirm the session
   in the Future AGI UI before claiming the tracing bonus.
3. **Approve or decline the full backfill** (about 1.0 GB, about 1,000 requests; over the 50 MB rule). A middle option is
   200 blocks (about 400 MB).
4. **A human writes the 10 E006 scenarios** (`evals/e006/README.md`).
5. **Analyst decisions** on the pending cases (E008 real case; E004 demonstration case).
6. **Commit approval** for the Phase 3 working tree. Never pushed.
7. **Before any deployment of the UI,** add authentication and real analyst identity.
