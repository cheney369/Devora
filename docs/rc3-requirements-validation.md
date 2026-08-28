# RC3 Multi-source Requirement Validation

This document maps the RC3 requirement-normalization slice to executable evidence. Earlier milestone evidence remains indexed by the M4, M5, M6, and RC2 validation documents.

| Acceptance criterion | Implementation evidence | Automated coverage |
| --- | --- | --- |
| Multi-source intake stays inside the existing Change model | `requirements` state on the active Change plus `change source` and `change requirement` command groups; no new `.devora` directory | CLI lifecycle test and project-layout regression tests |
| Text, file, directory, URL, image/design, ticket, and API material can be registered | Typed source records retain location, read state, summary, revision, digest, and timestamps | `test_multi_source_conflict_must_be_resolved_before_design_completes`; CLI requirement test |
| Local sources are safely fingerprinted and tracked | File/directory SHA-256 digesting rejects symlinks and reports missing, unreadable, unsafe, or changed material without copying it | `test_local_source_drift_blocks_build_until_source_is_read_and_reconfirmed`; `test_requirement_status_does_not_follow_a_replaced_source_symlink` |
| Remote sources can retain observable provenance | External references accept an observed revision and optional SHA-256 snapshot digest | `test_external_source_digest_is_retained_in_confirmed_baseline` |
| Source conflicts and gaps require explicit decisions | Clarifications retain kind, source IDs, impact, materiality, resolution, actor, and timestamps | `test_multi_source_conflict_must_be_resolved_before_design_completes`; `test_unavailable_source_requires_an_explicit_accepted_limitation` |
| A unified requirement and acceptance baseline gates development | Confirmation freezes source signatures, summary, acceptance criteria, authority, and time; requirement blockers feed Design, Build, quality, and release gates | requirement lifecycle tests plus full M4 workflow regression |
| Confirmed source changes invalidate dependent evidence | Changed source registration resets Design/Build/Review and prior validation results before reconfirmation | `test_local_source_drift_blocks_build_until_source_is_read_and_reconfirmed` |
| Prompt-only work remains lightweight | Empty requirement state starts as `not_required` and adds no gate or artifact | existing quick Change, close, and wheel-smoke tests |
| State remains externally verifiable | JSON Schema version 4 defines source, clarification, baseline, active Change, and history records | `test_state_schema_accepts_confirmed_multi_source_requirement_state` and historical-state schema test |

## Verification commands

```bash
uv run pytest
uvx ruff format --check src tests scripts/ci
uvx ruff check src tests scripts/ci
uv build
uv run python scripts/ci/wheel_smoke.py
```

Semantic extraction from documents, authenticated links, product tools, and images remains the connected Agent's responsibility. Devora records what was actually read and enforces provenance, clarification, freshness, and lifecycle gates; it does not introduce its own document parser, credential store, or model runtime.
