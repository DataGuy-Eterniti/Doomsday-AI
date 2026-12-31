<img src="docs/screenshots/wordmark.png" alt="DOOMSDAY AI" width="640">

# DOOMSDAY AI

**DOOMSDAY AI follows stolen money and proves every step.**

A bank customer reports a payment they did not make: "Abeg, 85k left my account and I no send am." A fraud officer adds the
company's transaction export and what the customer said. AI agents find the payment and argue about each account. Code follows
the money through every account and counts every kobo. The officer sees where the money is now, which accounts to hold, and
the proof for each step. A named officer makes the decision.

Eterniti Squad · Future AGI Hacks · Track 1: Real business problems

![Front page: add the transaction export and what the customer said](docs/screenshots/payment_home.png)

![Live run: the agents at work beside the money map](docs/screenshots/payment_live.png)
*Live run on a made-up case, 31 December 2026: ₦500,000 followed through four accounts, with ₦309,905 still there to hold.*

![Accounts to hold, with the case for a hold, the case for the owner, and a blocked claim](docs/screenshots/payment_accounts.png)
*Each account gets both sides. Here the Defender filed a claim the file did not support, so the Gate blocked it.*

DOOMSDAY AI has a second mode, a [Bitcoin withdrawal check](#second-mode-bitcoin-withdrawal-check), described further down.

## Run it

You need Python 3.12.

```powershell
git clone https://github.com/DataGuy-Eterniti/Doomsday-AI; cd Doomsday-AI
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m src.withdrawal              # stolen payment: http://127.0.0.1:8080/
                                                         # Bitcoin check:  http://127.0.0.1:8080/address
```

The three made-up cases on the front page need no file. To trace your own export, add a CSV file. It is read in memory and is
not saved or uploaded. For the AI agents and Future AGI, copy `.env.example` to `.env` and add your keys. Without a model key,
code still traces the money, finds the holds and drafts the messages. On macOS or Linux, use `.venv/bin/python`.

## AI reads, code counts

| Worker | Kind | Job |
|---|---|---|
| Reader | AI | Reads the customer's message, in English or Pidgin, and finds the payments it is about |
| Tracer | Code | Follows the money through every account and accounts for every kobo |
| Hunter | AI | Opens account histories and argues for a hold |
| Defender | AI | Opens account histories and argues that the owner may be innocent |
| Gate | Code | Accepts a claim only if the file proves it, then decides what to hold |
| Writer | AI | Sums up the case; code checks each number, Future AGI checks the wording |

**The rule that cannot be broken.** Still held + other banks + cash + spent + fees + returned + unexplained = the amount stolen.
To the kobo, or nothing is shown.

**Not blocking the wrong person.** An account that many people pay regularly, such as a shop, gets "Call the owner" with a limit
on the amount, not a block. A narration such as "bag of rice" is a question to ask, never proof.

No agent can change an amount, name an account, or place or lift a hold. Full details, privacy and limits:
[docs/stolen_payment.md](docs/stolen_payment.md).

## Scores

21 cases per set. **All of them are made-up data, written by us.** Amounts are counted by code in both arms, so the test is
about reading the message and treating accounts fairly.

| | `first` set | `second` set (new cases) |
|---|---|---|
| Solved, code only | 15 of 21 | 15 of 21 |
| Solved, agents + code | **21 of 21** | **21 of 21** |
| Message gives only a time, or an amount in words: code only / agents + code | 0 of 6 / **6 of 6** | 0 of 6 / **6 of 6** |
| Traced the wrong payment | 0 | 0 |
| AI claims: proved by the file / blocked by the Gate | 43 / 24 | 44 / 12 |
| Summaries that passed Future AGI | 12 of 17 written | 15 of 18 written |

Both runs were on 30 December 2026, with `nvidia/nemotron-3.5-lightning-30b-a3b` on the free tier. Result files:
`results/payment_evals/`. This is not a detection rate: two runs, on cases we wrote ourselves.

## Traced and checked with Future AGI

With Future AGI keys set, each case is one trace. It shows the Reader, the code that traces the money, the Hunter and Defender
with every account history they opened, the Gate with the claims it checked, the Writer, and Future AGI's
`detect_hallucination` check on the summary.

![Future AGI trace of the live run: each agent, the Gate and the hallucination check](docs/screenshots/futureagi_payment.png)

In this live run the Writer said the wrong account held the most money. Every number in its summary was real, so our own number
check passed it. Future AGI's check did not, and the officer never saw that summary. The holds were not affected, because code
decides them.

In the first run, Future AGI failed 5 of 17 summaries. Several gave the wrong amount to the wrong account, because the Writer had
not been told how much each receiver got. We now give the Writer and Future AGI every payment that carried stolen money. In the
second run, on new cases, 3 of 18 failed.

---

# Second mode: Bitcoin withdrawal check

**DOOMSDAY AI is a Bitcoin investigator that proves what it finds.** Open it at `/address` in the app, or `address.html` on the
public page.

A customer asks a crypto exchange to send Bitcoin to an address. A compliance officer has to decide whether to release
it. Paste the address: the agent follows its transactions, screens every address it meets against the US Treasury (OFAC)
sanctions list, and writes a case note with the evidence. The officer releases, holds or escalates.

![Bitcoin check: paste an address](docs/screenshots/home.png)

| Following the money | The case note |
|---|---|
| ![Steps of a check beside a map, with a red path to a listed address](docs/screenshots/withdrawal_check.png) | ![Advice to hold, with each finding and its transactions](docs/screenshots/case_note.png) |

*Made-up sample data, run offline with fixed rules. The red path is the chain to the listed address. The globe is decoration, not data.*

Any address you paste is checked with real Bitcoin data and the real sanctions list. The three sample buttons use
made-up data and say so. Add `--sample` to run offline with the samples only.

### How it avoids hallucinating

| The model does | Ordinary code does |
|---|---|
| Chooses the last two addresses to open | Opens the destination and up to three obvious leads, and screens every address in every transaction it reads |
| Submits typed findings, such as "path N0, N3, N7" | Checks each finding, fetches linking transactions again, and blocks what does not match |
| Suggests release, hold or escalate | Never allows advice less cautious than the evidence, and treats a failed lookup as "hold" |
| Explains itself in a sentence or two | Shows that text only if Future AGI's `detect_hallucination` check supports it |

The model never writes a number, address or finding that reaches the note. Code adds any sanctions match the model left
out. Blocked findings are shown to the officer. A named person decides, once, in an append-only log.

**Measured on 18 synthetic cases:** solved 18. Our best fixed rules without AI solved 16, and simple rules 6. Future AGI passed 15 of
the AI's 18 explanations; the 3 it failed were real mistakes, and the officer never sees those. This is one run on cases we
wrote ourselves, not a detection rate. The bug a trace revealed, and the fix: [docs/hackathon.md](docs/hackathon.md).

### Traced and tested with Future AGI

Every check is one trace: each lookup, each model reply, the evidence gate and the hallucination check.

**The trace that showed us a bug.** The AI said `release`, but code had found a chain to a listed address and advised `hold`. We
counted 13 such cases out of 13. Our prompt was hiding the last link of the chain from the AI.

![Trace before the fix: advice hold, model advice release](docs/screenshots/futureagi_before.png)

**After the fix, on a different address with the same kind of chain.** The AI advised `escalate`, more cautious than the evidence, so
code kept `hold`. The hallucination check is now in the trace. It rejected the AI's
explanation for reversing who paid whom, so the officer never saw it.

![Trace after the fix: advice hold, model advice escalate, with the hallucination check](docs/screenshots/futureagi_after.png)

**What Future AGI caught in that check.** The AI wrote that an address *received* 0.6 BTC from the destination. It had *sent* it.
The verdict is `failed`, and the explanation was withheld.

![Future AGI hallucination check with the AI sentence, the reason and the status failed](docs/screenshots/futureagi_caught.png)

**A real address on the sanctions list.** The AI advised `hold`, and code raised it to `escalate`.

![Trace of a real listed address](docs/screenshots/futureagi_listed.png)

| 18 synthetic cases per run | Before | After (new cases) |
|---|---|---|
| AI advised release although a listed address was found | 13 of 13 | **0 of 15** |
| AI explanations that passed Future AGI | 2 of 18 | **15 of 18** |
| Solved | 16 of 18 | **18 of 18** |

![Terminal output of the last scored run: 18 of 18 solved](docs/screenshots/eval_scores.png)

Details, limits and monitoring (Prometheus and Grafana): [docs/withdrawal_check.md](docs/withdrawal_check.md).

---

# Block monitoring: the earlier research system

The withdrawal check reuses this system's blockchain client, sanctions list and tracing. The rest of this page describes
it. [Recorded demo](https://dataguy-eterniti.github.io/Doomsday-AI/) (nothing on it runs live).

## The problem

Compliance teams at crypto and payment businesses have to clear every alert. That means gathering evidence from the
chain, writing a case note and deciding whether to escalate. AI assistants promise to speed this up, but in
compliance an assistant that invents a transaction id, an amount or a criminal link is worse than none: it creates
regulatory and legal risk. Generic LLM tools give the analyst no way to tell which sentences are true.

DOOMSDAYAI treats the model's output as a draft to be checked, never as a finding.

## How an alert becomes a case

```mermaid
flowchart LR
    A[Confirmed Bitcoin blocks<br/>read-only, proof-of-work verified] --> B[Signals<br/>OFAC SDN screening<br/>amount outliers, repeated amounts<br/>digit profile]
    B -->|alert or screening hit| C[Investigation agent<br/>plans and calls bounded tools]
    C --> D[Claims compiled from<br/>tool evidence]
    C --> E[LLM-written narrative]
    D --> F{Deterministic verifier<br/>re-fetches every cited value<br/>checks every number, identifier<br/>and assertion}
    E --> F
    F -->|unbacked text removed and flagged| G[Case: pending]
    G --> H[Named analyst<br/>approve or dismiss<br/>append-only audit log]
```

1. **Monitor.** A bounded, read-only client fetches final blocks (6 confirmations) over HTTPS GET. It checks each
   block's hash, Merkle root and proof of work. Nothing is ever broadcast.
2. **Detect.** Each block gets OFAC SDN screening (an exact address match against the official list) and empirical
   anomaly signals with rolling baselines. Each signal carries its evidence, or `INSUFFICIENT_EVIDENCE`.
3. **Investigate.** For each alert, the agent plans and calls tools (`get_signals`, `fetch_block`, `fetch_tx`,
   `screen_address`, ...). It keeps a case memory and a planner log. The LLM writes the headline, assessment and
   uncertainty. The claims themselves are compiled from the evidence its tool calls returned.
4. **Verify.** The verifier re-fetches every cited value. It removes claims whose identifiers or numbers are not
   backed, and it flags narrative text that goes beyond the evidence (see below).
5. **Decide.** The case waits for a named analyst. Approve or dismiss requires a reason, and both are written to an
   append-only audit log.

## Why an analyst can trust a case

| Layer | What it catches |
|---|---|
| Reference re-fetch | Every `(type, id, field, value)` a claim cites is fetched again from the source and compared. |
| Identifier and number binding | A claim may not mention a txid, address or number its references do not back. A number next to "fee" must come from a fee field ("right number, wrong field"). |
| Narrative number check | Every number of 10 or more in the LLM's prose must match a verified value. This was added after a live note turned a block timestamp into the wrong date. |
| **Evidence-aware assertion check** (new) | Flags criminal allegations, ownership or control, intent and typology ("structuring", "to evade"), speculation ("pattern matches known usage") and sanctions exposure the evidence does not support. Affiliation and sanctions statements pass only for entities and addresses with a *verified* listing. |
| Certainty and action limits | No "proves" or "definitively"; the only allowed actions are analyst review or insufficient evidence. |
| Human approval | Nothing leaves the system without a named analyst's recorded decision. |

## Results (each from a run whose SHA-256 manifest verifies)

| What | Result | Evidence |
|---|---|---|
| Real sanctions screening case | The official OFAC SDN list (12/18/2026) yields 531 distinct Bitcoin addresses. Screening block 617123 found 5 hits under one SDN entry (HYDRA MARKET, uid 36216). 11/11 claims verified; the case is pending analyst review. | E007, E008 |
| Early live LLM runs (development, NVIDIA build free tier, Nemotron 30B) | 12 recorded runs on that case while the design was changing. When the LLM wrote claims itself, **0 of its 23 claims verified, and none reached a case**. With claims compiled from tool evidence, one run (E010-20261223T212806Z) passed 15/15 with an LLM-written narrative. Under the stricter Phase 7 assertion check, one sentence of that narrative would now be flagged (see below). | E010, `research/experiment_log.md` |
| **Live reliability, frozen protocol** | 10 real signals across 5 categories, same signals in both arms. Deterministic workflow: 10/10 cases verified, median 6.2 s. Live LLM (12 investigations): 11/12 cases verified. 5/12 had an LLM-written narrative that passed (3 first attempt, 2 after revision). 1 was caught and failed, 2 got a template note, and 4 fell back after provider errors. **0 unsupported claims in any final note.** Median 94 s. | E015-20261223T225933Z |
| Planted hallucinations | The verifier caught 17/17 planted errors with 0/13 false rejects. Re-confirmed after the Phase 7 changes. | E005-20261223T224651Z |
| Challenge set (AI-authored, provisional) | 10/10. Human review is pending; not independent evidence. | E006-20261223T224749Z |
| Assertion check, before and after | On a frozen set of 57 sentences with paraphrases, detection rose from 6/34 to 34/34, with 0/23 false positives. On the 23 real LLM-written narrative fields: 0 flagged before, 3 after, including "pattern matches known CYBER2 program usage". The set is author-coupled (same tool wrote checker and set); one error found on it was fixed. | E014-20261223T224030Z |
| Prompt-injection screening (Future AGI hosted vs local) | On 40 simulated attacks inside copies of real tool outputs, plus 80 real tool outputs. Local patterns caught 18/20 direct and **0/20 paraphrased** attacks; the Future AGI SDK local scanner caught 8/20 and **0/20**. The Future AGI hosted check caught 20/20 and 16/20, with 0/80 false positives for every method. Combining local and hosted adds nothing over hosted alone. | E023-20261224T203916Z, E023-20261224T205037Z |
| Fresh traced investigation | A live free-tier NVIDIA investigation traced end to end in Future AGI (25 spans, 2 hosted evaluations). 5/5 claims verified, but both verifiers failed the note for different reasons, so the system abstained and the case waits for an analyst. | E024-20261224T203309Z |
| Evidence-bound live run (frozen protocol) | 7 NVIDIA calls (all HTTP 200), 4 tool calls chosen by the model, 0 blockchain requests, 99.8 s. 5/5 claims verified. The draft was flagged for speculative inference and uncited statements, and both revisions cited values their claims did not back. The narrative was therefore **compiled from verified claims: a fallback, not an LLM success**. Hosted `detect_hallucination` failed the draft and passed the final note. 1 trace (27 spans). The case is pending. | E025-20261225T134141Z |
| Runtime injection guard (simulated attacks inside the planner) | Direct 6/6 withheld before inference, all by the local screen. Paraphrased **0/6**: local and hosted both missed them. Benign outside text 0/14 withheld. Raw evidence unchanged; a guardrail span for every item. Hosted check median 2.9 s per field. E023 had caught 16/20 paraphrases; that benchmark sent whole observations with model-addressed payloads, while E026 sends single fields with subtler wording. | E026-20261225T124359Z (local), E026-20261225T134727Z (hosted) |
| Alert rate (negative) | At untuned thresholds, 28% of evaluable blocks raised at least one statistical alert. That is too many for production triage; baselines need a longer window. | E009 |
| Benford digit features (negative) | On the BitcoinHeist benchmark with temporal folds, adding digit features improved average precision in 1 of 4 eligible years (mean change −0.00028). | E013 |

Figures for these results: `results/figures/phase8/P8FIG-20261225T140036Z/` (investigation performance, injection detection, claim verification,
latency, architecture).

Failures are kept. Every live run, including the 403s, fallbacks and failed notes, is logged with its manifest.
Superseded runs are listed in `data/manifests/SUPERSEDED.json` with a reason.

## What runs live and what is replayed

| Mode | Status |
|---|---|
| Live blockchain monitoring | Working: bounded Esplora client (blockstream.info), verified blocks, health and checkpointing (E002, E004). |
| Historical replay | Working: investigations re-run offline from recorded, checksummed evidence (E012, the UI's "investigate" action). |
| Live LLM inference | Working on the NVIDIA build free tier. Under the frozen E015 protocol it produced a verified LLM-written case in 5 of 12 investigations. Every other case still reached the analyst verified, through the template or the deterministic fallback, and is labelled as such. Paid inference is refused by configuration. |
| Future AGI evaluation (local) | Working: the SDK's local evaluators run on case notes (E001, E005, E006, E012). Their text metrics could not gate notes on their own, so the deterministic verifier is the gate. |
| Future AGI tracing and hosted evaluation | Sent, with every id recorded. E020 and E021: one trace of 20 spans and four hosted `detect_hallucination` evaluations; the hosted evaluator and the deterministic verifier disagreed in both directions, and both runs are kept as negative findings. E024: one live trace of 25 spans and two evaluations, where both verifiers agreed to fail the note. E023: 120 hosted `prompt_injection` checks. Receipt in the Future AGI UI is not yet confirmed by a person. Disagreements are escalated to the analyst (dual verification). See [docs/submission.md](docs/submission.md#6-future-agi-integration-evidence). |

## The analyst workspace

![Overview: what is monitored, what needs investigation, what has been verified and what needs a human decision](docs/screenshots/overview.png)

| Investigation queue | Verifier corrections |
|---|---|
| ![Queue](docs/screenshots/investigation_queue.png) | ![A live model's unsupported sentence rejected, then corrected](docs/screenshots/verifier_correction.png) |

- **Navigation:** Operations (Overview, Monitoring, Investigations, Screening), Intelligence (Analytics, AI
  Evaluations) and Administration (Audit, Settings). The sidebar collapses on desktop and becomes a drawer on mobile.
  Search covers case ids, block heights, hashes, txids and addresses. Old URLs redirect to the new sections.

- **Case page:** a summary, the investigation trace (signal → each tool call → verifier → analyst), an interactive
  evidence graph (select a node to highlight the claims that cite it) and every claim with its cited evidence.
  Rejected claims are struck through and red. **Verifier corrections** lists any statement the verifier rejected
  during the investigation, and whether the model's revision then passed.
- **Queue:** one card per case, with the verified-claim ratio and which planner wrote it (live LLM, compiled claims
  or template fallback).
- **Overview:** four answers computed from the stored runs: what is monitored, what needs investigation, what has
  been verified and what needs a human decision. Detailed metrics live in Analytics and AI Evaluations.
- **Judges:** a six-step tour is in [docs/judge_walkthrough.md](docs/judge_walkthrough.md). The submission pack
  (description, architecture, three-minute demo, Future AGI evidence, results, limitations, reproducibility) is
  [docs/submission.md](docs/submission.md).

![A live LLM note in which no claim could be verified](docs/screenshots/case_rejected_claims.png)
*A live run in which every claim the LLM wrote failed verification. The case shows "insufficient evidence" instead of
the model's text, and the failed references are drawn red and dashed.*

## Benford's Law: a supplementary signal

Benford deviations are **anomaly indicators, not proof of fraud**, and every Benford output carries that caveat and
its applicability status. The forensics library gates on sample size, because chi-square rejects near-conforming
data at large n and MAD labels are unreliable below about 1,000. Bitcoin output values do not follow Benford's Law
in the first place (MAD 0.0196, n = 51,561), because of protocol and usage structure. In a controlled ablation (E013),
digit features did **not** consistently improve detection. They remain a supplementary screening signal and are not
used as a detector.

## Quick start (Windows PowerShell)

Requires Python 3.12. Commands run from the repository root.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest                       # offline suite (network tests deselected)

# Open the analyst workspace. It is empty on a fresh clone: run the sanctions pipeline below first
.venv\Scripts\python.exe -m src.cli ui --db data/state/E008-20261219T144218Z.sqlite --demo   # http://127.0.0.1:8000
```

`data/state/` is git-ignored. To produce a case database on a fresh clone, run the sanctions pipeline:

```powershell
.venv\Scripts\python.exe -m experiments.e007_ofac_sanctions     # official OFAC SDN list -> Bitcoin address extract (about 30 MB)
.venv\Scripts\python.exe -m experiments.e008_sanctions_case     # screening hit -> agent -> verifier -> pending case
.venv\Scripts\python.exe -m src.cli run-e2e --demo-if-no-alert  # live: poll final blocks -> signals -> agent -> case
.venv\Scripts\python.exe -m src.cli cases list --db data/state/<run>.sqlite
.venv\Scripts\python.exe -m experiments.e014_assertion_checks   # assertion checks, before and after
```

**Optional keys** go in `.env` (copy `.env.example`; `.env` is git-ignored and never committed):
- **Live LLM:** `LLM_PROVIDER=nvidia`, `NVIDIA_API_KEY`, and `NVIDIA_FREE_ENDPOINT_CONFIRMED=true` only after you
  have confirmed the free tier. Run `python -m experiments.e010_live_planner`.
- **Future AGI tracing:** `FI_API_KEY` and `FI_SECRET_KEY`. Run `python -m src.cli verify-tracing`.
- **Authenticated analyst UI** (approve and dismiss): `UI_ANALYST_USERNAME` and `UI_ANALYST_PASSWORD`. See
  [docs/phase4_operations.md](docs/phase4_operations.md).

Without keys, everything runs offline with the deterministic planner. `ALLOW_PAID_INFERENCE` stays `false`.

## Repository map

```
src/connectors/   bounded Bitcoin client, consensus parser with PoW/Merkle checks, OFAC SDN parser
src/detection/    anomaly signals and sanctions screening
src/forensics/    Benford tests with sample-size and applicability gates
src/agents/       investigator (LLM or deterministic planner), tools, memory, verifier, assertion checks
src/compliance/   case lifecycle and append-only audit log
src/ui/           analyst workspace (FastAPI + Jinja; evidence graph)
experiments/      E001-E016, one module per experiment, each writing a SHA-256 manifest
evals/            E005 planted hallucinations, E006 challenge set, E014 assertion set, E015 frozen protocol,
                  E016 hosted-evaluation dataset
research/         protocol, experiment log, limitations, AI assistance record
docs/             architecture, checkpoints, operations, screenshots
```

Architecture: [docs/architecture.md](docs/architecture.md). Current state for contributors: [docs/HANDOFF.md](docs/HANDOFF.md).

## Limitations

- Bitcoin only; covers OFAC SDN addresses only, with exact matching (no clustering or address attribution).
- The classic SDN file carries no designation dates, so a listing may postdate the transaction it matches.
- Free-tier LLM reliability is moderate at best: 5 of 12 live investigations (E015) produced a verified case with an
  LLM-written narrative. The deterministic workflow passed 10/10 and is about 15 times faster. 4 fallbacks have no
  recorded cause (logging since fixed).
- The assertion check is rule-based. New phrasings can slip through, and harmless alternative explanations are
  rejected unless they are phrased as limits.
- E006 and E014 were written with AI assistance and are not independent evaluations.
- Paraphrased prompt injections pass the runtime guard: 0/6 caught in E026, by local patterns and the hosted check alike.
- In the single E025 live run, the model's narrative never passed the citation check; the note came from the compiled fallback.
- The analyst UI runs locally only. A static read-only export is prepared but not deployed
  ([docs/deployment.md](docs/deployment.md)).

Full list: [research/limitations.md](research/limitations.md).

## Research integrity and AI assistance

Every reported number comes from a run whose manifest verifies; downstream experiments verify their inputs first.
Past evidence is never edited or deleted. AI tools were used under the team's direction for parts of the code, tests
and documentation, as recorded in [research/ai_assistance.md](research/ai_assistance.md).

## Licence and data

Bitcoin data is public ledger data from the open-source Esplora API. Sanctions data is the official OFAC SDN list. See
[research/DATASET_REGISTER.md](research/DATASET_REGISTER.md). A project licence has not been chosen yet.
