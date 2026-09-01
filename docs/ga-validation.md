# Devora 2.0 GA validation

This report records the release-hardening evidence added after `2.0.0rc4`.

## State safety

- Public schema 5 projects migrate automatically to schema 6.
- Migration and every later update retain `.devora/backups/state.previous.json`.
- Every state update is serialized by a cross-platform file lock and checked against `state_revision`; stale in-memory writers are rejected.
- Invalid current state can be restored explicitly from the previous valid state, while the failed bytes are archived for diagnosis.
- Migration, stale-writer, competing-lock, backup, restore, and CLI recovery paths have regression coverage.

## Distribution and security

- CI covers Python 3.11, 3.12, 3.13, and 3.14 on Ubuntu, and 3.11/3.14 on macOS and Windows.
- Both wheel and source distribution are installed into fresh environments and run through the CLI smoke path.
- The locked runtime dependency set is audited as a release gate.

## Real multi-repository pilot

The pilot paired these upstream projects at fixed revisions in an isolated coordinator directory:

- `spring-petclinic-rest` at `698bd832eac0da48e72deb63ce7ab275d98a88fb`
- `spring-petclinic-angular` at `26bdf881e26f06389c5281215905a7d8f5e9d57e`

The requirement package combined a local PRD, a current UI screenshot, and the backend OpenAPI document. Devora recorded and resolved the material conflict that the UI and OpenAPI allowed 1–20 digits while the backend domain required exactly 10.

The completed Change aligned Angular add/edit forms, OpenAPI-generated validation, and Java API behavior. Observed validation results:

- Angular lint passed.
- Angular full suite passed: 28 files, 47 tests.
- Angular production build passed.
- Production npm dependency audit reported zero vulnerabilities.
- Java 21 focused owner-controller suite passed: 31 tests.
- Java 21 full Maven suite passed: 239 tests, zero failures and errors.
- Playwright verified short input rejection, prevention of an eleventh digit, acceptance of exactly 10 digits, and visible validation feedback.
- Lighthouse accessibility scored 100 with no failing accessibility audits.
- Scope audit was clean, all nine required Change validations passed, Review was approved, and release readiness reported `ready` with zero blockers.

After the Change was archived, `doctor --profile pilot` correctly detected stale Governance evidence and a stale project Skill. The affected risk findings were superseded, both Controls were verified, and the Skill was revalidated against the completed scenario. The final pilot doctor result was `ready`, with every required check passing.
