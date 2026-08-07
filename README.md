# Devora

[English](README.md) | [简体中文](README.zh-CN.md)

![Devora](docs/assets/devora-banner.png)

**A project-aware AI development workflow for coding agents.**

Devora turns free-form requirements into designed, implemented, reviewed, and handoff-ready changes. The connected coding agent does the engineering work; Devora provides the workflow, role guidance, state, and delivery artifacts.

## Quick start

```bash
uv tool install devora-cli
cd /path/to/project
devora init . --role frontend
```

Then ask your coding agent:

```text
$devora

Build order cancellation. Requirement files are in
./requirements/order-cancel/ and the UI design is at https://figma.com/...
```

`$devora` automatically starts or continues the right stage:

```text
Design → Build → Review → Human approval
```

Direct entry points are also available: `$devora-design`, `$devora-build`, and `$devora-review`.

## Requirements can stay flexible

Input may include text, folders, documents, PDFs, screenshots, UI designs, API material, tickets, links, and code paths. Devora does not impose a requirements template or completeness form.

The agent reads relevant material, inspects the real project, follows effective rules, and fills reasonable gaps. It asks only when a product-significant decision cannot be inferred safely.

## Development roles

Choose one role during initialization:

| Role | Focus |
|---|---|
| `frontend` | Product/UI sources, components, states, API or mock needs, browser and visual validation |
| `backend` | Business rules, contracts, data, authorization, transactions, compatibility and integration validation |
| `full-stack` | Frontend, backend, producer/consumer contracts and end-to-end behavior |

```bash
devora init . --integration codex --role backend
devora role use full-stack .
```

## Change workspace

Each request gets a readable project-local folder. It is a delivery record, not a Git branch.

```text
.devora/changes/order-cancel/
├── design.md
├── tasks.md
├── summary.md
├── review.md
└── handoff/
    ├── handoff.md
    ├── manifest.json
    └── contracts/
```

The handoff package is designed for another AI or developer to consume without access to the producer repository.

## Customization

```text
~/.config/devora/company/{rules,skills}
<project>/.devora/custom/{rules,skills}
~/.config/devora/personal/{preferences.md,rules,skills}
```

Rules are flat Markdown files. Skills use `<name>/SKILL.md`. Precedence is `Core > Company > Project > Personal`; inferred personal preferences remain inactive until confirmed.

## Supported agents

| Integration | Flag | Entry point |
|---|---|---|
| Codex | `codex` | `$devora` |
| Claude Code | `claude` | `/devora` |
| OpenCode | `opencode` | `/devora` |
| Cursor | `cursor` | `/devora` |
| Generic Markdown | `generic` | `/devora` |

## Development

```bash
uv sync --extra test
uv run pytest
uvx ruff format --check src tests scripts/python scripts/ci
uvx ruff check src tests scripts/python scripts/ci
```

See the [product requirements](docs/v1-product-requirements.md), [architecture](docs/architecture.md), and [changelog](CHANGELOG.md).

Apache-2.0 licensed.
