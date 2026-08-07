# Devora v1 Product Requirements

## Objective

Rebuild Devora as a simple, developer-led AI delivery workflow for teams whose product and design inputs remain heterogeneous. Users should not memorize an internal workflow or reformat existing requirement material before AI-assisted development can begin.

## In scope

### Three-stage Core

- Expose `Design → Build → Review`.
- Provide one state-aware `$devora` entry point plus direct stage entry points.
- Keep clarification, consistency analysis, and automatic repair internal to Design.
- Ask the user only when a material product choice cannot be inferred safely.
- Preserve independent Review and explicit human approval.

### Flexible requirement input

- Accept free-form text, files, directories, images, designs, links, tickets, API material, and code paths.
- Recursively discover relevant files in supplied directories while ignoring obvious dependency, build, cache, source-control, and temporary content.
- Do not impose a requirement schema, mandatory document set, or formal completeness gate.
- Prefer supplied evidence, real project behavior, company/project rules, and reasonable recorded assumptions before asking questions.
- Report inaccessible or unsupported sources honestly.

### Development roles

- Require one initialization role: `frontend`, `backend`, or `full-stack`.
- Let roles add stage-specific concerns without duplicating or weakening Core.
- Do not introduce project type as a separate user choice.

### Change display

- Store each development change under `.devora/changes/<readable-name>/`.
- Treat the directory as a visible project record, not a Git branch abstraction.
- Store only the active change pointer and stage state in `.devora/change.json`.

### Artifacts

- `design.md`: input sources, project evidence, behavior, assumptions, technical design, validation, and internal review.
- `tasks.md`: dependency-aware implementation and validation state.
- `summary.md`: concise stage status and next action.
- `handoff/`: self-contained producer/consumer delivery package.
- `review.md`: independent findings, validation, handoff quality, and human decision.

### Cross-repository handoff

- Generate `handoff.md`, `manifest.json`, and optional `contracts/` assets during Build.
- Make the package usable by another AI without producer-repository access.
- Support frontend-first `PROPOSED` mock contracts and delivered `IMPLEMENTED` capabilities.
- Leave transport to existing company tools; do not build a central collaboration service.

### Lightweight customization

- Company: `~/.config/devora/company/{rules,skills}`.
- Project: `.devora/custom/{rules,skills}`.
- Personal: `~/.config/devora/personal/{preferences.md,rules,skills}`.
- Load flat Markdown Rules without a required schema.
- Discover Skills as `<name>/SKILL.md` with `company:`, `project:`, and `personal:` namespaces.
- Apply precedence `Core > Company > Project > Personal`.
- Allow explicit durable preferences; keep inferred preferences inactive until confirmed.

## Out of scope

- Acceptance/QA Core and functional acceptance execution.
- QA, architect, reviewer, or DevOps initialization roles.
- Git branch, commit, pull-request, or merge management.
- Compatibility or migration from pre-v1 commands, `specs/`, state, and artifacts.
- Fixed requirement templates or product-side workflow adoption.
- Rule subdirectories, custom artifact templates, or a separate documents category.
- Central cross-repository synchronization, collaboration server, or Skill marketplace.

## Acceptance criteria

1. Initialization accepts exactly the three built-in development roles.
2. All supported Agent integrations install `$devora`/`/devora` plus Design, Build, and Review commands.
3. A new change creates a readable `.devora/changes/<name>/` workspace without Git operations.
4. Stage state prevents Build before completed Design and Review before completed Build.
5. Design guidance accepts free-form and directory-based inputs without a required-field gate.
6. Role guidance materially differentiates frontend, backend, and full-stack work.
7. Build initializes a self-contained handoff and contract directory.
8. Review cannot become approved without an explicit approval result.
9. Company, project, and personal customization paths resolve deterministically with documented precedence.
10. Installed Codex Skills validate as well-formed Skills.
11. Tests, formatting, lint, Bash syntax, wheel build, and clean-environment wheel smoke validation pass.
