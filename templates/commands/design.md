---
description: Clarify and design a complex or high-risk Devora Change from free-form requirements and real project evidence.
---

# Devora Design

## User input

```text
$ARGUMENTS
```

1. Run `devora status --json`, `devora govern status --json`, `devora govern drift --json`, and `devora quality status --json`. Read the relevant project context, repository evidence, active Change, project Skills, company policies, and detected quality baseline. Confirm that each materially relevant Governance scope is current and complete as `ready` or `limited`; re-govern drifted or blocked scopes first. If no Change is active, derive a lowercase kebab-case name and its quality types; for a complex project also derive the owning module and run `devora change start <name> --module <module> --scope <governance-scope> --type <type> --json`, repeating options when needed. Omit the module only for a flat project.
2. Run `devora change setup design --json`. Treat the input as free-form: it may include text, files, directories, images, tickets, designs, or links. When a source materially contributes to the requirement, register it with `devora change source record`; use a project-relative path for local material and a version/digest when the Agent can observe one for a remote source. Record what was actually read, and mark inaccessible material `unavailable` instead of inventing its contents. Trivial prompt-only work does not need source registration.
3. Separate confirmed evidence, inference, and unresolved decisions. For Change-specific conflicts, gaps, or ambiguity, use `devora change requirement clarify` with the related source IDs; resolve only from an explicit answer or evidence with `requirement resolve`. Use a bounded Governance scope instead when the conclusion is durable project knowledge. Clarify only choices that materially alter product behavior, business controls, safety, or architecture and cannot be inferred safely.
4. Assess technical and business risks, confirm L1-L4, and ensure every L3/L4 risk has preventive, detective, approval, or recovery controls. Inspect the generated minimum matrix for the selected frontend, browser, accessibility, API, database, permission, dependency, SAST/DAST, recovery, organization-policy, and cross-repository dimensions. Include every validation ID inherited from Governance and company policy; apply only approved exceptions whose scope and expiry match the Change. Add further material checks when needed and do not weaken required policy checks.
5. Update `change.md` with the sources actually read, unified behavior, acceptance criteria, resolved limitations, allowed and protected paths, risks and controls, approach, validation plan, and approval conditions. For registered sources, run `devora change requirement confirm --summary <baseline> --acceptance <criterion> --actor <authority> --json`, repeating acceptance criteria. This freezes the current source signatures; pending, drifted, or materially unresolved inputs block confirmation. Run `devora change ensure --tasks --json` only when the work benefits from an explicit checklist.
6. When the design is implementable, run `devora change complete design --json`. Requirement blockers prevent completion and Build entry. Do not create business code during Design.

Return the proposed behavior, material assumptions, affected areas, risk controls, validation plan, and whether Build can begin.
