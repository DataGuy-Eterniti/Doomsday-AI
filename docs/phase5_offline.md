# Phase 5 preparation — offline triage and NVIDIA adapter

Created with ChatGPT from the supplied source review snapshot on 22 December 2026.
Not an experiment result, deployment or completed Phase 5. Existing results and
thresholds were not changed. No paid inference, remote calls or training occurred.
The existing research AI-assistance log was omitted from the supplied archive;
record this contribution there when applying the patch.

## Local regression

Run from the existing Windows repository, using its existing virtual environment.

```powershell
.venv\Scripts\python.exe -m unittest tests.test_phase5_offline -v
.venv\Scripts\python.exe -m pytest
```

The ten added unittest cases passed in the review environment (Python 3.13.5;
requests present; Future AGI SDK and pytest absent). The full original suite
and real SDK evaluation must be rerun on the Windows machine; no updated total
is claimed. The added tests simulate the provider, and use a synthetic DB seeded
with an existing public transaction fixture. They are not a fraud benchmark.

## Recorded operational triage (no new downloads)

Select an existing E009 database with stored verified blocks and alert signals.
Always write a new SQLite copy, not the original. Stop other local writers first.

```powershell
$Py = Join-Path $PWD ".venv\Scripts\python.exe"
$Source = Get-ChildItem data\state\E009-*.sqlite -File |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $Source) { throw "No E009 source database available." }
$Output = Join-Path $PWD ("data\state\triage-" + (Get-Date -Format yyyyMMdd_HHmmss) + ".sqlite")
& $Py -m src.agents.batch_triage --source $Source.FullName --output $Output --max-cases 3
if ($LASTEXITCODE -ne 0) { throw "Triage failed; inspect output before retrying." }
& $Py -m src.cli ui --db $Output
```

Only recorded alerts and screening hits joined to a locally verified block are
considered. Screening hits are prioritized; previously opened cases (including
dismissed cases) are skipped. Missing or altered cache evidence is unavailable.
Sanctions corroboration requires the same list version. The output includes local
traces and existing Future AGI evaluation results (or an unavailable status).
Cases are pending, not accusations, and never automatically escalated. Zero
eligible alerts is a valid outcome. Historical replay is not live screening.

## NVIDIA — only after authorization

NVIDIA's Kimi K3.1 Pro page advertises a free prototype endpoint:
https://build.nvidia.com/moonshotai/kimi-k3_1-pro .
Verify current project permission, free entitlement and absence of paid billing
with your account first. The adapter requires explicit provider selection,
free-endpoint attestation, the exact NVIDIA endpoint and model, and a 1–12 call
budget including retries. The E010 experiment shares this budget over cases.
No silent provider switch. A free-endpoint attestation is not a billing oracle.

This model accepts text parts for user messages but plain strings for system
and assistant messages. The adapter uses the documented low reasoning setting,
non-streaming and seed. JSON is requested by the planner prompt and checked
locally, not via an undocumented response_format parameter. No key is included
in this patch. A live smoke test and E010 remain unperformed.

For the future live run, set NVIDIA_API_KEY securely in the session (never paste
it into a script or README), LLM_PROVIDER=nvidia,
NVIDIA_FREE_ENDPOINT_CONFIRMED=true, ALLOW_PAID_INFERENCE=false,
LLM_MAX_CALLS=12, LLM_MAX_TOKENS=4096. Until then use LLM_PROVIDER=offline.
Hosted tracing needs separate credentials and a confirmed trace receipt.

## Known limitations

The archive did not include historical databases, results, research manifests,
or the original Windows venv. Do not infer successful live model execution,
trace receipt, financial crime detection or improved accuracy from these tests.
The batch workflow is local; no bank, exchange or regulated production system is
connected. Independent human review and held-out evaluation remain outstanding.
