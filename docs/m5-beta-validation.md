# M5 Beta Validation

This document maps the M5 quality-control milestone to executable evidence. M0-M4 evidence remains indexed in `docs/m4-alpha-validation.md`; the current state contract is `docs/schema/devora-state.schema.json` with `schema_version: 2`.

## Project Quality Baseline

| Requirement | Evidence |
|---|---|
| Bounded, read-only discovery without a new project directory | `test_quality_scan_builds_a_cross_stack_capability_baseline`, `test_fresh_install_creates_only_the_v2_project_layout` |
| Unit/integration, component, browser, visual, accessibility, contract, database, dependency, SAST/DAST, and infrastructure signals | `test_quality_scan_builds_a_cross_stack_capability_baseline` |
| CLI scan and status entry points | `test_cli_scans_quality_applies_frontend_policy_and_exports_gate` |

## Risk- and Type-Driven Matrix

| Requirement | Evidence |
|---|---|
| Different minimum matrices for frontend, API, database, authorization, and cross-repository Changes | `test_change_types_create_distinct_minimum_matrices_and_release_exports` |
| Governance validation IDs merge with reusable type and L1-L4 policies | `test_l4_security_change_needs_more_than_unit_tests_and_links_evidence` |
| L1-L4 each have an explicit, increasing risk-policy floor | `test_l1_l4_risk_policies_have_distinct_minimum_requirements` |
| L3/L4 Changes cannot pass with ordinary unit tests alone | `test_l4_security_change_needs_more_than_unit_tests_and_links_evidence`, `test_m4_ecommerce_change_enforces_scope_quality_and_human_approval` |
| Missing external environments remain blocked/unavailable, never passed | `test_unavailable_external_security_check_is_blocked_not_passed` |

## Evidence and Release Admission

| Requirement | Evidence |
|---|---|
| Automatic, manual, and external validation are explicit | `test_change_types_create_distinct_minimum_matrices_and_release_exports` |
| Security results link provider, risk, Control, and authorized code scope | `test_l4_security_change_needs_more_than_unit_tests_and_links_evidence` |
| Evidence cannot claim an unauthorized or protected target path | `test_change_types_create_distinct_minimum_matrices_and_release_exports` |
| JSON and Markdown release summaries are independently inspectable | `test_change_types_create_distinct_minimum_matrices_and_release_exports`, `test_cli_scans_quality_applies_frontend_policy_and_exports_gate` |
| Tracked Changes remain awaiting approval until explicit Review approval | `test_l4_security_change_needs_more_than_unit_tests_and_links_evidence` |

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

The clean-wheel smoke test covers initialization, quality baseline discovery, Governance risk/Control state, Skill creation/activation, scoped Change audit, validation evidence, release-readiness export, and tracked Build.
