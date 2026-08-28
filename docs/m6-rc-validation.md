# M6 Release Candidate Validation Map

M6 keeps continuous governance inside the existing `.devora` model. It adds no fourth mode and no new top-level directory.

## Acceptance mapping

| M6 acceptance criterion | Implementation evidence | Automated coverage |
|---|---|---|
| Changed project facts locate affected knowledge, Skills, and test baselines | Governance completion seals Finding evidence fingerprints; `govern drift` classifies code/config/document changes, marks the owning scope, and compares a stable quality capability digest | `test_drift_locates_changed_evidence_and_stales_dependent_skill`; quality baseline tests |
| Company rules propagate without overwriting human notes | mandatory/default policies are structured in state and rendered only inside a protected block in `context/rules.md`; Change and Skill dependencies store policy digests | `test_policy_updates_preserve_human_notes_and_invalidate_captured_dependencies` |
| Shared policy sources are versioned and auditable | `govern policy-sync` accepts a reviewed project-local JSON source, records source digest/revision, updates owned policies, and retires removed entries | `test_shared_policy_source_updates_revision_and_retires_removed_rules` |
| Multi-repository Changes identify producer, consumers, and contract version | repository registry plus versioned contracts write `handoff/contracts.json`; cross-repository release blocks until every referenced contract is confirmed or implemented | `test_cross_repository_change_requires_confirmed_versioned_contract` |
| Approved exceptions carry scope, approver, and expiry | policy exception validation requires policy, scope, reason, approver, future expiry, and policy permission | `test_policy_exception_requires_scope_approver_expiry_and_permission` |
| Incident and Review learning feeds back precisely | feedback names affected scopes and Skills; open feedback reopens/stales only those dependencies and appears in coverage | `test_feedback_reopens_scope_stales_skill_and_appears_in_coverage` |
| Answered or deferred questions are not repeated | normalized question memory stores answer/outcome and optional `revisit_after`; duplicate recording is rejected until due | `test_answered_clarification_is_not_reasked_without_due_revisit` |
| Teams can inspect freshness in one place | `govern coverage` summarizes Governance, Skills, quality baseline, policy/exception state, repositories/contracts, feedback, and blockers | continuity coverage test plus CLI help/smoke |

## Release checks

- State contract: schema version 3 and `docs/schema/devora-state.schema.json` validation for initialized, active, and historical states.
- Runtime matrix: Python 3.11 and 3.14 test suites.
- Distribution: wheel build, clean-environment installation, Agent adapter generation, policy/drift commands, and controlled workflow smoke.
- Formatting and static checks: Ruff format/check for source, tests, and CI scripts.

Semantic interpretation, online Skill discovery, actual test/security-tool execution, and cross-company policy distribution remain Agent or organization infrastructure responsibilities. The CLI provides deterministic state, dependency, gate, and evidence operations.
