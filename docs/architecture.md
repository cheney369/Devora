# Devora Architecture

## Product Definition

Devora is a CLI-installed development workflow for coding agents. It encodes when an agent should read project context, which artifacts each stage must produce, and which prior artifacts later stages must inherit.

Devora is deliberately not:

- a code indexer or search engine;
- an AST analysis service;
- a vector database or RAG runtime;
- a coding-agent runtime;
- a multi-agent orchestration platform.

Those capabilities belong to the connected coding agent and its tools.

## Runtime Model

```text
devora init
    |
    +-- installs shared files under .devora/
    +-- installs integration-specific agent commands
    +-- initializes the project constitution
    +-- records separate core and integration ownership manifests

coding agent invokes an installed command
    |
    +-- reads command instructions
    +-- reads required prior artifacts
    +-- inspects the real project when instructed
    +-- writes the next artifact or implements code
```

The Python CLI runs during installation, upgrades, and integration lifecycle
operations. Project-local Python scripts provide deterministic feature-path and
artifact setup. The workflow reasoning itself runs inside the connected agent.

## Workflow

```text
project-context (optional)
    -> constitution
    -> specify [includes internal impact analysis]
    -> clarify (optional)
    -> plan
    -> tasks
    -> analyze [persists routed findings]
    -> resolve [when NOT_READY]
    -> implement
    -> review [independent gates and human PR approval]
```

`project-context` creates a durable workspace snapshot only when the user invokes it. `specify` never requires that snapshot: it always instructs the agent to verify request-relevant facts against current code before defining requirements.

Impact analysis is internal to `specify`. Its durable conclusions are captured in the existing-system, scope, impact, inference, and unknown sections of `spec.md`; Devora does not create a separate feature-impact artifact.

The later consistency analysis is different: `analyze` persists `analysis.md` but does not modify business code or authoritative feature artifacts. `resolve` consumes that report, automatically repairs engineering inconsistencies, batches true product decisions for the user, updates every affected artifact, and re-checks readiness.

## Human Control Plane

Devora separates detailed agent execution artifacts from a continuously refreshed `summary.md`. People approve product intent after specification and delivery risk before PR; they are not expected to edit machine-oriented plans or task lists.

The pre-PR `review` stage independently inspects the implementation diff, rechecks required validation, produces a focused `review.md`, and records explicit human approval. Devora does not create or merge a PR unless the connected coding agent is separately asked to do so.

## Requirement Intake and Language

`specify` may consume documents, images, product designs, tickets, links, APIs, and conversation input through the connected agent's capabilities. `intake.md` records accessible and inaccessible sources, stable source IDs, conflicts, gaps, and traceability into requirements.

Artifact language is configured as `auto`, `zh-CN`, or `en`. Each feature locks one language while preserving code identifiers, API names, exact contract strings, and source terminology.

## Agent Integrations

Devora adapts only the command-discovery layer:

| Integration | Format | Project location |
|-------------|--------|------------------|
| Codex | Agent Skills | `.agents/skills/devora-*/SKILL.md` |
| Claude Code | Agent Skills | `.claude/skills/devora-*/SKILL.md` |
| OpenCode | Custom commands | `.opencode/commands/devora-*.md` |
| Cursor | Custom commands | `.cursor/commands/devora-*.md` |
| Generic | Markdown commands | `.devora/commands/devora.*.md` |

All integrations receive the same workflow body and project-local script
backend. Switching integrations does not recreate or discard shared memory or
feature artifacts.

## Task and Readiness State

A task has independent implementation and validation states. Its checkbox becomes complete only when implementation is done or not applicable, validation passed, and all dependencies are complete. Long-running operations with active progress remain in progress; only concrete failures or required external actions become blockers.

Devora distinguishes:

- artifact readiness: specifications, plans, tests, and tasks are consistent enough to implement;
- execution environment: required commands and services are verified, partial, or unknown;
- delivery readiness: implementation, validation, review, and human approval are complete.

## Finding Ownership

| Resolution kind | Owner | Behavior |
|-----------------|-------|----------|
| `AUTO_FIX` | Coding Agent | Repair workflow artifacts without asking the user |
| `USER_DECISION` | User chooses; Agent writes | Ask plain-language options and synchronize all affected artifacts |
| `EXTERNAL_BLOCKED` | Named external owner | State the exact permission, credential, or infrastructure action |
| `ACCEPTED_RISK` | User explicitly accepts | Record impact, reason, mitigation, and follow-up |

Users are never asked to edit Devora documents directly.

## Source Layout

```text
src/devora_cli/
├── cli.py             # Typer commands
├── installer.py       # safe, conflict-aware installation
├── integrations.py    # agent-specific command locations and invocation names
└── assets.py          # source-checkout and wheel asset resolution

templates/
├── commands/          # instructions executed by coding agents
└── *-template.md      # project and feature artifacts

scripts/python/        # default cross-platform path/state setup
scripts/bash/          # compatibility backend
scripts/ci/            # built-wheel smoke validation
tests/                 # CLI, installer, safety, and workflow-chain tests
```

## Responsibility Boundary

| Responsibility | Devora | Coding Agent |
|----------------|--------|--------------|
| Install workflow commands | Yes | No |
| Locate the active feature | Yes | Uses result |
| Check artifact prerequisites | Yes | Uses result |
| Search and read source code | No | Yes |
| Understand architecture | No | Yes |
| Analyze feature impact | Defines process | Performs analysis |
| Generate workflow artifacts | Provides templates | Writes content |
| Implement and validate code | Defines gates | Performs work |

## Installation Safety

- All destinations must remain inside the target project.
- Installation refuses symlinked destination paths.
- Managed files that still match their recorded hashes upgrade automatically.
- Obsolete, unmodified managed files are removed during upgrade.
- Modified managed files are preserved unless `--force` is explicit.
- The project constitution is created once and is never overwritten by later initialization.
- Core files and integration files have separate hash manifests.
- Manifest entries reject absolute paths, parent traversal, backslashes, invalid
  hashes, and symlinked destinations before file mutation.
