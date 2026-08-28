# RC2 Hardening Validation Map

RC2 prepares the completed M0-M6 model for representative project pilots. It adds diagnostic and lifecycle operations without changing the schema version, `.devora` layout, or three operating modes.

## Acceptance mapping

| Release-hardening requirement | Implementation evidence | Automated coverage |
|---|---|---|
| Daily diagnosis must not silently mutate Governance | `devora doctor` uses live read-only drift inspection and leaves `state.json` unchanged | `test_standard_doctor_is_read_only_and_can_write_explicit_report` |
| A pilot must prove a full representative lifecycle | pilot profile requires current Governance, complete quality baseline, active Skill, clean lifecycle, no active Change, intact adapter, and successful history | `test_pilot_doctor_requires_and_accepts_a_complete_representative_cycle` |
| CI and Agents need the same machine decision | stable check IDs, JSON output, optional project-local report, and exit code 2 through `--fail-on-issues` | `test_doctor_cli_has_ci_exit_code_and_machine_readable_output` |
| Project-owned adapter changes must not be overwritten | adapter ownership hashes report modified/missing/unsafe files and diagnosis remains read-only | `test_doctor_detects_modified_agent_adapter_without_overwriting_it` |
| Local and shared company policies need different ownership rules | local policy status changes record actor/reason; source-owned policies reject local status mutation | `test_local_policy_status_is_audited_and_source_policy_uses_sync`; shared-source test |
| Exceptions must be closed without erasing approval history | explicit revocation records actor, reason, and timestamp while retaining original approval | policy-exception lifecycle test |
| Feedback resolution must retain the original incident or Review | `feedback-status` records addressed/dismissed evidence separately from the original observation | feedback coverage/lifecycle test |
| Contract acceptance must be staged and auditable | forward-only proposed → confirmed → implemented/retired transitions record actor/evidence and refresh `handoff/contracts.json` | cross-repository contract lifecycle test |

## Distribution checks

- Python 3.11 and 3.14 full test suites.
- Ruff formatting and static checks.
- State JSON Schema validation for initialized, active, and historical states.
- Clean wheel installation and end-to-end Governance → Skill → Change → quality workflow.
- Generated Codex Agent Skills validated with the standard Skill validator.
