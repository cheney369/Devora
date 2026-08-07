# Changelog

## 1.0.0

- Replace the eight-command development chain with state-aware `Design → Build → Review` and a single `$devora` entry point.
- Add `frontend`, `backend`, and `full-stack` development roles selected during initialization.
- Accept free-form requirement text, files, directories, designs, images, links, and project evidence without a formal completeness gate.
- Replace numbered `specs/` with readable `.devora/changes/<name>/` workspaces unrelated to Git branches.
- Consolidate workflow artifacts into design, tasks, summary, review, and a self-contained handoff package.
- Add frontend-first proposed contracts and implemented producer handoffs for cross-repository AI collaboration.
- Add flat company/project/personal Rules, namespaced Skills, and personal preference discovery with inactive inferred candidates.
- Remove the legacy Specify, Clarify, Plan, Tasks, Analyze, Resolve, and Implement public workflows and old artifact chain.

## 0.4.0

- Make project-local Python workflow scripts the default backend while retaining Bash compatibility.
- Add script invocation placeholders so agent commands no longer hard-code a backend path.
- Add separate core and integration manifests with safe upgrade, stale-file cleanup, and modified-file preservation.
- Add `devora integration list`, `upgrade`, `use`, and `uninstall` lifecycle commands.
- Add native OpenCode and Cursor command integrations.
- Harden frontmatter parsing, YAML string generation, manifest path validation, and corrupt-state errors.
- Test Python/Bash output compatibility, integration switching, manifest security, and Unicode/space paths.
- Expand CI to Python 3.11 and 3.14 on Ubuntu, macOS, and Windows.
- Add a clean-environment wheel installation and workflow smoke test.
- Add complete English and Simplified Chinese README documentation, language switching, and a shared project banner.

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
