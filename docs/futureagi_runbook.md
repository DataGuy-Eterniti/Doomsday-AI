# Future AGI hosted tracing and evaluation: runbook

Status on 2026-12-24: **prepared, not demonstrated.** No hosted trace or hosted evaluation result exists yet. Do not
describe either as working until the checks in step 4 are complete.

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

Every investigation's root span (`agent.investigate`) now carries three attributes:
- `doomsday.path`: llm / llm_template_narrative / deterministic_fallback / deterministic;
- `doomsday.outcome`: verified_finding / needs_further_investigation / insufficient_evidence / correct_abstention /
  no_anomaly / execution_failure;
- `doomsday.failure_classes`: comma-separated classes, if any.

Child spans already separate the stages:
- planning: `llm.complete`;
- tool calls: `tool.*`, where guard rejections show as failed calls with `rejected_before_call`;
- verification: `verify.note`;
- revision: `verify.revision`;
- evaluation: `evaluate.investigation`.

The planner log records `decision_policy`, `structured_output_repair`, `evidence_reused`, `fallback` (with the
provider's error text) and `outcome` events.

## Evaluation-driven improvement: what to show once hosted access works

1. Baseline: the E015 traces as recorded. E017 gives one failure class per log entry. 5/12 LLM investigations
   finished on the LLM path with a verified case.
2. Fix: the changes listed in `research/experiment_log.md` ("Corrective changes after E017").
3. After: the approved E018 live run, traced to Future AGI. Compare the path and outcome distributions and the
   failure classes per stage, against the criteria frozen in `evals/e018/protocol.json`.

Only claim the hosted part once traces and scores are visible in the Future AGI UI. Until then, E017/E018 are local
results.

