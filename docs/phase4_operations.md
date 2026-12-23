# Phase 4 local operations

Phase 4 acceptance is incomplete. Continue offline until project-permitted, billing-disabled inference
credentials are configured. The user has not authorized committing, pushing, publishing or deployment.

## Analyst application

Configure `UI_ANALYST_USERNAME` and `UI_ANALYST_PASSWORD` in the ignored `.env`, using a unique password
of at least 16 characters. Optional `UI_VIEWER_USERNAME` and `UI_VIEWER_PASSWORD` provide read-only access.
Do not paste passwords or API keys into chat, reports or command history. The browser uses its standard
HTTP Basic sign-in dialog. Without an analyst account configured, private routes return 503.

```powershell
.venv\Scripts\python.exe -m src.cli ui --db data/state/E008-20261219T144218Z.sqlite --db data/state/E004-20261219T141541Z.sqlite --db data/state/E009-20261219T144510Z.sqlite
```

Open `http://127.0.0.1:8000/workspace/overview`. Navigation covers Intelligence Overview, Live Blockchain
Monitor, Risk Alerts, Investigations, Sanctions Screening, Statistical Intelligence, Future AGI Evaluations,
Audit and Evidence, and Settings. There is no CSV upload requirement.

- The monitor view shows actual stored ingestion records and source/time, not a live polling animation.
- Risk Alerts can open a deterministic investigation from the selected source's locally recorded evidence.
  This action requires analyst authentication and a CSRF token, performs no network or inference calls,
  and reuses an existing case for the same signal. One investigation can run at a time in this process.
- Missing recorded evidence is unavailable, not evidence of absence. Cases may retain supported signal
  facts while dropping unverified transaction claims. Read verification failures and uncertainty before review.
- Investigations remain pending until a human explicitly approves escalation or dismisses them. Decision
  identity comes from authentication, not editable form text. No automatic freezing or reporting exists.
- Case details export a JSON bundle with the note, verification, memory and audit history. This route is protected.
- Local Future AGI reference-value, numerical-value and abstention checks appear in newly run case details.
  Earlier cases do not retroactively gain evaluations. E005/E006 runs appear in the evaluations workspace.
- `/demo` is a restricted public landing page; `/healthz` returns only service liveness. Neither exposes cases.

HTTP Basic is limited to loopback here. Remote use requires a separately authorized TLS deployment and
review of hosting, secret storage, distributed rate limiting, account lifecycle and session management.
The current request limit is 120 requests per peer per minute, including failed authentication; proxy headers
are not trusted. Decisions are audited in SQLite. Original historical cases have not been decided by this work.

## Reproduction

Create `.test-tmp` before running pytest. Use a new temporary subdirectory each run:

```powershell
New-Item -ItemType Directory -Force .test-tmp
.venv\Scripts\python.exe -m pytest --basetemp=.test-tmp/review-run -o cache_dir=.test-tmp/cache
.venv\Scripts\python.exe -m experiments.phase4_audit
.venv\Scripts\python.exe -m experiments.phase4_e006 --label human-reviewed-rerun
.venv\Scripts\python.exe -m experiments.e011_calibration
.venv\Scripts\python.exe -m experiments.e012_offline_workflow
.venv\Scripts\python.exe -m research.plotting.phase4
```

Use a label that accurately reflects review status; `human-reviewed-rerun` is appropriate only after review.
E006 frozen inputs must not be edited after scoring. Do not call the older E005 harness on E006: it does not
apply the conflicting-response and outage fixtures. E011 reuses 30 blocks from verified E002/E004/E009 artifacts.
E012 copies the original E008 database into memory; its replay case is exported to evidence files, not inserted
into the original database. Figures are generated from verified saved calibration JSON in PNG, SVG and PDF.

## Resource inventory and spending

| Resource | Verified session state | Use / next requirement |
|---|---|---|
| Local Windows CPU, existing venv | Available; used | Offline tests, evaluations, calibration and plotting |
| Codex / ChatGPT | Current authorized development session | Assistance disclosed in research record |
| Claude Code / VS Code | User-reported; not activated here | No usage or billing claim |
| Future AGI local SDK | Installed and executed | Local metrics; optional NLI model unavailable |
| Future AGI hosted service | No keys configured | Receipt remains unverified |
| Groq / Google AI Studio (Gemini) | No keys configured | Confirm current free-model availability, project permissions and disabled billing before E010 |
| Blockstream | Existing recorded data reused | No new data downloaded; no 200/500-block approval |
| GitHub / Vercel / other hosting | Not activated | No push, publishing or deployment authorized |
| Kaggle / Colab | User-reported; not activated | No compute allocation consumed |
| Tavily 51,000 / Firecrawl 10,000 credits | Historical user reports, unverified | No use; verify balance, expiry and project permissions first |
| Modal $300; Lor $200; Hugging Face $170 | Historical user reports, unverified | No activation; Halo restrictions apply |
| NVIDIA Brev $100; Baseten $101; Nebius $100 | Historical user reports, unverified | No activation; Halo restrictions apply |
| Mistral $100; Maritime $50; OpenRouter $15 | Historical user reports, unverified | No activation; Halo restrictions apply |

No sponsored balance, expiry or usage permission was inferred from the historical list. The user's offline
instruction means account verification and activation were deferred. Personal service expenditure: $0;
no paid services, top-ups, billing enrollment or cloud compute were activated.
