# Dashboard verification checklist (Future AGI and NVIDIA)

A person with access to the accounts reads these values. They cannot be read from the repository. Times are UTC on
2026-12-24. Write what you see, including "not found"; do not estimate. Developer-plan traces are kept 14 days, so
check before about 2027-01-07.

## A. Future AGI: <https://app.futureagi.com>

**A1. Tracing → project `doomsdayai`** (Observe)

| Check | Expected from local records | Seen? | Notes |
|---|---|---|---|
| E020 trace, about 10:53 | Trace id `e67632cb1ee24e70bf31adc0c4466db8`, session `8720d0938b39`, **20 spans**: 16 recorded agent spans carry `doomsday.replay = true`; 2 guardrail spans (verifier reject, then accept); 2 evaluator spans | ☐ | span count seen: ___ |
| E024 attempt 1, 11:21-11:27 | Root span `e024.fresh_investigation` with attribute `doomsday.run_id = E024-20261224T112121Z`. **May not exist.** If present, count its LLM spans and any `futureagi.detect_hallucination.*` spans. | ☐ present / ☐ absent | LLM spans: ___ · eval spans: ___ |
| Any other trace on 2026-12-24 | None expected besides the two above (E021 sent no trace) | ☐ | |

**A2. Evaluations / eval logs** (`detect_hallucination`, model `turing_flash`)

| Run | Eval id | Expected result | Seen? |
|---|---|---|---|
| E020 original note (10:53) | `1df5ba5c-becc-4756-8477-71ef62c04f07` | Fail | ☐ |
| E020 corrected note (10:53) | `a8ef9c46-2b36-4caf-8021-2427edd85e54` | Fail | ☐ |
| E021 original note (11:17) | `60137948-dee9-4d0c-8803-21614b5bf865` | Pass, score 1.0 | ☐ |
| E021 revised note (11:17) | `c3995e6f-c354-4020-ad99-c8a26c02e6ae` | Fail | ☐ |
| E024 attempt 1 (11:21-11:27) | none recorded locally | **Count any evaluations in this window**: ___ | ☐ |

**A3. Settings → Billing / Usage** (<https://app.futureagi.com/dashboard/settings/billing>)

| Item | Value read |
|---|---|
| AI credits used this period | ___ (public pricing implies about 0.004 for 4 Turing Flash runs; more if E024 sent any) |
| AI credits remaining | ___ |
| Tracing events used | ___ |
| Gateway requests used | ___ (none expected) |
| Any payment method on file / any charge | ☐ none ☐ present: ___ |
| Period end shown | ___ (expected 2026-12-31) |

## B. NVIDIA build (<https://build.nvidia.com>, account used for the API key)

| Item | Value read |
|---|---|
| Requests 11:21-11:27 on 2026-12-24 (E024 attempt 1), if the usage page shows per-request or per-day history | ___ / "not shown" |
| Remaining free credits or request allowance | ___ |
| Any paid plan or card | ☐ none ☐ present |

## C. Record what was read

Send the filled tables back, or run the commands yourself:

```powershell
# E020 receipt and credits
.venv\Scripts\python.exe -m experiments.e020_futureagi_integration confirm --run E020-20261224T105336Z --by "<name>" `
  --trace-seen --evals-seen --credits-used "<value>" --credits-remaining "<value>"
# E024 attempt 1: replaces the upper bound (12 / 2 / 1) with what the dashboards show
.venv\Scripts\python.exe -m experiments.e024_fresh_traced_investigation reconcile --run E024-20261224T112121Z `
  --by "<name>" --source "Future AGI tracing + eval logs, NVIDIA usage, read <date>" --nvidia N --hosted N --traces N
```

Leave out `--trace-seen` or `--evals-seen` if the item was not found: a missing trace is recorded as missing.

## D. Then

A new E024 budget (at most 12 NVIDIA calls, 2 hosted evaluations, 1 trace) is recorded only after the owner approves
it, with `authorize`. See [e024_recovery.md](e024_recovery.md).
