# Devora v1 Architecture

## Product boundary

Devora is a CLI-installed development workflow for coding agents. It installs deterministic project state scripts, role guidance, artifact skeletons, and agent-native commands. The connected agent reads requirements and real code, makes engineering decisions, implements changes, and runs validation.

Devora is not a model runtime, code index, vector database, AST service, Git branch manager, QA acceptance system, or multi-agent orchestrator.

## Runtime model

```text
devora init --role <frontend|backend|full-stack>
        ↓
install Core + roles + scripts + Agent commands
        ↓
$devora reads deterministic state
        ↓
Design → Build → Review
```

Users may enter a specific stage, but `$devora` is the normal state-aware entry point.

## Core and role composition

The effective protocol is:

```text
Core stage
+ active role guidance
+ company rules
+ project rules
+ personal preferences and rules
+ explicitly selected custom skills
```

Core owns stage ordering, artifact paths, task completion semantics, independent review, and explicit human approval. Roles add relevant engineering concerns but cannot weaken Core.

## Stages

### Design

Design accepts free-form text, files, directories, images, designs, links, tickets, and code paths. The agent inventories relevant sources, inspects the real project, fills reasonable gaps, records material assumptions, and asks only when a product-significant decision cannot be inferred safely.

Design writes `design.md`, `tasks.md`, and `summary.md`. Former clarification, consistency analysis, and repair behavior are internal reasoning, not user-visible stages or formal input gates.

### Build

Build preflights the execution environment, implements dependency-aware tasks, tracks implementation and validation separately, executes role-appropriate checks, and writes a self-contained handoff package.

### Review

Review independently inspects the implementation and handoff, reruns material validation, records prioritized findings, and stops at an explicit human approval gate.

## Change state

```text
.devora/
├── change.json
├── changes/
│   └── <readable-change-name>/
│       ├── design.md
│       ├── tasks.md
│       ├── summary.md
│       ├── review.md
│       └── handoff/
│           ├── handoff.md
│           ├── manifest.json
│           └── contracts/
├── custom/
│   ├── rules/
│   └── skills/
├── roles/
├── scripts/
└── templates/
```

Change folders are a readable project display and workflow record. They have no Git branch semantics. `.devora/change.json` points to the active change and records Design, Build, and Review state.

## Handoff

The handoff package is the cross-repository collaboration boundary. It describes the delivered or proposed capability, producer role, revision, consumer contract, integration/verification steps, evidence, assumptions, and limitations. Optional machine-readable contracts, schemas, examples, and mocks live under `contracts/`.

Frontend-first mock contracts use `PROPOSED`; delivered backend contracts and completed behavior use `IMPLEMENTED`. Transport is deliberately external to Devora: teams may use document systems, API platforms, Git, tickets, or attachments.

## Customization

```text
Company: ~/.config/devora/company/{rules,skills}
Project: <project>/.devora/custom/{rules,skills}
Personal: ~/.config/devora/personal/{preferences.md,rules,skills}
```

Rules are flat Markdown files with no required schema. Skills use `<name>/SKILL.md` and receive source namespaces. Precedence is `Core > Company > Project > Personal`; lower layers may add guidance but cannot weaken higher-precedence constraints.

Explicit durable preferences may be active. AI-inferred patterns remain inactive candidates until confirmed.

## Installation safety

- Managed destinations must remain inside the project.
- Symlinked managed paths are rejected.
- Manifests use SHA-256 ownership tracking.
- Modified managed files are preserved unless `--force` is explicit.
- Core and Agent integration ownership remain separate.
- Switching integrations does not delete change artifacts or custom content.
