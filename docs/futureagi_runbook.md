# Future AGI hosted tracing and evaluation: runbook

Status on 2026-12-24: **E020 sent one trace and two hosted evaluations** (`E020-20261224T105336Z`, trace id
`e67632cb1ee24e70bf31adc0c4466db8`). Both evaluations returned eval ids and Fail verdicts; see the experiment log.
Receipt in the Future AGI UI is **awaiting human confirmation**. Plans for E021–E024: [futureagi_plan.md](futureagi_plan.md).

## E020: smallest end-to-end integration test (preferred first hosted run)

`experiments/e020_futureagi_integration.py` replaces steps 2–5 below for the first hosted run. It is one trace plus two
hosted evaluator calls, and makes no LLM inference.

| | |
|---|---|
| Source | Recorded live case `CASE-980780-repeated_amounts-c66672` from E018 (manifest checked first). The model wrote "No sanctions violation indicated."; the verifier rejected it (`unsupported_allegation`); the revision passed with 4/4 claims. |
| Trace | 20 spans in one trace: the 16 recorded investigation spans re-emitted with `doomsday.replay=true` and their original timings, plus 2 `GUARDRAIL` spans (the narrative check re-run now: rejected, then corrected) and 2 `EVALUATOR` spans. |
| Hosted evals | `detect_hallucination`, `engine="turing"`, `model="turing_flash"`, inputs `input`, `output`, `context` (the 4 verified claims). One call on the rejected assessment and one on the corrected one. A result whose reported engine is not `turing` is recorded as an error, never as hosted. |
| Cost | 2 Turing Flash evaluations. The public pricing page lists $1.00 per 1,000 runs, about $0.002, from the Developer plan's one-time onboarding credits. Plus a few KB of trace data within the free Observe allowance. Confirm in your account before running. |
| Records | `results/e020_futureagi_integration/<run>/` holds spans.json (with `otel_trace_id`), hosted_evaluations.json, payload.json and summary.json, plus a manifest whose `summary.hosted` feeds the AI Evaluations page. |

```powershell
.venv\Scripts\python.exe -m experiments.e020_futureagi_integration prepare      # offline; writes evals/e020/payload.json
# after you confirm the allowance and authorize the run:
.venv\Scripts\python.exe -m experiments.e020_futureagi_integration run --confirm-free-tier --approved-by "Your Name"
# after you find the trace id in the Future AGI UI (Tracing tab, project from FI_PROJECT_NAME):
.venv\Scripts\python.exe -m experiments.e020_futureagi_integration confirm --run E020-... --by "Your Name" --trace-seen [--evals-seen]
```

The workspace shows "Sent; awaiting UI check" after `run` and "Received in Future AGI" only after `confirm`. The
confirmation is a new manifest; the run manifest is never edited. If register, flush or an evaluation fails, the
exact error (without credentials) is the recorded result.

## What is ready

| Piece | Where | State |
|---|---|---|
| OpenTelemetry export of every investigation span (agent, tool calls, verifier, evaluator) | `src/observability/tracing.py` | Active only when `FI_API_KEY` and `FI_SECRET_KEY` are both set; otherwise no network call. |
| Connectivity check | `python -m src.cli verify-tracing` | Writes a key-free report to `results/raw/tracing_checks/`. |
| Traced live investigation | `python -m experiments.e010_live_planner --max-cases 1` | Uses `init_tracing`, so it exports when keys are set. |
| Hosted evaluation dataset | `evals/e016/live_narratives.jsonl` (23 real LLM narrative fields, verified-claim context, deterministic verdict) | Built by `python -m experiments.e016_futureagi_hosted`. |
| Hosted evaluation run | `python -m experiments.e016_futureagi_hosted --run --confirm-free-tier --max-calls 50` | Refuses without both keys and the consent flag. |

## Steps when the keys arrive

1. Put `FI_API_KEY` and `FI_SECRET_KEY` in `.env` (never in chat, code or results). Leave `FI_PROJECT_NAME` blank for
   the default project `doomsdayai`.
2. Run `python -m src.cli verify-tracing`. Expected result: `flushed`. Anything else is recorded as the outcome.
3. Run one traced live investigation: `python -m experiments.e010_live_planner --max-cases 1`. Note the case's
   `session_id` from its JSON file.
4. **Verification.** Open the Future AGI dashboard (project `doomsdayai`) and confirm that the trace with that session
   shows the spans `agent.investigate`, the tool calls, `verify.note` and `evaluate.investigation`. Take a
   screenshot. Record the session id, the date and who checked in `results/raw/tracing_checks/hosted_receipt.md`.
   Only then may the README say hosted tracing is demonstrated.
5. Confirm in the account that hosted evaluations are within the free allowance. Then run
   `python -m experiments.e016_futureagi_hosted --run --confirm-free-tier --max-calls 50`. Review the raw results
   against the deterministic verdicts, in particular row N for the CYBER2 sentence (run E010-20261223T212806Z,
   uncertainty field). Report agreement and disagreement as found.

## What makes a good bonus demonstration

The eval-driven fix already exists. A live run (E010-20261223T212806Z) passed while its narrative said "pattern
matches known CYBER2 program usage". E014 measured the gap (0 of 23 live narrative fields flagged before, 3 after) and
added the evidence-aware check. The hosted part should show the same story in Future AGI: the trace of an
investigation, and hosted evaluator scores on the same narratives, next to the deterministic verdict.

## Trace fields for separate evaluation (added after E017)

Every investigation's root span (`agent.investigate`) carries these attributes:
- `doomsday.path`: llm / llm_template_narrative / deterministic_fallback / deterministic;
- `doomsday.outcome`: outcome definition v2 (since E019): verified_finding / correct_abstention / no_anomaly /
  insufficient_evidence / missed_abstention / verification_failure / execution_failure. Every outcome that counts
  as a success, including an abstention, needs passed verification. E017/E018 traces used the earlier definition
  (needs_further_investigation instead of verification_failure, and non-alert outcomes without verification);
- `doomsday.outcome_definition`: `v2`;
- `doomsday.verification_passed`: true / false;
- `doomsday.revision_requests`: 0 to 2;
- `doomsday.failure_classes`: comma-separated classes, if any (E019 adds revision_unusable and revision_rejected).

Child spans already separate the stages:
- planning: `llm.complete`;
- tool calls: `tool.*`, where guard rejections show as failed calls with `rejected_before_call`;
- verification: `verify.note`;
- revision: `verify.revision`;
- evaluation: `evaluate.investigation`.

The planner log records `decision_policy`, `structured_output_repair`, `evidence_reused`, `fallback` (with the
provider's error text), `verifier_feedback` (targeted: rejected text, reason, count of verified evidence items),
`revision_unusable`, `revision_verified`, `revision_outcome` and `outcome` events.

## Evaluation-driven improvement: what to show once hosted access works

1. Baseline: the E015 traces as recorded. E017 gives one failure class per log entry. 5/12 LLM investigations
   finished on the LLM path with a verified case.
2. Fix: the changes listed in `research/experiment_log.md` ("Corrective changes after E017").
3. After: the approved E018 live run, traced to Future AGI. Compare the path and outcome distributions and the
   failure classes per stage, against the criteria frozen in `evals/e018/protocol.json`.
4. Second iteration: E019 (`evals/e019/protocol.json`) tests outcome definition v2 and targeted revision. A hosted
   evaluator can score `verify.revision` spans separately: revision fix rate is the stage E018 left weakest (2/8).

Only claim the hosted part once traces and scores are visible in the Future AGI UI. Until then, E017/E018 are local
results.

