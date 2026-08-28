# M4 Alpha Validation

This document maps the M2-M4 plan to executable evidence. The authoritative behavior is the CLI state and the named tests; this file is an audit index, not a second specification.

The M0/M1 state contract is published at `docs/schema/devora-state.schema.json`; `test_state_schema_accepts_initialized_active_and_historical_state` checks the draft itself and validates initialized, governed, capability-bearing, active-Change, and historical states against it.

## M2 Governance MVP

| Requirement | Evidence |
|---|---|
| Read-only import, languages, commands, five source groups, modules, technical/business risk hints | `test_read_only_scan_inventories_structure_and_surfaces_risk_hints`, `test_scan_routes_five_context_source_types_and_nested_modules` |
| Project/module/focused coverage and local readiness | `test_project_profile_requires_all_five_context_targets`, `test_governance_readiness_is_local_and_new_questions_reopen_scope` |
| Multi-round clarification without asking the user to edit artifacts | `test_governance_persists_multi_round_technical_and_business_clarification` |
| Fact, rule, exception, unknown, correction and protected context write-back | `test_finding_can_be_clarified_written_to_context_and_auto_assessed` |
| Knowledge conflict, dependency and supersession gate | `test_conflicting_knowledge_blocks_until_a_correction_supersedes_it` |
| L1-L4 business risk, Controls and inherited validation IDs | `test_high_business_risk_requires_a_control_and_validation_baseline` |
| Governance cannot absorb business-code changes | `test_governance_completion_detects_business_file_drift` |

## M3 Capability Building MVP

| Requirement | Evidence |
|---|---|
| Reviewed local installation, origin and pinned revision | `test_existing_skill_can_be_reviewed_locally_installed_and_pinned` |
| Minimal Agent-created Skill without manual project file editing | `test_cli_runs_capability_and_controlled_change_workflow` |
| Static package validation and digest staleness | `test_project_skill_moves_from_unvalidated_to_active_then_stale`, `test_invalid_project_skill_is_reported_without_activation` |
| Scope, Finding and Control dependency snapshots | `test_created_skill_requires_declared_scenarios_before_activation`, `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Scenario failure prevents activation | `test_created_skill_requires_declared_scenarios_before_activation` |
| Mandatory rule changes invalidate capabilities | `test_mandatory_rule_changes_make_every_validated_skill_stale` |
| Generated Codex and Claude Skills satisfy the standard Skill validator | release verification runs `skill-creator/scripts/quick_validate.py` for all eight adapters |

## M4 Controlled Development Slice

| Requirement | Evidence |
|---|---|
| Minimal low-risk Change and on-demand tracked workflow | `test_minimal_change_creates_only_change_record`, `test_optional_change_artifacts_are_created_on_demand` |
| Governance and active-Skill gates with automatic resume action | `test_change_can_require_completed_local_governance_scope`, `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Explicit authorization, adopted baseline and actual file-scope comparison | `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval`, `test_high_risk_change_requires_explicit_authorized_paths` |
| Mid-execution risk/scope expansion preserves the original baseline and adds artifacts | `test_change_expansion_preserves_baseline_and_adds_high_risk_artifacts` |
| Unauthorized authentication and protected legacy edits are rejected | `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Boundary, idempotency, authorization and compensation matrix | `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Missing payment environment remains blocked, never passed | `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Durable quality evidence package | `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval`, wheel smoke test |
| Explicit human approval gate | `test_tracked_change_enforces_order_and_explicit_approval`, `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Risk-preserving module history, independent follow-up and parent relationship | `test_complex_project_change_is_grouped_by_module_and_history`, `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |

## Release Verification

Run:

```bash
uvx ruff format --check src tests scripts/ci
uvx ruff check src tests scripts/ci
uv run --python 3.11 --extra test pytest -q
uv run --python 3.14 --extra test pytest -q
uv build --wheel --clear
uv run --python 3.14 --extra test python scripts/ci/wheel_smoke.py
```

The wheel smoke test uses a clean virtual environment and exercises initialization, Governance risk/Control state, Skill install/create/scenario activation, scoped Change audit, validation evidence, and tracked Build.
