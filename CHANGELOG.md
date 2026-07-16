# Changelog

## 0.3.0

- Accept multi-source requirement packages and create traceable `intake.md` records.
- Add per-project artifact language configuration with per-feature language locking.
- Add a continuously refreshed, human-oriented `summary.md` control surface.
- Generate first-class `test-cases.md` during technical planning.
- Track implementation and validation independently before a task can be completed.
- Add the `review` production gate with independent validation, AI code review, and explicit human PR approval.
- Separate artifact readiness, execution-environment confidence, and delivery readiness.
- Treat active long-running downloads and builds as in progress rather than external blockers.

## 0.2.0

- Persist consistency findings in each feature's `analysis.md`.
- Add the `resolve` workflow for automatic engineering repairs and structured user decisions.
- Block implementation when an existing analysis report is not ready.
- Use `$devora-*` as the explicit Codex Skill invocation form.
- Add Codex UI metadata for installed repository Skills.
- Preserve existing project context, constitution content, and feature artifacts during forced workflow refreshes.

## 0.1.0

- Add the initial CLI installer and project-aware development workflow.
- Support Codex, Claude Code, and generic Markdown integrations.
