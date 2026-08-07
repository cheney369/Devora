---
description: Implement the active Devora change from its design and tasks, validate it, and produce a self-contained frontend, backend, or full-stack handoff package.
---

# Devora Build

## User input

```text
$ARGUMENTS
```

1. Run `__DEVORA_SCRIPT_CONTEXT__ --json` and load the effective role, rules, preferences, and relevant explicitly requested custom skills.
2. Run `__DEVORA_SCRIPT_WORKFLOW__ setup build --json`. Read the returned `design.md`, `tasks.md`, `summary.md`, role file, and real current project files.
3. Preflight necessary commands, services, credentials, data, browsers, containers, and downloads. A missing optional input is not itself a blocker; use project evidence and reasonable assumptions where safe.
4. Execute tasks in dependency order. Inspect each target before editing and keep scope grounded in the design and real code.
5. Track implementation and validation separately. Mark a task complete only when its implementation exists, validation passes, and dependencies are complete.
6. Run the role-appropriate project validation. Treat active long-running work as in progress, not blocked; record concrete failures and owners.
7. Complete `handoff/handoff.md` and `handoff/manifest.json`. Make the package understandable to a consumer AI without repository access. Put contracts, schemas, mocks, and examples under `handoff/contracts/` when useful. Frontend-first mock contracts use `PROPOSED`; delivered backend contracts and completed UI behavior use `IMPLEMENTED`.
8. Refresh `summary.md`. When every required task and declared validation is complete, run `__DEVORA_SCRIPT_WORKFLOW__ complete build --json`; otherwise leave Build in progress with one exact resume action.
9. Preserve explicit durable user preferences in personal `preferences.md` when writable, creating it from `preferences_template` when absent; record inferred patterns only as inactive candidates and never let them override project or company rules.

Return completed and remaining work, files changed, validation evidence, handoff status, deviations, risks, and the next action.
