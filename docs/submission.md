# DOOMSDAY AI: submission pack

Eterniti Squad · Future AGI Hacks · Track 1: Real Business Problems. Status on 2026-12-24.

## 1. Project description

DOOMSDAY AI is an agentic financial-crime investigation platform for crypto and payment compliance teams. It
monitors confirmed Bitcoin blocks, screens them against the official OFAC SDN list and raises statistical anomaly
signals. For each signal, an AI agent plans and calls tools to gather evidence and writes a case note.

A deterministic verifier then re-fetches every value the note cites from the blockchain or the sanctions list. It
removes anything it cannot back and flags wording that goes beyond the evidence. Examples are "no sanctions
violation" from a single no-match, ownership, intent, and conclusions stronger than the claims. Future AGI traces the
investigation and evaluates the note as a second, independent check. When the two checks disagree, the case is
escalated to the analyst rather than resolved automatically.

The system never blocks, freezes, accuses or files anything: a named analyst decides every case, and the decision is
written to an append-only audit log.

## 2. Architecture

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

## 3. Three-minute demonstration

Start the read-only workspace (loopback, GET only, every write refused). The command is in
[judge_walkthrough.md](judge_walkthrough.md), and the static export works the same way.

| Time | Screen | What to say |
|---|---|---|
| 0:00-0:20 | `/workspace/overview` | The problem: analysts must clear every alert, and an AI that invents a txid or a criminal link creates legal risk. Here: 31 verified blocks, 9 alerts, 113 of 118 case claims verified, 20 cases waiting for a human. |
| 0:20-0:50 | `/workspace/monitoring`, then `/cases/CASE-617123-sanctions_screening-d52942` | A real hit: block 617123, five addresses on the OFAC SDN list under one entry. The agent's trace (tool by tool) and the evidence graph, drawn only from values the verifier re-fetched. 16/16 claims verified. "For analyst review, not a finding." |
| 0:50-1:30 | `/cases/CASE-980780-repeated_amounts-c66672` | The live model wrote "No sanctions violation indicated." The verifier struck it: one no-match is not compliance. The model revised, and the revision passed 4/4. The rejected sentence never reached the analyst. |
| 1:30-2:20 | `/workspace/evaluations` | Future AGI as the second check. E020 sent the trace and two hosted evaluations. The hosted evaluator failed the *corrected* note because its context lacked the screening result. E021 fixed both sides: the verifier now requires verified screening evidence, and the context now includes it. Then it disagreed the other way: it passed the compliance wording our verifier rejects. That is why disagreements are escalated, never auto-resolved. |
| 2:20-2:45 | `/cases/CASE-617123-sanctions_screening-1aea6a` | When nothing verifies (0/5), the case says "insufficient evidence" instead of showing the model's text. |
| 2:45-3:00 | `/workspace/audit` | A named analyst decides; the audit log is append-only. Every number shown comes from a stored run whose SHA-256 manifest verifies, failures included. |

## 4. Future AGI integration evidence

| Run | What was sent | Result | Ids |
|---|---|---|---|
| E020-20261224T105336Z | 1 trace (20 spans: 16 recorded agent steps marked `doomsday.replay=true`, 2 guardrail, 2 evaluator), 2 `detect_hallucination` evaluations (`turing_flash`) | Trace flushed; original note **Fail**; verifier-corrected note **Fail** (context lacked the screening result) | trace `e67632cb1ee24e70bf31adc0c4466db8`, session `8720d0938b39`; evals `1df5ba5c-becc-4756-8477-71ef62c04f07`, `a8ef9c46-2b36-4caf-8021-2427edd85e54` |
| E021-20261224T111729Z | 2 evaluations with complete context, frozen protocol | Original **Pass** (accepted compliance wording); revised **Fail** (on a different sentence). Pre-registered criteria not met. | evals `60137948-dee9-4d0c-8803-21614b5bf865`, `c3995e6f-c354-4020-ad99-c8a26c02e6ae` |
| E024-20261224T112121Z | Interrupted; spend unknown | No result | see [e024_recovery.md](e024_recovery.md) |
| Local SDK | `fi.evals` local metrics on case notes (E001, E005, E012); SDK `JailbreakScanner` in pattern mode on the E023 benchmark (exploratory) | Local metrics could not gate notes on their own. The scanner caught 8/20 direct and 0/20 paraphrased injections, with 0/80 false positives. | manifests in `data/manifests/` |

Receipt of the traces and evaluations in the Future AGI UI, and the credits consumed, still need to be read by a
person from the dashboard (`python -m experiments.e020_futureagi_integration confirm ...` records it).

## 5. Verified results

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
| Injection benchmark (E023, 40 simulated attacks, 80 real tool outputs): local patterns catch 18/20 direct, 0/20 paraphrased, 0/80 false positives | E023-20261224T125422Z (hosted not run) |
| Alert rate at untuned thresholds: 28% of blocks (too high for production) | E009 (**negative**) |
| Benford digit features improved detection in 1 of 4 years (mean ΔAP −0.00028) | E013 (**negative**) |

Prepared, not run: E022 (hosted vs deterministic vs human labels on 23 live narrative fields; labelling page
`evals/e022/labelling.html`) and the hosted part of E023.

## 6. Limitations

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
- One E024 attempt was interrupted with unknown spend. The runner now logs every call before it is sent.
- The UI has been tested in headless Edge only. The public demo is static and recorded, not live.

Full list: [research/limitations.md](../research/limitations.md).

## 7. Reproducibility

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
