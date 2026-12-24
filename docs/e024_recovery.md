# E024 recovery: interrupted attempt and interruption-safe rerun

## What is known about attempt 1 (`E024-20261224T112121Z`)

| Evidence | What it shows |
|---|---|
| Session transcript | The run command started at 11:21:15 UTC. Its output was piped through `tail`, so nothing was printed before exit. The session ended before the call returned, and the next activity was at 11:26:57 UTC. The process ran for at most about 5.7 minutes. |
| `data/state/E024-20261224T112121Z-E018-...sqlite` | Written at 11:21:22 UTC and never modified afterwards. The run passed the protocol, source-checksum and preflight checks and copied the state database. |
| Results, manifest, case | None. The case count in the copy equals the source. |
| Code path | After the copy, the runner registered tracing with Future AGI, then started the investigation (NVIDIA calls). It sent hosted evaluations only after the investigation finished. None of these steps wrote to disk in that version. |

**Not knowable from local files:** whether the trace was registered and any spans exported, how many NVIDIA HTTP
attempts were made (0-12), and whether either hosted evaluation (0-2) was sent. The source database is unchanged
(its SHA-256 matches the frozen protocol).

## How to reconcile it (needs the owner's dashboards)

1. **Future AGI** (<https://app.futureagi.com>, project `doomsdayai`, Tracing tab). Look for a trace between 11:21
   and 11:27 UTC on 2026-12-24 with a root span `e024.fresh_investigation`, attribute `doomsday.run_id =
   E024-20261224T112121Z`. Count its LLM spans and any `futureagi.detect_hallucination.*` spans. Also check the
   evaluation log for evaluations in that window. E020/E021 evaluations ran at about 10:53 and 11:17 UTC and must not
   be counted.
2. **NVIDIA build** (the account's API usage page, if it shows per-request history): requests between 11:21 and
   11:27 UTC.
3. Record what you read:

```powershell
.venv\Scripts\python.exe -m experiments.e024_fresh_traced_investigation reconcile --run E024-20261224T112121Z `
  --by "Your Name" --source "Future AGI tracing tab + NVIDIA usage page, read 2026-12-.." --nvidia N --hosted N --traces N
```

Until then the ledger counts attempt 1 at its upper bound (12 NVIDIA attempts, 2 hosted evaluations, 1 trace), so
the original authorization has nothing left.

## Interruption-safe runner (implemented, tested offline, not run)

- **Ledger** `results/e024_fresh_traced_investigation/ledger.jsonl`: append-only and fsync'd. Every NVIDIA HTTP
  attempt (retries included), the trace registration and each hosted evaluation is written as an *intent* before it is
  sent and as a *result* when it returns. An intent without a result counts as spent.
- **Budget across attempts**: the run takes its budget from the latest authorization minus everything already spent
  under it. A rerun needs a new authorization: `authorize --by NAME` (capped at 12 / 2 / 1 by the protocol).
- **Duplicate prevention**: a hosted evaluation is keyed by run, item and content hash. A recorded result is reused,
  never re-bought. A call whose outcome is unknown is not resent unless `--allow-retry-unknown` is given, and the
  retry still counts against the budget.
- **Resume**: the investigation is saved to `investigation.json` before any hosted call. `run --resume RUN_ID`
  finishes the hosted evaluations, dual verification and case creation without new inference. It runs untraced,
  which keeps the one-trace budget. The case is not created twice.
- **Lock**: `data/state/E024.lock` prevents two runs at once. A killed run leaves the lock in place, and the next run
  refuses until a human inspects `progress.jsonl` and the ledger and removes the lock.
- **Progress**: every step goes to `progress.jsonl` (fsync'd) and to stderr unbuffered. Do not pipe the run through
  `tail`.
- `status` prints the authorization, spend, remaining budget, unknown outcomes and the lock without sending anything.

The same ledger now gates the E022 and E023 hosted loops, so those runs can also be resumed without paying twice.

## Rerun, after the owner confirms credits

```powershell
.venv\Scripts\python.exe -m experiments.e024_fresh_traced_investigation status
.venv\Scripts\python.exe -m experiments.e024_fresh_traced_investigation authorize --by "Name" --note "rerun after credit check"
# Git Bash, because a stale Windows NVIDIA_API_KEY must not override .env:
env -u NVIDIA_API_KEY .venv/Scripts/python.exe -m experiments.e024_fresh_traced_investigation run --confirm-free-tier --approved-by "Name"
```
