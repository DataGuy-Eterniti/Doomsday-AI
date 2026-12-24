# DOOMSDAY AI: judge walkthrough (about 5 minutes)

DOOMSDAY AI, Financial Crime Intelligence: **Detect. Investigate. Verify.** It monitors confirmed Bitcoin blocks,
sends an AI agent to investigate suspicious signals, re-checks every statement the agent makes against the blockchain
or the official OFAC SDN list, and gives a compliance analyst a case to decide. It never accuses anyone, freezes funds,
files reports or claims legal compliance. A named human makes every decision.

Everything shown is **recorded activity from stored runs**, each with a SHA-256 manifest that verifies. It is not a
live feed.

## Start the workspace (local, read-only)

```powershell
.venv\Scripts\python.exe -m src.cli ui --demo --host 127.0.0.1 --port 8765 `
  --db data/state/E009-20261219T144510Z.sqlite --db data/state/E004-20261219T141541Z.sqlite `
  --db data/state/E010-20261223T212511Z-E008.sqlite --db data/state/E010-20261223T205312Z-E008.sqlite `
  --db data/state/E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite
```

Open <http://127.0.0.1:8765/workspace/overview>. Demo mode binds to loopback, serves GET only, and refuses every
write (decisions and new investigations return 403). The `data/state/` databases are git-ignored. On a fresh clone,
regenerate them with the commands in the README quick start.

## The six steps

### 1. Suspicious blockchain activity

**Operations → Monitoring** (`/workspace/monitoring`). Transactions per verified block (each block's hash, Merkle
root and proof of work were checked), the signals computed on each block, and the table of **alerts and sanctions
screening hits**. Each row is a starting point for review, not a finding. The headline example is block **617123**,
where five outputs and inputs match addresses published on the OFAC SDN list under one entry, HYDRA MARKET.

### 2. Autonomous investigation and evidence retrieval

**Operations → Investigations** (`/`), then open **CASE-617123-sanctions_screening-d52942**. The **Investigation
trace** shows the signal, each tool the agent chose (`get_signals`, `fetch_block`, `fetch_tx`, `screen_address`, ...)
with the evidence id it produced, then the verifier and the analyst step. The **Evidence graph** is drawn only from
references the verifier re-fetched: block → transactions → addresses → the sanctioned entity. Select a node to see
which claims cite it.

### 3. AI hallucination rejected

Open **CASE-980780-repeated_amounts-c66672** (live NVIDIA-hosted model, run E018). The **Verifier corrections** panel
shows the model's sentence *"No sanctions violation indicated."* struck through. The deterministic verifier rejected
it as an **unsupported allegation**: screening one address cannot establish that no violation exists. The model was
told why and revised the note. The revision passed with 4 of 4 claims verified. The rejected text never reaches the
final note, and the verifier was not relaxed to let it through.

For a harder failure, open **CASE-617123-sanctions_screening-1aea6a**. Every claim the live model wrote failed
verification (0/5), so the case shows *insufficient evidence* instead of the model's text, and the failed references
are drawn red and dashed.

### 4. Verified case produced for an analyst

Back on **d52942**: **Claims and their cited evidence** shows each claim with its cited source values, *claimed →
source*. 16 of 16 were verified. The note's recommended action is *analyst review*, with "No automated blocking,
freezing or filing". A sanctions screening match is for qualified analyst review and is not a finding of wrongdoing.

### 5. Future AGI trace and evaluation

**Intelligence → AI Evaluations** (`/workspace/evaluations`).
- **Hallucination control:** claims written by live models, how many the verifier rejected, and how many unverified
  claims reached a final case (0).
- **Future AGI hosted tracing:** the status of the E020 integration test. Until a hosted run is recorded *and*
  confirmed in the Future AGI UI, this card says so and every evaluation shown is local. E020 sends case c66672
  (step 3) as one trace: the recorded agent steps, the verifier rejecting and then accepting, and the hosted
  `detect_hallucination` evaluation of both the rejected and the corrected assessment. See
  [futureagi_runbook.md](futureagi_runbook.md).
- **Evaluation runs:** every recorded experiment, including failures and superseded runs.

### 6. Human decision and audit evidence

On any pending case, **Analyst decision** shows that decisions require the authenticated analyst mode. In the demo
they are disabled. In analyst mode a named analyst approves or dismisses with a written reason, the decision is final,
and it is appended to the audit log. **Administration → Audit** (`/workspace/audit`) lists the append-only log. Each
case can be exported with its audit trail (`/cases/<id>/export.json`).

## What to look for

- No statement reaches an analyst unless it was checked against source evidence. What failed is shown as failed.
- Numbers on every page come from stored, manifest-verified runs. Negative results (for example, Benford digit
  features did not improve detection in the E013 ablation) are reported as clearly as positive ones.
- The workspace states what it cannot do: no live feed, no automatic decisions, no legal conclusions.
