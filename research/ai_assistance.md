# Human authorship and AI-assistance disclosure

DOOMSDAYAI is authored by **Eterniti Squad**. The team set the product vision, problem framing, scope, constraints
(including the $0 budget, read-only connectors, no fabrication and Benford's caveat), and the phase plan.
The team owns all decisions and reviews all outputs before submission.

## AI assistance log

| Date | Tool | Scope of assistance | Human direction and review |
|---|---|---|---|
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 1 implementation: workspace inspection; the bounded Esplora connector; the raw block parser and verification; the Benford library and applicability gate; provenance utilities; the test suite; experiments E001–E003; figures; and drafts of CLAUDE.md, README, architecture and research docs | The team wrote the Phase 1 brief (objectives, constraints, required deliverables). It had previously installed and validated agent-learning-kit 0.3.8, including the 1.0 / 0.0 exact-match check. **Pending:** team review of code, results and wording before any commit or submission |
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 2: Phase 1 commit audit (local commit `8be1d9d` made after explicit team approval; not pushed); `.gitattributes` CRLF fix; BitcoinHeist metadata check (download deferred by the team); model-provider abstraction; block monitor and SQLite state; empirical signals; investigation agent, tools and case memory; deterministic claim verifier; case store with audit log; tracing wrapper; CLI; E004 and E005; drafts of Phase 2 docs and the checkpoint | The team wrote the revised Phase 2 brief (business framing, steps A–H, judging criteria, constraints) and decided on the commit and dataset deferral. **Pending:** team review of code, results and wording; the analyst decision on the pending E004 demonstration case is left to a human |

## Principles

- AI-generated code is tested (189 offline tests and 2 live tests in Phase 1; 303 offline and 2 live after Phase 2). Results come only from executed,
  checksummed runs.
- No AI-generated numbers appear without an artefact that supports them.
- Future AI-assisted sessions append to this table.
