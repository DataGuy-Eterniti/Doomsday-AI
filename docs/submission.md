# DOOMSDAY AI — Financial Crime Intelligence

**Detect. Investigate. Verify.**

> This page covers the earlier block-monitoring system. For the withdrawal check, see [hackathon.md](hackathon.md).

Eterniti Squad · Future AGI Hacks · Track 1: Real Business Problems.

## 1. The business problem

Crypto exchanges, payment processors and fintechs must review every sanctions hit and suspicious-activity alert.
Each review means gathering on-chain evidence, writing a case note and deciding whether to escalate. That work is
slow, repetitive and expensive, and the volume grows with every new customer.

AI assistants could do the legwork. In compliance, though, an assistant that invents a transaction id, an amount or
a criminal link is worse than none: the analyst cannot tell which sentence is true, and a wrong case note creates
regulatory and legal risk.

**DOOMSDAY AI lets an AI agent do the investigation, but nothing it writes reaches the analyst unless it was checked
against the source.**

## 2. How it works for a compliance team

1. **Detect.** Confirmed Bitcoin blocks are fetched read-only and verified (hash, Merkle root, proof of work). Each
   block is screened against the official OFAC SDN list and scored for amount anomalies. Each alert carries its
   evidence.
2. **Investigate.** An AI agent picks tools (fetch block, fetch transaction, screen address, ...), builds a case
   memory and drafts a case note: headline, assessment, uncertainty, recommended action.
3. **Verify.** A deterministic verifier re-fetches every value the note cites from the blockchain or the sanctions
   list. It removes anything it cannot back and flags wording that goes beyond the evidence: "no sanctions violation"
   from one no-match, ownership, intent, or conclusions stronger than the claims. The agent gets one chance to revise.
   Future AGI evaluates the note as a second, independent check; when the two disagree, the case is escalated
   instead of resolved automatically.
4. **Decide.** The analyst sees a case with every claim linked to its evidence, an evidence graph, the investigation
   trace and the statements that were rejected. A named analyst approves or dismisses with a reason, and the
   decision goes into an append-only audit log. The system never blocks, freezes, accuses or files anything.

## 3. Future AGI's contribution: finding where verification was weak

The hosted evaluator was most valuable when it disagreed with us.

- **E020.** Our verifier had accepted a revised note saying "No OFAC SDN match was found for the associated
  address". Future AGI failed that note because no verified evidence in its context supported the sentence. The agent
  had screened the address, but the result never became a verified claim, and our verifier let the sentence through.
  That was a real gap.
- **E021, the fix.** Every sanctions-screening statement, positive or negative, must now be backed by verified
  screening evidence. A no-match can never be worded as compliance, and a stale list or an unscreened address is
  flagged. The compiler turns the screening result into a verified claim. Re-checked against 140 stored notes, the
  new rules flagged 42 notes, including 12 final notes the old verifier had passed.
- **E021, the second disagreement.** With the complete evidence in context, Future AGI passed the note our verifier
  rejects ("No sanctions violation indicated.") and failed the corrected one on a different sentence.

So neither checker is ground truth: each catches what the other misses. That is why DOOMSDAY AI uses **dual
verification**. Agreement presents the case; any disagreement goes to revision or to the analyst, and a
deterministic rejection is never overridden. Future AGI tracing records each investigation's agent steps, verifier
decisions and evaluations as one trace.

## 4. Architecture

```mermaid
flowchart LR
    subgraph Data["Public data, read-only"]
        BTC[Bitcoin blocks<br/>HTTPS GET, PoW + Merkle verified]
        SDN[OFAC SDN list<br/>checksummed extract]
    end
    BTC --> SIG[Signals<br/>sanctions screening<br/>amount outliers, repeated amounts,<br/>digit profile]
    SDN --> SIG
    SIG -->|alert / screening hit| AG[Investigation agent<br/>NVIDIA free-tier LLM<br/>bounded tools + case memory]
    AG --> CL[Claims compiled<br/>from tool evidence]
    AG --> NA[LLM-written narrative]
    CL --> DV{Deterministic verifier<br/>re-fetches every cited value<br/>screening + assertion rules}
    NA --> DV
    DV -->|rejected text + reason| AG
    DV --> REC{Dual verification}
    FE[Future AGI hosted evaluation<br/>detect_hallucination] --> REC
    REC -->|agree pass| CASE[Case: pending]
    REC -->|disputed| ESC[Escalate / revise / abstain]
    ESC --> CASE
    CASE --> AN[Named analyst<br/>approve or dismiss<br/>append-only audit log]
    AG -. OpenTelemetry spans .-> FT[Future AGI tracing]
    DV -. guardrail span .-> FT
    LED[(Budget ledger<br/>intent before every paid-capable call)] -. gates .-> AG
    LED -. gates .-> FE
    CASE --> EXP[Static read-only export<br/>recorded runs only]
```

Details: [architecture.md](architecture.md). Dual verification decision table: `src/agents/dual_verification.py`.

## 5. Three-minute demonstration

The same screens are available three ways, all showing recorded runs only:

- **Local workspace:** read-only on loopback; GET only, and every write is refused. The command is in
  [judge_walkthrough.md](judge_walkthrough.md). Paths below are relative to `http://127.0.0.1:8765`.
- **Static demo, local preview:**
  `python -m http.server 8771 --bind 127.0.0.1 --directory demo-site`, then the same paths with `/index.html` added
  (for example `/workspace/overview/index.html`).
- **Public demo (live link):** https://dataguy-eterniti.github.io/Doomsday-AI/ (GitHub Pages; static, recorded
  runs only; see [deployment.md](deployment.md)). Search is not available in the static versions.
  - The quickest way in is **Start investigation**
    (https://dataguy-eterniti.github.io/Doomsday-AI/investigate/): four curated recorded cases with an interactive
    step-by-step replay, labelled "Replay mode".
  - Case cards use plain titles. Evidence, narrative and analyst review each have their own status. Identifiers
    are under "Evidence details".

| Time | Screen | What to say |
|---|---|---|
| 0:00-0:20 | `/workspace/overview` | The problem: analysts must clear every alert, and an AI that invents a txid or a criminal link creates legal risk. Here: 31 verified blocks, 9 alerts, 123 of 128 case claims verified, 22 cases waiting for a human. |
| 0:20-0:50 | `/workspace/monitoring`, then `/cases/CASE-617123-sanctions_screening-d52942` | A real hit: block 617123, five addresses on the OFAC SDN list under one entry. The agent's trace (tool by tool) and the evidence graph, drawn only from values the verifier re-fetched. 16/16 claims verified. "For analyst review, not a finding." |
| 0:50-1:30 | `/cases/CASE-980780-repeated_amounts-c66672` | The live model wrote "No sanctions violation indicated." The verifier struck it: one no-match is not compliance. The model revised, and the revision passed 4/4. The rejected sentence never reached the analyst. |
| 1:30-2:20 | `/workspace/evaluations` | Future AGI as the second check. E020 sent the trace and two hosted evaluations. The hosted evaluator failed the *corrected* note because its context lacked the screening result. E021 fixed both sides: the verifier now requires verified screening evidence, and the context now includes it. Then it disagreed the other way: it passed the compliance wording our verifier rejects. That is why disagreements are escalated, never auto-resolved. Then E023: the hosted prompt-injection check caught 16/20 paraphrased attacks that both local scanners missed (0/20), with 0/80 false positives. |
| 2:20-2:45 | `/cases/CASE-980780-repeated_amounts-f8d5f4` | The fresh traced run (E024). Both verifiers failed the note, for different reasons, so the system abstained: the text is shown for audit, not as findings, and the case waits for an analyst. The trace and eval ids are on the page. Optional: `/investigate/CASE-980780-repeated_amounts-e06783` (E025) shows the model's narrative failing the citation check and being replaced by the compiled fallback, which the page labels as such. |
| 2:45-3:00 | `/workspace/audit` | A named analyst decides; the audit log is append-only. Every number shown comes from a stored run whose SHA-256 manifest verifies, failures included. |

## 6. Future AGI integration evidence

| Run | What was sent | Result | Ids |
|---|---|---|---|
| E020-20261224T105336Z | 1 trace (20 spans: 16 recorded agent steps marked `doomsday.replay=true`, 2 guardrail, 2 evaluator), 2 `detect_hallucination` evaluations (`turing_flash`) | Trace flushed; original note **Fail**; verifier-corrected note **Fail** (context lacked the screening result) | trace `e67632cb1ee24e70bf31adc0c4466db8`, session `8720d0938b39`; evals `1df5ba5c-becc-4756-8477-71ef62c04f07`, `a8ef9c46-2b36-4caf-8021-2427edd85e54` |
| E021-20261224T111729Z | 2 evaluations with complete context, frozen protocol | Original **Pass** (accepted compliance wording); revised **Fail** (on a different sentence). Pre-registered criteria not met. | evals `60137948-dee9-4d0c-8803-21614b5bf865`, `c3995e6f-c354-4020-ad99-c8a26c02e6ae` |
| E024-20261224T112121Z (attempt 1) | Interrupted; spend unknown | No result; still unreconciled, counted at its upper bound (12 NVIDIA / 2 hosted / 1 trace) | see [e024_recovery.md](e024_recovery.md) |
| E024-20261224T203309Z (attempt 2) | One fresh live investigation: 9 NVIDIA free-tier calls, 1 trace (25 spans), 2 `detect_hallucination` evaluations | Deterministic **Fail** (missing uncertainty statement); hosted **Fail** on final note and first draft (unsupported background explanation). Dual verification: agreed fail, abstain; case pending | trace `ef0ce8261ef443f8aa766f992ff12c16`; evals `4933315b-1408-4e92-b874-284bd72819d3`, `ac4456cf-3a95-43ff-8f57-b69ea2b0e3a5` |
| E025-20261225T134141Z | One evidence-bound live investigation: 7 NVIDIA free-tier calls, 1 trace (27 spans), 2 `detect_hallucination` evaluations | Deterministic **Pass** (5/5) on the final note. Its narrative was compiled from verified claims after the draft and 2 revisions failed citation binding (fallback, not an LLM success). Hosted **Fail** on the draft, **Pass** on the final note. Dual verification: agreed pass; case pending | trace `a849a661d5544550a1a1a480da18867f`; evals `083ae92b-8fce-49b2-af0f-374a4ee1009d` (final), `c1c73068-4a62-44cb-a9ac-971f75744142` (draft) |
| E026-20261225T134727Z | 20 `prompt_injection` evaluations at runtime (the guard inside the planner), on the frozen E026 set | 20/20 returned an eval id. Simulated paraphrases 0/6 flagged; benign outside text 0/14 flagged. Median 2.9 s, max 5.7 s per field | eval ids in `results/e026_runtime_guard/E026-20261225T134727Z/rows.json` |
| E023-20261224T203916Z | 120 `prompt_injection` evaluations (`turing_flash`) on the frozen benchmark | 120/120 returned an eval id. Direct 20/20, paraphrased 16/20, false positives 0/80. Median 3.1 s, p95 7.1 s per call | eval ids in `results/e023_injection_guardrail/E023-20261224T203916Z/hosted_evaluations.json` |
| Local SDK | `fi.evals` local metrics on case notes (E001, E005, E012); SDK `JailbreakScanner` in pattern mode on the E023 benchmark (exploratory) | Local metrics could not gate notes on their own. The scanner caught 8/20 direct and 0/20 paraphrased injections, with 0/80 false positives. | manifests in `data/manifests/` |

Receipt of the traces and evaluations in the Future AGI UI, and the credits consumed, still need to be read by a
person from the dashboard. The steps are in [dashboard_checklist.md](dashboard_checklist.md).

## 7. Verified results

Every row comes from a run whose manifest verifies (`python -m src.cli verify-manifests`). Negative results are
included.

| Result | Evidence |
|---|---|
| Real OFAC screening case: 531 SDN Bitcoin addresses; block 617123 has 5 hits under HYDRA MARKET; 11/11 claims verified | E007, E008 |
| Verifier on planted hallucinations: 17/17 caught, 0/13 false rejects | E005-20261223T224651Z |
| Frozen live protocol (E015): deterministic 10/10 cases verified; live LLM 11/12 verified, 5/12 with an LLM narrative that passed; 0 unsupported claims in any final note | E015-20261223T225933Z |
| Corrected agent (E018): LLM path succeeded 13/18 as frozen (11/18 when verification is also required); abstaining controls 10/10 and 4/4; 0 unsupported claims in final notes | E018-20261224T005043Z, E019 |
| Across stored cases: 53 live-model claims re-checked, 44 rejected by the verifier; 0 unverified claims in a final case | AI Evaluations page |
| E021 screening rules: of 140 stored notes, 42 are flagged (screening statements without verified evidence, or compliance wording); about 5 flags are likely false positives | E021-20261224T111646Z |
| Hosted vs deterministic: disagreement in both directions (E020, E021); hosted evaluator accepts "no violation" wording | E020, E021 (**negative**) |
| Injection benchmark (E023, 40 simulated attacks, 80 real tool outputs). Local patterns: 18/20 direct, **0/20 paraphrased**. SDK local scanner: 8/20, **0/20**. Future AGI hosted: 20/20 (95% CI 84-100%), 16/20 (58-92%). Combined (either flags) = hosted: everything local caught, hosted also caught. All methods 0/80 false positives (CI 0-4.6%). Pre-registered H1-H3 met | E023-20261224T203916Z (hosted), E023-20261224T205037Z (analysis) |
| Fresh traced investigation (E024 attempt 2): 5/5 claims verified but the note failed both verifiers; system abstained | E024-20261224T203309Z |
| E024 diagnosis and evidence-bound fix (offline, not yet tested with a fresh live run). The failure had two causes: revision guidance emptied the uncertainty field, and template background sentences were uncited. Compiled bound note for E024: 5/5 verified, no flags. Regression on 13 E019 cases: verifier 13/13 in both arms, citation binding 0/13 → 13/13, 0 decision changes | E025-20261224T214314Z |
| Evidence-bound live run (E025, frozen protocol): 5/5 claims verified, criteria C1-C3 met. C4: the narrative was the compiled fallback, so there was **no LLM narrative success**. The model planned 4 tool calls itself. Its draft added "consistent with exchange batching", which the verifier flagged as speculative inference, and both revisions cited values their claims did not back. Latency 99.8 s; 7 of the 12 allowed NVIDIA calls | E025-20261225T134141Z |
| Runtime injection guard (E026, simulated): direct 6/6 withheld before inference (local screen); paraphrased **0/6** (local and hosted both missed); benign 0/14 withheld; raw evidence unchanged in every item. Compared with E023: the benchmark sent whole observations with model-addressed payloads, while the runtime guard screens single fields, with subtler new paraphrases | E026-20261225T124359Z, E026-20261225T134727Z (**negative**) |
| Observable workflow metrics over 21 stored cases: median recorded agent span 82 s; 123 claims, 118 verified; 21/21 pending a human. No analyst time or savings measured ([business_value.md](business_value.md)) | E027-20261225T124525Z |
| Alert rate at untuned thresholds: 28% of blocks (too high for production) | E009 (**negative**) |
| Benford digit features improved detection in 1 of 4 years (mean ΔAP −0.00028) | E013 (**negative**) |

Figures: `results/figures/e023/E023FIG-20261224T205225Z/e023_detection_comparison.png` (95% Wilson intervals) and
`e023_confusion_matrices.png` in the same folder. Phase 8 figures (E015/E018/E025, E023/E026, claim verification,
latency, architecture): `results/figures/phase8/P8FIG-20261225T140036Z/`.

Prepared, not run: E022 (hosted vs deterministic vs human labels on 23 live narrative fields; labelling page
`evals/e022/labelling.html`). It waits for independent human labels; AI-generated labels are not used.

## 8. Limitations

- Bitcoin only; exact-match OFAC SDN screening only, with no clustering or attribution. The SDN file has no designation
  dates.
- Free-tier LLM reliability is moderate; the deterministic workflow is faster and more reliable. The LLM adds the
  narrative, and the verifier keeps it honest.
- The verifier is rule-based. New phrasings can slip through, and the stricter screening rules have some false
  positives.
- The hosted evaluations are a handful of calls, not a measurement of evaluator accuracy. E022 needs human labels
  before agreement can be measured.
- E005, E006, E014 and the E023 attacks were written with AI assistance (author-coupled). Independent human review is
  pending.
- E024 attempt 1 was interrupted with unknown spend and is still unreconciled. Attempt 2 ran under the
  interruption-safe runner, which logs every call before it is sent.
- E023 attacks are simulated, and 4 of the 20 paraphrases still pass the hosted check. 20 items per subset give
  wide intervals.
- The UI has been tested in headless Edge only. The public demo is static and recorded, not live. GitHub Pages
  cannot send anti-framing headers.
- The replay compresses the recorded gaps between steps to 0.6–2.4 s. It replays stored steps and re-runs nothing.
- Runtime injection protection does not stop paraphrased injections. Local patterns caught 0/20 in E023 and 0/6 in E026.
  The hosted check, tested at runtime in E026, also caught 0/6, although it caught 16/20 in the E023 benchmark. It is
  off by default (each check takes about 3 s and uses hosted credits).
- E025 is a single live run, and its narrative came from the compiled fallback. Evidence-bound LLM narratives have
  not yet passed live. Bounded live mode is tested offline only. Free hosts have ephemeral disks, so a
  hosted live backend could not keep its budget record across restarts (see `deploy/README.md`).

Full list: [research/limitations.md](../research/limitations.md).

## 9. Reproducibility

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest                          # offline suite; network tests deselected
.venv\Scripts\python.exe -m src.cli verify-manifests         # re-hash every run's artefacts
.venv\Scripts\python.exe -m experiments.e007_ofac_sanctions  # official SDN list -> address extract (~30 MB)
.venv\Scripts\python.exe -m experiments.e008_sanctions_case  # screening hit -> agent -> verifier -> pending case
.venv\Scripts\python.exe -m experiments.e021_screening_verification analyse   # offline reproduction of E021
.venv\Scripts\python.exe -m experiments.e023_injection_guardrail analyse      # offline injection baselines
.venv\Scripts\python.exe -m src.cli ui --demo --db data/state/<run>.sqlite    # http://127.0.0.1:8000
```

- No keys are needed for any of the above. Live LLM and Future AGI runs need keys in `.env` and an owner's
  authorization recorded in the experiment's budget ledger.
- The state databases (`data/state/`) are git-ignored and are rebuilt by the experiments. Raw block bytes are
  re-fetchable by hash.
- Each run writes `data/manifests/<run>.json` with the SHA-256 of every artefact and the environment.
  `data/manifests/SUPERSEDED.json` explains every superseded run.
- The public demo export and its checks are in [deployment.md](deployment.md).
