# Human authorship and AI-assistance disclosure

DOOMSDAYAI is authored by **Eterniti Squad**. The team set the product vision, problem framing, scope, constraints
(including the $0 budget, read-only connectors, no fabrication and Benford's caveat), and the phase plan.
The team owns all decisions and reviews all outputs before submission.

## AI assistance log

| Date | Tool | Scope of assistance | Human direction and review |
|---|---|---|---|
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 1 implementation: workspace inspection; the bounded Esplora connector; the raw block parser and verification; the Benford library and applicability gate; provenance utilities; the test suite; experiments E001–E003; figures; and drafts of CLAUDE.md, README, architecture and research docs | The team wrote the Phase 1 brief (objectives, constraints, required deliverables). It had previously installed and validated agent-learning-kit 0.3.8, including the 1.0 / 0.0 exact-match check. **Pending:** team review of code, results and wording before any commit or submission |
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 2: Phase 1 commit audit (local commit `8be1d9d` made after explicit team approval; not pushed); `.gitattributes` CRLF fix; BitcoinHeist metadata check (download deferred by the team); model-provider abstraction; block monitor and SQLite state; empirical signals; investigation agent, tools and case memory; deterministic claim verifier; case store with audit log; tracing wrapper; CLI; E004 and E005; drafts of Phase 2 docs and the checkpoint | The team wrote the revised Phase 2 brief (business framing, steps A–H, judging criteria, constraints) and decided on the commit and dataset deferral. **Pending:** team review of code, results and wording; the analyst decision on the pending E004 demonstration case is left to a human |
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 3: local Phase 2 commit `09d2548` (approved by the team; not pushed); OFAC SDN acquisition and XBT extract (E007); address derivation; sanctions screening signal, tools and verifier refs; real sanctions case (E008); backfill pilot (E009); LLM planner fallback and planner log; live-planner experiment script (E010, not yet run, no key); `verify-tracing`; analyst UI; held-out eval template (E006: instructions only, scenarios deliberately left to a human); docs, the Phase 3 checkpoint and the handoff | The team wrote the Phase 3 brief (steps A–F, constraints including no sponsored credits and asking before downloads over 50 MB). **Pending:** team review; LLM key; FI keys; human-written E006 scenarios; analyst decisions on pending cases; approval for the full backfill |

## Principles

- AI-generated code is tested (189 offline tests and 2 live tests in Phase 1; 303 offline and 2 live after Phase 2; 330 offline and 2 live after Phase 3). Results come only from executed,
  checksummed runs.
- No AI-generated numbers appear without an artefact that supports them.
- Future AI-assisted sessions append to this table.
# Phase 4 disclosure — 2026-12-20

Codex implemented the offline Phase 4 increment, tests, documentation and figures. It drafted ten E006
scenarios and expected outcomes under the user's new authorization, froze them before evaluation, and ran
them provisionally with human review pending. The same assistant then fixed an observed stale-data miss:
these are author-coupled challenge/regression results, not independent evidence of generalisation.
Codex also compared fixed anomaly alternatives on previously collected data and did not select production
thresholds. No live LLM inference, hosted trace receipt, original analyst decision, commit or deployment occurred.

# Phase 5 disclosure: 2026-12-23

An AI coding tool (Claude Code) was used under the user's direction for:
- the free-tier NVIDIA provider integration;
- the split investigator design, where the LLM plans and writes the narrative and claims are compiled from tool evidence;
- the narrative-number verifier check;
- the tolerant reply parser;
- the case-page evidence graph and investigation trace.

The user chose the design direction (option 1), supplied the API key through `.env`, wrote and ran the Kaggle E013
notebook, and owns all commits. Live E010 results come from executed, checksummed runs, including the failures.
The evidence graph only displays verifier-checked references. It adds no new findings.

Phase 7 (2026-12-23), under the user's direction: the same AI coding tool wrote the evidence-aware assertion
checker (`src/agents/assertions.py`) and its tests, the E014 regression set and experiment, and the README rewrite,
and took the README screenshots of real recorded cases. The E014 set was written by the tool that wrote the checker,
so it is author-coupled and not an independent evaluation.

UI restyle (2026-12-24), under the user's direction: the user supplied two style references (used only as a colour and
type guide, not copied) and asked for a warm, editorial look. The same AI coding tool rewrote the console theme, the
investigation queue, the case page and the evaluations page. It also added a render-time re-check that runs the current
assertion checker on older case notes and shows any statement it flags. That check found one speculative sentence
("pattern matches known CYBER2 program usage ...") in a live case verified before E014, and the case page now shows
it. The README screenshots were retaken from the same recorded cases.

E015 reliability work (2026-12-24), under the user's direction: the same AI coding tool analysed the E015 traces and
wrote the failure classifier (`src/agents/outcomes.py`), E017 and the E018 runner. It also wrote the provider, planner,
tool-guard, fallback and decision-policy fixes and their regression tests, and drafted the E018 protocol and its
acceptance criteria. The E018 protocol was frozen before any new inference. No live inference was run in this step.

E019 preparation (2026-12-24), under the user's direction: the same AI coding tool:
- wrote the full E018 report against E015;
- wrote outcome definition v2 and the targeted revision mechanism (`src/agents/revision.py`);
- wrote the offline revision and timeout analyses, the E019 runner and their regression tests;
- drafted and froze the E019 protocol, its acceptance criteria and its decision rule.
The tool also chose the permitted revision wording. No live inference or network access was used in this step. The
user approved the E018 live run that produced the analysed data and must approve any E019 run.

Product refinement and judge readiness (2026-12-24), under the user's direction: the user supplied the DOOMSDAY AI
shield logo and the brand colours (Obsidian #10251F, Forest #164E3D, Emerald #4DAE88, Ivory #F7F6F0). The same AI coding
tool redrew the logo as SVG (`src/ui/static/brand/`) and rewrote the workspace shell: grouped sidebar navigation,
top bar with search, mobile drawer, legacy-route redirects, the four-question Overview and the Verifier corrections
panel on case pages. It also wrote the E020 Future AGI integration script (prepared offline; no hosted request was
sent), the judge walkthrough, the public-demo design and their tests, and retook the README screenshots from recorded
cases. The user owns all commits. Partner organisations are acknowledged in the footer without implying endorsement.

E020 hosted run and follow-up (2026-12-24), under the user's direction: the user confirmed the Future AGI workspace
allowance and authorized one trace and two hosted evaluations. The same AI coding tool ran E020, recorded the
results as returned (including the hosted evaluator's disagreement with the deterministic verifier), added the hosted
results to the AI Evaluations page, and wrote the static demo exporter (`src/ui/export_static.py`) and its tests. It
also wrote the Future AGI capability assessment and the E021–E024 designs (`docs/futureagi_plan.md`), using an
automated reader of the official documentation and pricing pages. Confirmation in the Future AGI UI, credit readings
and approval of any further hosted run are the user's.

E021-E024 work (2026-12-24), under the user's direction: the user authorized the E021 hosted pair and one E024 run.
The same AI coding tool wrote the screening-assertion rules, the screening-claim compiler branch, the E021 analysis
and hosted runner (results recorded as returned, including the negative hosted result), the dual-verification module
and case-page labels, the E024 runner (whose first run was interrupted with unknown usage), the static-export banner
and link check, and the E022/E023 preparation scripts, including the simulated E023 injection payloads. The E022
human reference labels must be written by a person. Decisions on re-running E024 and on running E022/E023 are the
user's.

Final validation work (2026-12-24), under the user's direction. The user approved the commits and push for the E021-E024
batch; the AI coding tool split them into logical commits in the user's name and pushed them after the test and
credential checks. The same tool:

- investigated the E003 manifest failures and added the manifest audit command;
- reconstructed the interrupted E024 attempt from the session transcript and file timestamps;
- wrote the budget ledger and the interruption-safe runner;
- wrote the E022 labelling page and analysis, and the E023 analysis, including the exploratory SDK-scanner comparison;
- added the export validator;
- compared free hosting options using an automated reader of the providers' documentation;
- wrote `docs/submission.md`, `docs/deployment.md` and `docs/e024_recovery.md`.

The E022 human labels, the E024 reconciliation and rerun, any hosted run, and deployment are the user's decisions.

### Final competition readiness (2026-12-24)

The AI coding tool did the following:

- wrote the Future AGI dashboard checklist (`docs/dashboard_checklist.md`);
- added offline `preflight` modes, latency and usage summaries, and Wilson intervals to E022 and E023;
- wrote the detection-comparison figure script;
- extended the export check with an approved-file hash list and a personal-data scan;
- built `demo-site/`;
- wrote the manual-only GitHub Pages workflow;
- rewrote `docs/submission.md` around the "Detect. Investigate. Verify." workflow;
- removed personal names from project documents and from the E024 runner's authorization label.

Recorded evidence files keep their original approver fields. No labels, hosted runs, commits, pushes or
deployments were made by the AI tool in this step.

### Deployment and final experimental validation (2026-12-24)

With the owner's approval, the AI coding tool did the following:

- committed and pushed the validated batch in the owner's name;
- enabled GitHub Pages and ran the publish workflow. The first run failed on outdated action versions; they were
  updated and the second run succeeded;
- verified the public site;
- recorded the new E024 authorization;
- ran E024 attempt 2 and the E023 hosted benchmark;
- found and fixed the H2 criteria fault;
- added confusion matrices to the figures;
- rebuilt the demo with the E024 case;
- updated the README, the submission document and the logs.

E022 human labels were not created, and the AI tool did not substitute AI-generated labels for them.

## Interactive product and final UX upgrade (2026-12-24)

The AI coding tool did the following:

- reworked the sidebar brand and footer;
- built the "Start investigation" picker and the replay pages from stored case records;
- diagnosed the E024 narrative failure;
- implemented evidence-bound narratives (E025 offline analysis and the live-run protocol);
- built a runtime injection guard and a bounded live mode, both off by default and tested offline;
- prepared the deployment files and the hosting comparison;
- rebuilt `demo-site/` locally.

No commit, push, deployment, hosted evaluation or live inference was made. Human review of these changes is
pending.

## Financial intelligence UX refinement (2026-12-24)

The AI coding tool added display-only, accessible case titles (`src/ui/terminology.py`) and a standard
investigation card with separate evidence, narrative and analyst-review statuses. Original identifiers stay
available under "Evidence details". It also rebuilt `demo-site/` locally and hardened the Pages workflow against
stale artifacts. The detection engine, verifier thresholds and stored results are unchanged. Nothing was committed
or deployed.

## Phase 7: final agent validation and runtime integration (2026-12-25)

An AI coding assistant (Claude Code) did the following under the team's direction:
- drafted the E025 live runner and its offline rehearsal test;
- wired the injection guard into the planner as a traced guardrail;
- wrote `build_guard`, the replay withholding, E026 (including its 12 simulated injection texts, labelled
  simulated), E027 and its business-value write-up, and the E022 completion instructions.

The AI wrote no E022 labels. No hosted, LLM or blockchain requests were made in this phase. Commits and runs that need approval are left to the team.

## Phase 8: final live validation (2026-12-25)

An AI coding assistant (Claude Code) did the following under the team's direction:
- ran the approved E025 and E026 runs through the existing runners, within the recorded budgets;
- fixed three defects in the E026 hosted arm before it ran, with offline tests;
- wrote the Phase 8 figure script;
- added the E025 case to the curated replay, and made the planner label show a narrative fallback explicitly;
- drafted these documentation updates.

The approvals, the free-tier decision and the commits are the team's. The AI wrote no E022 labels, and no GitHub Pages
deployment was made.

## Withdrawal check (2026-12-25)

An AI assistant (Claude) wrote the first version of `src/withdrawal/`, its interface, tests, monitoring files (`ops/`),
CI workflow and documentation under the team's direction. It was tested offline on synthetic data only. No live
blockchain, model or Future AGI requests were made while writing it.
