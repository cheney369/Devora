---
description: Design a change from free-form requirements, folders, documents, designs, links, and real project evidence; use when starting or revising a Devora change before implementation.
---

# Devora Design

## User input

```text
$ARGUMENTS
```

1. Run `__DEVORA_SCRIPT_CONTEXT__ --json`; read the returned role file, company rules, project rules, personal preferences, and personal rules in precedence order. Core delivery gates and higher-precedence rules cannot be weakened.
2. Determine a concise lowercase kebab-case change name from the request. Run `__DEVORA_SCRIPT_WORKFLOW__ setup design --short-name <name> --json`. If a change is already active, omit `--short-name` and continue it.
3. Treat input as free-form. It may be a sentence, pasted detail, files, directories, images, tickets, designs, or links. Do not require a template or completeness checklist.
4. When the user supplies directories, recursively inventory relevant files. Ignore source-control metadata, dependency/build/cache directories, and obvious temporary files. Use the connected Agent's available document, image, design, browser, and repository tools to read useful sources; report inaccessible items rather than pretending to read them.
5. Inspect the real project for relevant behavior, conventions, reusable code, affected areas, and validation commands. Use supplied material when available; fill reasonable gaps from project evidence and role guidance.
6. Ask the user only when an unresolved choice materially changes product behavior and cannot be inferred safely. Otherwise record material assumptions and proceed.
7. Write `design.md` and `tasks.md`. Keep evidence, inference, scope, technical design, development validation, dependencies, and internal consistency clear. Do not create business code.
8. Update `summary.md`. If Design is implementable, run `__DEVORA_SCRIPT_WORKFLOW__ complete design --json`; otherwise leave it in progress or record the exact blocker.
9. If the user explicitly states a durable personal preference, update the confirmed section of their personal `preferences.md` when writable, creating it from the returned `preferences_template` when absent. Repeated inferred preferences may be recorded only as inactive candidates with evidence; never activate an inferred preference silently.

Return the outcome first: change name, sources used, proposed behavior, important assumptions, affected areas, validation plan, and whether Build can begin.
