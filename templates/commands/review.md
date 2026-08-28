---
description: Independently review an implemented Devora Change, its technical and business risks, evidence, and explicit approval gate.
---

# Devora Review

## User input

```text
$ARGUMENTS
```

1. Run `devora status --json`, `devora govern status --json`, `devora govern drift --json`, and `devora change requirement status --json`. Verify that every Governance scope recorded by the active Change is current and complete, captured company policies and exceptions still apply, selected Skills are active, registered sources still match the confirmed baseline, and any `limited` unknowns remain explicit. Then run `devora change setup review --json`. Read `change.md`, optional tasks/evidence/handoff, relevant project context, and the implementation diff or current files.
2. Review independently. Check requested behavior, scope, regressions, data and permission safety, technical controls, business controls, and consistency with confirmed project decisions.
3. Rerun the smallest sufficient material validations, run `devora change audit --json`, and inspect automatic, manual, and external evidence. Confirm security results link to the relevant risk, Control, and checked code scope, and that cross-repository contracts identify producer, consumers, version, and confirmed/implemented status. Record prioritized findings in `review.md`; use `CHANGES_REQUIRED` for defects and `BLOCKED` for a concrete external dependency. A blocked required environment is not release-ready.
4. When scope, active Skills, and every required validation pass, run `devora quality gate --json` and inspect both release-readiness exports. Then run `devora change complete review --result awaiting_human --json`. Run with `--result approved` only after the user explicitly approves the reviewed scope and revision; the gate remains `awaiting_approval` until then.
5. Feed material Review learning back with `devora govern feedback`, re-govern/revalidate affected scopes or Skills, and resume Review. Record `feedback-status addressed` only with resolution evidence. Advance cross-repository contracts with `contract-status` instead of replacing the original contract. After explicit approval, update the outcome and run `devora change close --result approved --json`. Never infer approval or hide residual risk.

Return findings first, then validation, technical and business residual risk, and the exact decision or change required.
