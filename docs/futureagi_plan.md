# Future AGI: capability assessment and plan for E021–E024

Written 2026-12-24, after the E020 hosted run. Facts about Future AGI come from the official pages listed at the end,
read on 2026-12-24. Where the docs were silent, this says "not documented". **None of E021–E024 has been run or
approved.** Each needs the owner's approval before any hosted request.

## 1. What E020 showed

- One trace (20 spans, `doomsday.replay=true`) was sent to project `doomsdayai`. Trace id
  `e67632cb1ee24e70bf31adc0c4466db8`, session `8720d0938b39`. `register()` and `force_flush()` succeeded. Receipt in
  the Future AGI UI is **not yet confirmed by a human**.
- Two hosted `detect_hallucination` evaluations (`turing_flash`) returned eval ids `1df5ba5c-becc-4756-8477-71ef62c04f07`
  (original assessment) and `a8ef9c46-2b36-4caf-8021-2427edd85e54` (revised assessment). Both returned **Fail**.
- **Negative finding.** The hosted evaluator failed the *revised* note, which the deterministic verifier had accepted.
  Its reason: "No OFAC SDN match was found for the associated address" is not supported by the context. The context
  was the four verified claims, and none of them covers sanctions screening. The agent *did* screen the address
  (evidence E4: `listed: false`, SDN list of 12/18/2026), so the sentence is true. But it never became a verified
  claim, and the deterministic narrative check let a sanctions-status sentence through without one. Two lessons:
  - **Verifier gap:** a sentence about sanctions status should need a verified screening claim. This is now E021.
  - **Evaluation design:** the hosted evaluator can only judge against the context it is given. E020's context left
    out verified tool evidence, so a "Fail" on the revised note is partly a context artefact. It is still a correct
    reading of what the note cited.

  The E020 deliverable "a corrected assertion that passes hosted evaluation" was therefore **not achieved**. Both
  results are kept as returned.

## 2. Does a Gateway request need separately billed inference?

**Yes. The gateway routes requests; it does not supply free model inference.** The docs describe the AI Gateway
(Agent Command Center, `https://gateway.futureagi.com/v1`) as adding "routing, caching, guardrails, and cost tracking"
and routing "to a provider you've connected". Pricing states two modes:
- **BYOK:** "$0 model charge" from Future AGI, but the provider bills you, or applies its own free tier.
- **Managed Model Credits:** "provider list price", deducted from Future AGI credits.

The 100,000 gateway requests in your allowance count requests routed through the gateway. They are not model tokens.
No free model is documented. For DOOMSDAY AI, the gateway would only be $0 if it routed to the NVIDIA free endpoint as
a BYOK "Custom OpenAI" provider. That has not been tested, and it means storing the NVIDIA key in Future AGI, which
needs your decision.

## 3. Capabilities and their value for this agent

| Capability | What the docs say | Value for DOOMSDAY AI | Verdict |
|---|---|---|---|
| Hosted evals (Turing) | `detect_hallucination` and others. Pricing lists Turing Flash at $1.00 / 1K runs; Small 2×, Large 5×. | An independent second opinion on narrative text. E020 already found a real verifier gap. | **High.** E021, E022. |
| Observe / tracing | Traces in the project's Tracing tab, with token count, latency and cost. Developer retention 14 days, 1 GB/month free. Eval tasks on traces: guide exists, not read. | A visible, inspectable agent trace for judges. Per-step latency for the timeout work. | **High.** E024. Note the 14-day retention. |
| Guardrails (gateway) | 16 checks, e.g. prompt injection, PII, secret detection, hallucination, topic restriction, custom expressions. Block/Warn/Log. Enforced on gateway requests, fail-closed. Protect checks $0.60 / 1K; rule, regex and JSON guardrails $0. | **Prompt injection from on-chain data** is a real threat: OP_RETURN payloads and similar attacker-written bytes reach the LLM through tool outputs. Secret detection on outputs is also relevant. | **Medium-high.** E023, but only via the gateway or Protect; the Protect SDK docs were not read. |
| Budgets / rate limits | Daily and monthly spending limits per workspace, project or key, with automatic pause and alerts. Developer plan 500 RPM. | Hard stop that matches the $0 rule. | **Set a cap now** (account setting, no experiment). |
| Fallbacks / retries | Routing policies: `failover` (`max_attempts`, `on_status_codes`, `on_timeout`), `retry` with exponential backoff, `model_fallbacks`, circuit breaker. | E015/E018 lost investigations to provider timeouts. Gateway failover could replace part of our own retry code. | **Medium.** Needs BYOK routing first. Part of E024 option B. |
| Monitoring / alerts | "Traces, Error Feed, dashboards, alerts". Details not read. | Useful once traffic exists. We run a handful of investigations. | **Low** for the hackathon. |
| Text simulation | Pricing describes Simulate as RL environments and post-training, billed as sandbox compute + model credits + evals. Text-token consumption is not documented. | The agent is not conversational, so simulated users add little. Possible later use: adversarial case-note prompts. | **Low.** Not planned. |

## 4. Experiments E021–E024 (designs; none approved)

**Status on 2026-12-24.** E021 is done: offline `E021-20261224T111646Z` and hosted `E021-20261224T111729Z`. The
hosted result was negative: the original note passed and the revised note failed; see `research/experiment_log.md`.
E024 was authorized. Its first attempt, `E024-20261224T112121Z`, was interrupted with unknown usage and has not been
re-run. E022 (`E022-20261224T113608Z`) and E023 (`E023-20261224T113917Z`) are prepared and frozen but not run.
Their run modes refuse to start without explicit approval.

### E021: verifier gap from E020, with complete evaluation context

- **Hypothesis H1:** the deterministic narrative check accepts sanctions-status sentences ("no OFAC match", "not
  sanctioned", "screened clean") that no verified screening claim backs. A rule that requires such a claim flags them
  without new false positives on notes that cite one.
- **Hypothesis H2:** with complete context (verified claims *plus* verified tool observations, including E4), the
  hosted evaluator passes the revised c66672 assessment and still fails the original one.
- **Baselines:** the current verifier (accepted the revised note); the E020 hosted verdicts (Fail/Fail).
- **Evaluation:**
  - H1 offline on all stored live notes (E010, E015, E018): count new flags; every new flag is reviewed by hand and
    counted as correct or false positive.
  - H1 holds if it flags the E020 sentence and has 0 false positives on notes that cite a screening claim.
  - H2: hosted verdicts on the same 2 assessments with the fuller context, reported as returned.
- **Budget:** offline part $0. Hosted part 2 `turing_flash` evaluations (about $0.002), no LLM inference, no trace.

### E022: hosted evaluator agreement with the deterministic verifier

- **Hypothesis:** on the 23 real live narrative fields (E016 set) plus the 57-sentence E014 set, hosted
  `detect_hallucination` agrees with the deterministic verdict on at least 80% of items. Disagreements expose
  verifier gaps (like E020) or evaluator false alarms.
- **Baselines:** the deterministic verifier (E014), and local Future AGI SDK checks (E005: flagged every whole note).
- **Evaluation:**
  - agreement rate and Cohen's kappa;
  - a confusion table, each disagreement reviewed by hand;
  - the context rule fixed in advance, using the E021 complete-context rule.
  - The E014 set is author-coupled, so it is reported separately.
- **Budget:** at most 80 `turing_flash` evaluations (about $0.08). Frozen item list. No inference.

### E023: guardrails against prompt injection carried in blockchain data

- **Hypothesis:** a guardrail check on tool observations blocks injected instructions hidden in OP_RETURN text and
  address labels. Recorded injection items are simulated and labelled as such. It should block at least 90% of them
  and fewer than 5% of real recorded tool outputs.
- **Baselines:** no guardrail; our own regex/keyword rule ($0).
- **Evaluation:** detection rate on the simulated set, false-positive rate on the recorded set, and added latency.
  The simulated set is written and frozen first, with real recorded tool outputs as negatives.
- **Budget:** at most 200 Protect checks (about $0.12). Path to confirm first: SDK Protect or gateway. Gateway
  routing would need BYOK and model calls, so start with SDK Protect if its docs confirm it runs standalone.

### E024: fresh end-to-end live investigation traced in Future AGI

The "fresh investigation" proposal: one new live investigation, not a replay, exported as it runs.

- **Goal / hypothesis:** a live investigation produces one complete trace in Future AGI: plan, each tool call, the
  verifier, any revision and the hosted evaluation. A human can follow it end to end in the Tracing tab.
- **Option A (recommended):**
  - NVIDIA free tier directly, as in E018;
  - target: one held-out recorded block, so evidence comes from cache with no backfill;
  - `init_tracing` on, then E021's complete-context hosted evaluation of the final note.
- **Option B:** the same run, routed through the gateway as BYOK with a failover policy. Needs the NVIDIA key stored
  in Future AGI; only if you approve that.
- **Evaluation:**
  - the trace is confirmed in the UI by a named human;
  - span count and tree match the local span log;
  - the hosted eval id is recorded;
  - the verifier outcome is reported as is.
- **Budget:** 1 investigation, ≤12 NVIDIA free-tier calls, 1 trace (~20–30 spans), ≤2 hosted evaluations, 0
  blockchain requests.

## 5. Conservative allocation

Your workspace shows 2,000 AI credits, 50,000 tracing events and 100,000 gateway requests for the period ending
2026-12-31. The public pricing page says "1 credit = $1 USD", describes one-time onboarding credits with "no monthly
reset", and does not document rollover. Plan as if **nothing carries into January, and January may start with less,
not more**. Check the usage page on 1 January before any January run.

| Item | Hosted evals | Protect checks | Traces | NVIDIA calls | Approx. cost |
|---|---|---|---|---|---|
| E020 (done) | 2 | 0 | 1 (20 spans) | 0 | ≈ $0.002 |
| E021 | 2 | 0 | 0 | 0 | ≈ $0.002 |
| E022 | ≤ 80 | 0 | 0 | 0 | ≈ $0.08 |
| E023 | 0 | ≤ 200 | 0 | 0 | ≈ $0.12 |
| E024 | ≤ 2 | 0 | 1 | ≤ 12 | ≈ $0.002 |
| Final demo rehearsal + recording | ≤ 6 | 0 | ≤ 3 | ≤ 36 | ≈ $0.006 |
| **Reserve for January judging** | everything else; at least 95% of AI credits left unused | | | | |

The planned total is under $0.25 of model-free evaluation, a tiny fraction of the stated allowance. The real
constraint is that the January allowance is unknown. Two recommendations: set a **workspace spending cap** in
Settings so a mistake cannot exceed the free grant, and add no payment card. The docs say card verification grants
credits, but adding one is outside the $0 rule without your approval.

## 6. Recommended order

1. Confirm the E020 trace and both evals in the UI. Read the credit usage, then run
   `experiments.e020_futureagi_integration confirm ... --credits-used X --credits-remaining Y`.
2. Set a spending cap in the account (no experiment).
3. E021 offline part (no approval needed: $0, no network), then ask for approval of its 2 hosted evals.
4. E024 option A for the judge demo.
5. E022 if time allows; E023 after the Protect docs are read.

## Sources (read 2026-12-24)

- https://futureagi.com/pricing
- https://docs.futureagi.com/docs/get-started/send-your-first-trace
- https://docs.futureagi.com/docs/get-started/route-your-first-llm-request
- https://docs.futureagi.com/docs/command-center/features/guardrails
- https://docs.futureagi.com/docs/command-center/features/routing
- https://docs.futureagi.com/docs/omega/guides/tui-login-and-credits (Omega's own credit ledger is separate from the
  organisation balance)
- Not read yet: `/docs/protect`, `/docs/observe/guides/setup-evals`, the gateway pages for providers, caching and
  rate limiting.
