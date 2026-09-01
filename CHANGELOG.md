# Changelog

## 2.0.0

- Promote the fully validated RC5 code to the Devora 2.0 general release without additional functional changes.
- Establish the production workflow around durable project Governance, reusable project Skills, controlled Changes, multi-source requirement clarification, risk-driven quality gates, Review/Handoff, and continuous feedback.
- Support safe upgrades from the public RC4 schema with automatic migration, backup, revisioned concurrency, and explicit recovery.
- Validate the release with 125 CLI regression tests, compact Java/Python/React fixtures, a real Spring Petclinic REST + Angular multi-repository cycle, Python 3.11–3.14 cross-platform CI, clean wheel/sdist installation, and a zero-known-vulnerability runtime dependency audit.

## 2.0.0rc5

- Advance the project state contract to schema version 6 with automatic schema-5 migration, a pre-migration backup, and revisioned optimistic concurrency.
- Serialize state updates with a cross-platform project lock, reject stale writers, fsync atomic replacements, and retain the previous valid state before every update.
- Add `devora state restore` for explicit recovery from an invalid current state while preserving the failed bytes for diagnosis.
- Treat a confirmed contract source as intentionally mutable only after Build starts, and retain strict drift blocking before Build; implemented contracts support audited stage recovery.
- Exclude generated Angular, Gradle, and mypy caches from project scans.
- Expand CI to Python 3.11–3.14 on Ubuntu plus Python 3.11/3.14 on macOS and Windows, and update official GitHub Actions to their Node 24-compatible major versions.
- Smoke-test both wheels and source distributions in clean environments and add a strict locked runtime dependency audit.
- Complete a real Spring Petclinic REST + Angular multi-repository pilot using a PRD, current UI screenshot, and OpenAPI source through clarification, contract, implementation, native tests, browser/accessibility evidence, Review, Handoff, feedback, Governance refresh, and Skill revalidation.

## 2.0.0rc4

- Add explicit `implementation`, `validation-only`, and `governance-only` Change profiles with read-only mutation enforcement and profile-specific validation policy.
- Separate Build execution completion from release quality so failed validation can reach Review as `changes_required` or `blocked` without becoming approvable.
- Require dependency vulnerability audit evidence for security/dependency Changes and dependency-capable L3/L4 work.
- Add evidence-backed `not_applicable`, read-only validation targets independent of mutation scope, and source-like evidence pollution protection.
- Add compact Java/Spring, Python/FastAPI, and React/full-stack pilot fixtures to CI and the release smoke path.
- Add bounded, shell-free `devora quality run` execution with timeout handling, exit-code classification, pre-execution Change-scope validation, and complete per-run logs under the existing Change evidence directory.
- Keep environment startup and timeout failures blocked, default other non-zero exits to failed, and require an explicit evidence-backed choice before classifying a non-zero result as environmental.
- Add lightweight multi-source requirement intake inside the existing Change/Design flow without adding another mode or `.devora` directory.
- Register text, file, directory, URL, image/design, ticket, and API sources with read state, revision, summary, and optional snapshot digest.
- Fingerprint local requirement files and directories, detect live source drift, and freeze source signatures in a confirmed requirement baseline.
- Record Change-specific conflicts, gaps, and ambiguities with related sources, impact, materiality, explicit resolution, actor, and timestamps.
- Require unified behavior and observable acceptance criteria before registered material sources can pass Design, Build, and release gates.
- Invalidate dependent stages and validation evidence when a confirmed material source changes, while leaving trivial prompt-only work on the lightweight path.
- Advance the project state contract to schema version 5.

## 2.0.0rc2

- Add a read-only `devora doctor` with daily-health and completed-pilot profiles, stable check IDs, actionable findings, optional Markdown/JSON reports, and a CI failure exit code.
- Verify project/context files, coding-agent adapter ownership, live Governance and quality-capability drift, quality baseline, Skill activation, policy-source freshness, expiry, feedback, active Change state, and completed lifecycle history.
- Add auditable local Policy activation/retirement while requiring source-owned policies to change through synchronization.
- Add explicit exception revocation, feedback resolution, and forward-only contract status transitions without deleting their original records.
- Refresh structured contract handoff evidence whenever producer/consumer review advances its lifecycle state.
- Add representative project-pilot acceptance coverage before the v2 final release.

## 2.0.0rc1

- Seal project-local Governance evidence and add code, configuration, documentation, and quality-capability drift detection.
- Block affected Changes and stale dependent Skills without rewriting conclusions or widening remediation scope.
- Add mandatory/default organization policies, protected `context/rules.md` rendering, shared JSON source revisions, effective/expiry times, and Change policy snapshots.
- Add approved policy exceptions with explicit scope, reason, approver, expiry, and policy-level exception permission.
- Add repository registration, versioned producer/consumer contracts, structured handoff evidence, and cross-repository release gates.
- Feed incident and Review outcomes back into named Governance scopes and Skills, with a combined coverage/freshness view.
- Remember resolved governance questions and require an explicit due revisit before asking an equivalent question again.
- Advance the project state contract to schema version 3 and the product baseline to M6 Release Candidate.

## 2.0.0b1

- Add a bounded, read-only project quality baseline for declared test, browser, contract, database, dependency, SAST/DAST, and infrastructure capabilities without creating another `.devora` directory.
- Add frontend, API, database, authorization, security, dependency, infrastructure, and cross-repository Change policies.
- Merge reusable Change-type checks and L1-L4 risk checks with Governance-required validation IDs.
- Distinguish automatic, manual, and external evidence, including provider, checked code scope, Governance risk/Control links, environment, command, and report references.
- Require external passed/failed results to identify a provider and reject evidence targets outside authorized or inside protected paths.
- Keep unavailable test or security environments blocked/not-run and prevent high-risk Changes from passing on unit tests alone.
- Add JSON and Markdown release-readiness exports with pending, blocked, awaiting-approval, and ready decisions.
- Advance the project state contract to schema version 2 and the product baseline to M5 Beta.

## 2.0.0a1

- Add governance, capability-building, and development modes around durable project context.
- Add scoped multi-round clarification state with fact, rule, exception, correction, unknown, ready, and limited outcomes.
- Add bounded read-only project inventory for languages, manifests, commands, entry points, five context-source groups, module candidates, top-level areas, and technical or business risk hints.
- Add evidence-grounded Governance Findings, protected context write-back, and calculated local readiness.
- Add focused, module, and project Governance profiles so broad scopes cannot complete before their required context targets have evidence.
- Add knowledge support, dependency, conflict, and supersession relations plus read-only Governance drift detection.
- Add L1-L4 technical and business risk Findings, explicit Controls, mandatory organization rules, and inherited validation IDs.
- Replace role and custom layers with six focused context files and task-selected project Skills.
- Add reuse-first project Skill installation, provenance, validation, and full-package digest tracking so modified capabilities become visibly stale.
- Add minimal Skill creation, Governance dependency snapshots, scenario evidence gates, mandatory-rule invalidation, and failed/pending activation states.
- Introduce a minimal Change lifecycle: `change.md` by default, with tasks, review, evidence, and cross-repository handoff only on demand.
- Allow Changes to require completed Governance scopes and block later stages when a required scope is reopened.
- Add selected-Skill gates, explicit allowed/protected paths, exact file baselines, actual-scope audits, and parent/baseline adoption metadata.
- Add additive Change expansion that records its reason, preserves the original baseline, and resets tracked approval stages.
- Add risk-driven validation matrices and durable quality evidence that distinguish passed, failed, blocked, and unavailable checks.
- Keep Design, Build, and Review as an optional tracked workflow for complex or high-risk changes.
- Add explicit technical and business risk clarification and retain human approval as a hard Review gate.
- Move deterministic workflow execution into the global CLI and stop copying scripts into initialized projects.
- Store integration ownership and active Change state together in `.devora/state.json`.
- Compact completed Changes into dated flat or module-scoped history records and promote reusable knowledge into project context or Skills.
- Treat v2 as a clean product boundary and reject pre-v2 project state instead of carrying automatic compatibility or migration logic.

## 1.0.0

- Replace the eight-command development chain with state-aware `Design → Build → Review` and a single `$devora` entry point.
- Add `frontend`, `backend`, and `full-stack` development roles selected during initialization.
- Accept free-form requirement text, files, directories, designs, images, links, and project evidence without a formal completeness gate.
- Replace numbered `specs/` with readable `.devora/changes/<name>/` workspaces unrelated to Git branches.
- Consolidate workflow artifacts into design, tasks, summary, review, and a self-contained handoff package.
- Add frontend-first proposed contracts and implemented producer handoffs for cross-repository AI collaboration.
- Add flat company/project/personal Rules, namespaced Skills, and personal preference discovery with inactive inferred candidates.
- Remove the legacy Specify, Clarify, Plan, Tasks, Analyze, Resolve, and Implement public workflows and old artifact chain.

## 0.4.0

- Make project-local Python workflow scripts the default backend while retaining Bash compatibility.
- Add script invocation placeholders so agent commands no longer hard-code a backend path.
- Add separate core and integration manifests with safe upgrade, stale-file cleanup, and modified-file preservation.
- Add `devora integration list`, `upgrade`, `use`, and `uninstall` lifecycle commands.
- Add native OpenCode and Cursor command integrations.
- Harden frontmatter parsing, YAML string generation, manifest path validation, and corrupt-state errors.
- Test Python/Bash output compatibility, integration switching, manifest security, and Unicode/space paths.
- Expand CI to Python 3.11 and 3.14 on Ubuntu, macOS, and Windows.
- Add a clean-environment wheel installation and workflow smoke test.
- Add complete English and Simplified Chinese README documentation, language switching, and a shared project banner.

## 0.3.0

- Accept multi-source requirement packages and create traceable `intake.md` records.
- Add per-project artifact language configuration with per-feature language locking.
- Add a continuously refreshed, human-oriented `summary.md` control surface.
- Generate first-class `test-cases.md` during technical planning.
- Track implementation and validation independently before a task can be completed.
- Add the `review` production gate with independent validation, AI code review, and explicit human PR approval.
- Separate artifact readiness, execution-environment confidence, and delivery readiness.
- Treat active long-running downloads and builds as in progress rather than external blockers.

## 0.2.0

- Persist consistency findings in each feature's `analysis.md`.
- Add the `resolve` workflow for automatic engineering repairs and structured user decisions.
- Block implementation when an existing analysis report is not ready.
- Use `$devora-*` as the explicit Codex Skill invocation form.
- Add Codex UI metadata for installed repository Skills.
- Preserve existing project context, constitution content, and feature artifacts during forced workflow refreshes.

## 0.1.0

- Add the initial CLI installer and project-aware development workflow.
- Support Codex, Claude Code, and generic Markdown integrations.
