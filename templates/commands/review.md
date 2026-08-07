---
description: Independently review an implemented Devora change, rerun material validation, assess handoff quality, and prepare an explicit human approval gate.
---

# Devora Review

## User input

```text
$ARGUMENTS
```

1. Run `__DEVORA_SCRIPT_CONTEXT__ --json` and load the effective role and rules.
2. Run `__DEVORA_SCRIPT_WORKFLOW__ setup review --json`. Read `design.md`, `tasks.md`, `summary.md`, `handoff/`, and the real implementation diff/current files.
3. Review independently: do not trust Build conclusions without evidence. Check behavior against the design, material assumptions, role concerns, regression risk, and task completeness.
4. Rerun the smallest sufficient set of material validations. Record exact commands or observable checks and results.
5. Verify the handoff is self-contained, status and revision are accurate, contracts/examples match the implementation, and known limitations are explicit.
6. Write `review.md` with prioritized findings and evidence. Use `CHANGES_REQUIRED` for actionable defects, `BLOCKED` for a concrete external dependency, or `AWAITING_HUMAN` when technical review passes.
7. Update `summary.md`. Run `__DEVORA_SCRIPT_WORKFLOW__ complete review --result awaiting_human --json` after technical review passes. Use `--result approved` only after the user explicitly approves the current reviewed change; never infer approval.
8. Preserve explicit durable user preferences when writable, creating the personal file from `preferences_template` when absent, and keep inferred observations inactive until the user confirms them.

Return findings first, then validation, handoff quality, residual risks, and the exact human decision or change required.
