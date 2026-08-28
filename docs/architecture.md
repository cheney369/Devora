# Devora v2 Architecture

## Product boundary

Devora is a project-governance and development-workflow layer for coding agents. It initializes agent-readable project context, installs native Agent commands or Skills, maintains a minimal Change state, and supplies deterministic lifecycle operations through a global CLI.

The connected Agent still reads requirements and code, decides whether work continues an existing Change, makes engineering judgments, edits business code, and runs validation. Devora is not a model runtime, code index, vector database, Git branch manager, or separate task classifier.

## Three operating modes

```text
Project import
    ↓
Governance: evidence → material clarification → durable context
    ↓
Capability building: recurring project workflows → project Skills
    ↓
Development: minimal Change → implementation → validation → compact history
```

Quality assurance crosses all three modes. It covers technical risk and business risk, and scales controls according to impact rather than document count. Its project baseline and policy state stay in `state.json`; it does not add another user-facing directory or workflow tree.

Governance records what the Agent needs to make future decisions. It does not turn every legacy issue into a remediation request. Unknown or contradictory material facts are presented for clarification; confirmed exceptions can remain as explicit context.

Governance separates deterministic inventory from semantic judgment:

```text
read-only scan
    → languages, manifests, commands, entry points
    → five context-source groups, module candidates, path-based risk hints
    → Agent inspection of actual code and documents
    → scoped Finding with evidence and observed/inferred confidence
    ├── direct conclusion: fact | rule | exception | corrected | rejected
    └── material question → conversational answer → conclusion | unknown
    → protected context block
    → calculated readiness: blocked | limited | ready
```

The scan never converts a filename or keyword into a project fact or accepted module boundary. Common dependency/build directories, `.devora/`, and Devora-owned Agent adapters are excluded. Its five source groups route product, engineering, architecture, rules, and risk inspection; module candidates route boundary inspection. Only conclusions grounded by the connected Agent enter context.

Candidate Findings and unresolved questions block only their local scope. Findings can support, depend on, conflict with, or supersede one another; active conflicts and missing dependencies block readiness. Coverage profiles prevent a narrow observation from claiming broad readiness. Technical and business Findings carry L1-L4 risk, inherited validation IDs, and explicit preventive, detective, approval, or recovery Controls. L3/L4 cannot complete without a Control. Governance captures a business-file snapshot at start and rejects completion when the project drifts, preserving its read-only boundary.

## Continuous governance

Governance completion seals SHA-256 fingerprints for project-local Finding evidence. A later bounded drift scan compares those fingerprints and classifies changed evidence as code, configuration, or documentation. It marks only affected scopes as drifted; it does not rewrite a conclusion or authorize remediation. Required Changes block on that drift, and Skills whose scope snapshot includes it become stale. The quality baseline also carries a stable capability digest, so adding or removing a test/security provider is visible without treating every source edit as a test-capability change.

Organization policies reuse `context/rules.md` rather than creating another directory. Structured mandatory/default rules, effective and expiry times, shared-source revision, and exception eligibility live in `state.json`; an independently managed block renders active rules for people and agents while preserving human notes. An approved exception must identify policy, scope, reason, approver, and expiry. Change start freezes applicable policy digests and exception IDs, merges their validation IDs and risk floor into the normal matrix, and blocks release if either set later changes.

Multi-repository topology is a small registry in state. A `cross-repository` Change records a versioned producer/consumer contract in its optional `handoff/contracts.json`; proposed or missing contracts block release. Incident and Review feedback names the affected Governance scopes and Skills, reopening or staling only those dependencies. Resolved clarification memory prevents equivalent questions from being asked again unless an explicit revisit time is due. `govern coverage` provides one freshness view across these existing models.

Lifecycle records are append-preserving rather than delete-oriented. Local policies can be activated or retired with actor and reason; source-owned policies can change only through their shared source. Approved exceptions are revoked explicitly. Feedback is addressed or dismissed with resolution evidence. Contracts move forward from proposed to confirmed to implemented, or retire, and every transition refreshes the structured handoff.

## Health and pilot diagnostics

`devora doctor` is a read-only aggregation layer, not another operating mode. It checks project/context presence, tracked Agent adapter integrity, live evidence and quality-capability drift, Governance readiness, quality baseline completeness, Skill activation, shared-policy source hashes, policy/exception expiry, open feedback, active Change state, and completed Change history.

The standard profile distinguishes failures from daily warnings. The pilot profile promotes every pilot prerequisite to a failure and reports ready only after a representative controlled Change has completed and the project has returned to a clean resting state. Stable check IDs and `--fail-on-issues` make the same result usable by people, Agents, and CI. Optional reports are written only to an explicitly selected project-local Markdown or JSON path.

## Project model

```text
.devora/
├── project.md
├── context/
│   ├── product.md
│   ├── engineering.md
│   ├── architecture.md
│   ├── rules.md
│   ├── risks.md
│   └── decisions.md
├── skills/
│   └── <skill-name>/SKILL.md
├── changes/
│   ├── <active-change>/               # simple project or cross-cutting task
│   │   ├── change.md
│   │   ├── tasks.md
│   │   ├── review.md
│   │   ├── evidence/
│   │   └── handoff/
│   ├── <module>/<active-change>/       # complex modular project
│   └── history/
│       └── <module>/                   # module-scoped compact history
└── state.json
```

Only `project.md`, six context files, empty skills/history locations, and `state.json` are created at initialization. Files beneath an active Change other than `change.md` are optional.

`state.json` contains schema/version data, integration ownership hashes, the latest bounded scan, scoped Findings, relations, Controls and clarifications, evidence freshness, capability dependencies and scenario results, organization policy/exception state, repository contracts, feedback, the read-only project quality baseline, the active Change baseline and validation matrix, compact history references, and timestamps. Human project knowledge remains Markdown so both people and agents can inspect and update it.

Requirement intake is a Change capability, not a fourth operating mode or another directory. The Agent may read text, local files/directories, URLs, images/designs, tickets, and API material. Devora retains the material source identity, read/unavailable state, observed revision or digest, source-specific clarification history, unified behavior, and acceptance criteria in the active Change state. `change.md` remains the human-readable requirement contract.

Project-level evidence routes to Governance and durable context. Task-specific evidence stays in the Change; only reusable conclusions are promoted after delivery. Local requirement sources are fingerprinted without following symlinks. A confirmed baseline freezes all registered source signatures, and subsequent source drift or source-set changes require reconciliation and reconfirmation.

## Change lifecycle

Every actual development task has a Change, but creating one is normally an Agent implementation detail:

```text
No active Change
    ↓ start
implementation (default)
    ├── ordinary low-risk work → validate → close(completed)
    └── higher control needed → Design → Build → Review → approval → close
validation-only (read-only)  → Design → Execute checks → Review → close
governance-only (read-only)  → Design → Record governance → Review → close
```

The Agent directly infers whether a request continues current work from goal, scope, repository state, and conversation. Devora only enforces deterministic invariants:

- one active Change per project;
- one explicit Change profile: `implementation`, `validation-only`, or `governance-only`;
- readable lowercase kebab-case names;
- an optional single owning module for complex projects, without forcing an extra level on simple projects;
- optional required Governance scopes that must be complete as `ready` or `limited` when development starts;
- reopened required scopes block controlled stages and closure until governance completes again;
- selected project Skills must be active and remain current with their Governance dependencies;
- captured organization policy revisions and approved exceptions must still match the Change;
- L3/L4 Changes require explicit allowed paths; protected or unexpected changes block Build and approval;
- authorized mid-execution expansion is additive, preserves the original baseline, records its reason, and resets Design/Build/Review;
- frontend, API, database, authorization, dependency, infrastructure, and cross-repository Change types select different minimum validation policies;
- security/dependency work and dependency-capable L3/L4 work require dependency-vulnerability evidence;
- risk-required validation IDs must have passed evidence; blocked or unavailable environments never count as passed;
- evidence-backed `not_applicable` is permitted only for genuinely irrelevant non-risk checks;
- automatic, manual, and external evidence retain provider, checked code scope, Governance risk/Control links, and local or remote report references;
- L3/L4 policy checks prevent an ordinary unit suite from being treated as sufficient release evidence;
- cross-repository work requires a confirmed or implemented producer/consumer contract;
- registered material requirement sources must be read or have an explicitly accepted unavailable-source limitation;
- material source conflicts, gaps, and ambiguities must be resolved before the requirement baseline can be confirmed;
- pending, changed, or unconfirmed requirement baselines block Design completion, Build entry, and release;
- Design before Build and Build before Review in tracked workflow; Build completion records execution completion independently from release quality, so failed checks can reach Review but cannot be approved;
- explicit Review approval before closing as `approved`;
- safe history compaction with symlink rejection.

Closing writes a dated Markdown history record, moves optional evidence or handoff details beside it, clears the active pointer, and removes the transient workspace. Reusable decisions, rules, and workflows should be promoted into context or Skills.

## Risk and control model

Technical risks include data mutation, access control, infrastructure, contracts, dependencies, concurrency, production operations, and rollback. Business risks include money and assets, privacy, pricing, inventory, user rights, compliance, approval, and high-impact bulk actions.

Controls can require stronger validation, evidence retention, review, human approval, or recovery plans. Governance validation IDs and reusable Change-type/risk policies merge into one Change matrix. Each result distinguishes passed, failed, blocked, not-run, and not-applicable, with its execution mode, provider, command, environment, target paths, linked risk/Control, and evidence retained in `evidence/validation.json`. Target paths are read-only coverage metadata; baseline comparison independently enforces mutation scope. Source-like evidence files are rejected inside `.devora` so host tools do not discover them as project code. Risk identification does not itself authorize modification outside the requested scope.

## Quality control plane

`devora quality scan` performs bounded, read-only discovery of declared test and security capabilities. It recognizes unit/integration frameworks, component and browser tools, visual and accessibility tooling, API contracts, migration suites, dependency scanners, SAST/DAST declarations, and infrastructure planning tools. Detection is evidence for policy routing, not proof that a tool works or that a test passes.

At Change start, Devora snapshots that baseline and combines:

```text
Governance-required validation IDs
    + selected/inferred Change-type policy
    + L1-L4 risk policy
    = minimum Change validation matrix
```

Missing tools remain visible as unavailable requirements. They must be fulfilled by a reviewed external result, recorded as blocked/not-run, or resolved through an authorized project decision; they are never silently marked passed. `devora quality gate` refreshes the actual file-scope audit and exports `release-readiness.json` plus a human-readable Markdown summary inside the existing Change `evidence/` directory. Its decision distinguishes `pending`, `blocked`, `awaiting_approval`, and `ready`. Tracked Changes remain awaiting approval until Review records explicit human approval.

`devora quality run` is a thin execution and evidence layer rather than a test framework. It validates the Change scope before starting, tokenizes an explicitly supplied command without invoking a shell, runs it from the project root with a bounded timeout, and stores complete combined output in `evidence/executions/`. Exit code zero is passed, ordinary non-zero exits are failed, and startup/timeout failures are blocked. An explicit environment classification may treat a non-zero exit as blocked, but capability detection and readiness probes never satisfy the underlying required validation by themselves.

## Agent adapters and project Skills

Devora installs four small Agent-native entry points: main, Design, Build, and Review. They invoke the globally installed `devora` CLI; executable workflow copies are no longer placed in each project.

Project-specific capability composition is:

```text
project/workspace context
    → relevant repositories and modules
    → task-selected .devora/skills
    → Change-specific controls
```

There is no fixed frontend/backend/full-stack role layer. Cross-repository collaboration uses a handoff only when the consumer cannot share the same workspace or context.

Capability building follows `discover → review → install or create → validate → activate`. The Agent searches already installed Skills, approved catalogs, and upstream repositories before creating another implementation. Reused Skills are reviewed outside the project and installed from a local package with source and pinned revision metadata. When nothing suitable exists, the Agent uses a standard Skill creator when available.

`devora skill validate` checks standard frontmatter, directory/name identity, description, instructions, path safety, and the complete package. It records scope/Finding/Control dependencies plus every active mandatory rule. Declared scenarios keep the Skill pending until their evidence passes; failure prevents activation. Package or dependency changes make the Skill stale and clear prior scenario results during revalidation, so affected behavior must be exercised again.

## Installation safety and version boundary

- Managed paths must remain inside the project and cannot traverse symlinked directories.
- Generated Agent adapter files use SHA-256 ownership recorded inside `state.json`.
- Modified adapters are preserved unless `--force` is explicit.
- Project and context Markdown are project-owned after initialization and are never overwritten, including with `--force`.
- Switching integrations removes only unmodified files owned by the previous adapter.
- v2 is initialized only in a clean Devora project structure. Pre-v2 markers are rejected with an explicit error; the CLI does not interpret, mutate, or automatically migrate old Devora state.
