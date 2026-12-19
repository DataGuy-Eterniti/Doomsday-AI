# Human authorship and AI-assistance disclosure

DOOMSDAYAI is authored by **Eterniti Squad**. The team set the product vision, problem framing, scope, constraints
(including the $0 budget, read-only connectors, no fabrication and Benford's caveat), and the phase plan.
The team owns all decisions and reviews all outputs before submission.

## AI assistance log

| Date | Tool | Scope of assistance | Human direction and review |
|---|---|---|---|
| 2026-12-19 | Claude Code (Anthropic, model Claude Opus 5.5) in the VS Code workspace | Phase 1 implementation: workspace inspection; the bounded Esplora connector; the raw block parser and verification; the Benford library and applicability gate; provenance utilities; the test suite; experiments E001–E003; figures; and drafts of CLAUDE.md, README, architecture and research docs | The team wrote the Phase 1 brief (objectives, constraints, required deliverables). It had previously installed and validated agent-learning-kit 0.3.8, including the 1.0 / 0.0 exact-match check. **Pending:** team review of code, results and wording before any commit or submission |

## Principles

- AI-generated code is tested (189 offline tests and 2 live tests in Phase 1). Results come only from executed,
  checksummed runs.
- No AI-generated numbers appear without an artefact that supports them.
- Future AI-assisted sessions append to this table.
