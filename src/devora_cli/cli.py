"""Command-line entry point for Devora."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.panel import Panel

from .change_control import VALIDATION_KINDS, VALIDATION_RESULTS
from .continuity import (
    FEEDBACK_KINDS,
    POLICY_ENFORCEMENT,
    REPOSITORY_ROLES,
    approve_exception,
    coverage,
    record_contract,
    record_feedback,
    record_policy,
    register_repository,
    revoke_exception,
    scan_drift,
    set_contract_status,
    set_feedback_status,
    set_policy_status,
    sync_policy_source,
)
from .diagnostics import DIAGNOSTIC_PROFILES, diagnose, write_diagnostic_report
from .execution import MAX_TIMEOUT_SECONDS, NONZERO_RESULTS, run_validation_command
from .governance import (
    CATEGORIES,
    CONFIDENCE,
    CONTEXT_TARGETS,
    CONTROL_KINDS,
    CONTROL_STATUSES,
    FINDING_OUTCOMES,
    GOVERNANCE_PROFILES,
    OUTCOMES,
    READINESS,
    RELATION_TYPES,
    RISK_LEVELS,
    complete_governance,
    conclude_finding,
    governance_status,
    record_clarification,
    record_control,
    record_finding,
    resolve_clarification,
    scan_governance,
    start_governance,
)
from .installer import (
    ARTIFACT_LANGUAGES,
    InstallConflictError,
    install,
    read_project_options,
)
from .installer import uninstall as uninstall_integration
from .integrations import INTEGRATIONS, get_integration
from .project import (
    ARTIFACTS,
    CLOSE_RESULTS,
    REVIEW_RESULTS,
    STAGES,
    audit_change_scope,
    change_requirement_status,
    close_change,
    complete_stage,
    confirm_change_requirements,
    ensure_artifacts,
    expand_change,
    find_project_root,
    load_state,
    payload,
    quality_status,
    record_requirement_clarification,
    record_requirement_source,
    record_validation,
    refresh_change_policies,
    release_readiness,
    resolve_change_requirement,
    restore_previous_state,
    scan_quality,
    setup_stage,
    start_change,
)
from .quality import CHANGE_PROFILES, EXECUTION_MODES
from .requirements import CLARIFICATION_KINDS, SOURCE_KINDS, SOURCE_STATUSES
from .skills import (
    SCENARIO_RESULTS,
    create_skill,
    install_skill,
    list_skills,
    record_skill_scenario,
    validate_skill,
)
from .version import __version__

app = typer.Typer(
    name="devora",
    help="Build project context and run lightweight workflows for coding agents.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
integration_app = typer.Typer(
    help="List, upgrade, switch, or uninstall coding-agent integrations.",
    no_args_is_help=True,
)
change_app = typer.Typer(
    help="Manage the current lightweight development Change.",
    no_args_is_help=True,
)
change_source_app = typer.Typer(
    help="Register and inspect requirement sources for the active Change.",
    no_args_is_help=True,
)
change_requirement_app = typer.Typer(
    help="Clarify and confirm the active Change requirement baseline.",
    no_args_is_help=True,
)
skill_app = typer.Typer(
    help="Install, list, and validate project-specific Agent Skills.",
    no_args_is_help=True,
)
govern_app = typer.Typer(
    help="Scan project evidence, govern findings, and calculate local readiness.",
    no_args_is_help=True,
)
quality_app = typer.Typer(
    help="Discover project test capabilities and inspect release readiness.",
    no_args_is_help=True,
)
state_app = typer.Typer(
    help="Recover protected Devora project state.",
    no_args_is_help=True,
)
app.add_typer(integration_app, name="integration")
app.add_typer(change_app, name="change")
change_app.add_typer(change_source_app, name="source")
change_app.add_typer(change_requirement_app, name="requirement")
app.add_typer(skill_app, name="skill")
app.add_typer(govern_app, name="govern")
app.add_typer(quality_app, name="quality")
app.add_typer(state_app, name="state")


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"devora {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show version and exit.",
        ),
    ] = False,
) -> None:
    """Devora gives coding agents durable project context and safe workflow state."""


def _print_payload(value: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    active = value.get("active_change")
    if not isinstance(active, dict):
        console.print("No active Change. Next action: [cyan]start_change[/cyan]")
        return
    console.print(f"Active Change: [cyan]{active.get('name')}[/cyan]")
    console.print(f"Workflow: {active.get('workflow')}  Status: {active.get('status')}")
    console.print(f"Next action: [green]{value.get('next_action')}[/green]")
    console.print(f"Record: {value.get('CHANGE_FILE')}")


def _project(directory: Path) -> tuple[Path, dict[str, Any]]:
    root = find_project_root(directory)
    return root, load_state(root)


def _fail(exc: Exception) -> None:
    console.print(f"[red]Error:[/red] {exc}")
    raise typer.Exit(code=1) from exc


@app.command("init")
def init_project(
    directory: Annotated[
        Path,
        typer.Argument(help="Project directory to initialize or upgrade."),
    ] = Path("."),
    integration: Annotated[
        str,
        typer.Option(
            "--integration",
            "-i",
            help="Coding-agent integration: codex, claude, opencode, cursor, or generic.",
        ),
    ] = "codex",
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace modified generated adapter files."),
    ] = False,
    language: Annotated[
        str | None,
        typer.Option(
            "--language",
            help="Artifact language: auto, zh-CN, or en. Existing choice is preserved when omitted.",
        ),
    ] = None,
) -> None:
    """Initialize project context, state, and a coding-agent adapter."""
    try:
        selected = get_integration(integration)
        if language is not None and language not in ARTIFACT_LANGUAGES:
            supported = ", ".join(ARTIFACT_LANGUAGES)
            raise ValueError(
                f"Unsupported artifact language {language!r}. Choose one of: {supported}"
            )
        result = install(
            directory,
            selected,
            force=force,
            artifact_language=language,
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        _fail(exc)

    command = selected.invocation("run")
    console.print(
        Panel.fit(
            f"Initialized [bold]{result.project_root}[/bold]\n"
            f"Integration: [cyan]{selected.display_name}[/cyan]\n"
            f"Artifact language: [cyan]{result.artifact_language}[/cyan]\n"
            f"Written: {len(result.written)}  Unchanged: {len(result.unchanged)}  "
            f"Removed: {len(result.removed)}\n\n"
            "Start governance or development:\n"
            f"[green]{command}[/green]",
            title="Devora ready",
        )
    )
    if result.preserved:
        console.print(
            "[yellow]Preserved project-owned or modified files:[/yellow]\n"
            + "\n".join(f"  - {path.as_posix()}" for path in result.preserved)
        )


@app.command("status")
def project_status(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Show project and active Change state."""
    try:
        root, state = _project(directory)
        value = {"project_root": str(root), **payload(root, state)}
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@state_app.command("restore")
def state_restore(
    directory: Annotated[
        Path,
        typer.Argument(
            help="Project directory whose invalid state should be restored."
        ),
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Restore the previous valid state; refuses to replace a valid current state."""
    try:
        value = restore_previous_state(directory)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        "Restored Devora state from the previous backup at revision "
        f"[cyan]{value['state_revision']}[/cyan]."
    )


@app.command("doctor")
def project_doctor(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    profile: Annotated[
        str,
        typer.Option(
            "--profile",
            help="standard for daily health, or pilot for completed-cycle acceptance.",
        ),
    ] = "standard",
    report: Annotated[
        Path | None,
        typer.Option(
            "--report",
            help="Optional project-local .md or .json report destination.",
        ),
    ] = None,
    fail_on_issues: Annotated[
        bool,
        typer.Option(
            "--fail-on-issues",
            help="Exit with code 2 unless every effective check passes.",
        ),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Diagnose project health or verify a completed pilot without changing state."""
    try:
        if profile not in DIAGNOSTIC_PROFILES:
            raise ValueError("Profile must be standard or pilot")
        root = find_project_root(directory)
        value = diagnose(root, profile=profile)
        report_path = (
            write_diagnostic_report(root, report, value) if report is not None else None
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"Project diagnostic: [cyan]{value['status']}[/cyan] "
            f"({profile}); failures={len(value['failures'])}, "
            f"warnings={len(value['warnings'])}"
        )
        for check in value["checks"]:
            color = "green" if check["status"] == "pass" else "yellow"
            if check["status"] == "fail":
                color = "red"
            console.print(
                f"  [{color}]{check['status'].upper():<4}[/{color}] "
                f"{check['id']}: {check['summary']}"
            )
            if check["action"] and check["status"] != "pass":
                console.print(f"       Next: {check['action']}")
        if report_path is not None:
            console.print(f"Report: {report_path}")
    if fail_on_issues and value["status"] != "ready":
        raise typer.Exit(code=2)


def _print_quality(value: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    baseline = value.get("baseline")
    if isinstance(baseline, dict):
        console.print(
            f"Quality baseline: [cyan]{baseline.get('status')}[/cyan]  "
            f"Capabilities: {len(baseline.get('capabilities', {}))}"
        )
        console.print(
            "Categories: " + (", ".join(baseline.get("categories", [])) or "none")
        )
    elif not isinstance(value.get("release_gate"), dict):
        console.print("No quality baseline. Run [cyan]devora quality scan[/cyan].")
    gate = value.get("release_gate")
    if isinstance(gate, dict):
        console.print(f"Release decision: [green]{gate.get('decision')}[/green]")
        if gate.get("blockers"):
            console.print("Blockers: " + ", ".join(gate["blockers"]))


@quality_app.command("scan")
def quality_scan(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Build a read-only baseline of declared test and security capabilities."""
    try:
        root = find_project_root(directory)
        value = scan_quality(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_quality(value, json_output=json_output)


@quality_app.command("status")
def quality_show(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Show the project quality baseline and active Change validation state."""
    try:
        root = find_project_root(directory)
        value = quality_status(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_quality(value, json_output=json_output)


@quality_app.command("gate")
def quality_gate(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Audit and export JSON/Markdown release-readiness evidence for the Change."""
    try:
        root = find_project_root(directory)
        value = release_readiness(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_quality(value, json_output=json_output)


@quality_app.command("run")
def quality_run(
    validation_id: Annotated[
        str, typer.Argument(help="Validation ID to execute and record.")
    ],
    command: Annotated[
        str,
        typer.Option(
            "--command",
            help="Command to execute without a shell, quoted as one argument.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    timeout: Annotated[
        int,
        typer.Option(
            "--timeout",
            min=1,
            max=MAX_TIMEOUT_SECONDS,
            help="Maximum execution time in seconds.",
        ),
    ] = 600,
    nonzero_result: Annotated[
        str,
        typer.Option(
            "--nonzero-result",
            help="Record a non-zero exit as failed or blocked.",
        ),
    ] = "failed",
    evidence: Annotated[
        list[str] | None,
        typer.Option("--evidence", help="Additional observed evidence."),
    ] = None,
    environment: Annotated[
        str, typer.Option("--environment", help="Execution environment label.")
    ] = "local",
    provider: Annotated[
        str, typer.Option("--provider", help="Command provider or test runner.")
    ] = "devora-command-runner",
    optional: Annotated[
        bool,
        typer.Option("--optional", help="Record an additional non-gating check."),
    ] = False,
    target: Annotated[
        list[str] | None,
        typer.Option("--target", help="Project-relative code scope checked."),
    ] = None,
    risk: Annotated[
        list[str] | None,
        typer.Option("--risk", help="Governance risk link as scope/finding."),
    ] = None,
    control: Annotated[
        list[str] | None,
        typer.Option("--control", help="Governance Control link as scope/control."),
    ] = None,
    fail_on_result: Annotated[
        bool,
        typer.Option(
            "--fail-on-result",
            help="Exit with status 2 when the recorded result is not passed.",
        ),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Execute a bounded command and retain its output as Change evidence."""
    try:
        if nonzero_result not in NONZERO_RESULTS:
            raise ValueError("Non-zero result must be failed or blocked")
        root = find_project_root(directory)
        value = run_validation_command(
            root,
            validation_id,
            command=command,
            timeout_seconds=timeout,
            nonzero_result=nonzero_result,
            evidence=evidence,
            environment=environment,
            provider=provider,
            required=False if optional else None,
            target_paths=target,
            risk_links=risk,
            control_links=control,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        execution_run = value["execution_run"]
        console.print(
            f"Validation: [cyan]{execution_run['validation_id']}[/cyan]  "
            f"Result: [green]{execution_run['result']}[/green]"
        )
        console.print(f"Evidence: {execution_run['artifact']}")
    if fail_on_result and value["execution_run"]["result"] != "passed":
        raise typer.Exit(code=2)


@change_app.command("start")
def change_start(
    name: Annotated[str, typer.Argument(help="Lowercase kebab-case Change name.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    module: Annotated[
        str | None,
        typer.Option(
            "--module",
            help="Owning module for .devora/changes/<module>/<change>/.",
        ),
    ] = None,
    governance_scope: Annotated[
        list[str] | None,
        typer.Option(
            "--scope",
            help="Completed Governance scope required by this Change; repeat as needed.",
        ),
    ] = None,
    skill: Annotated[
        list[str] | None,
        typer.Option(
            "--skill",
            help="Active project Skill required by this Change; repeat as needed.",
        ),
    ] = None,
    allow: Annotated[
        list[str] | None,
        typer.Option(
            "--allow",
            help="Authorized project-relative file or directory; repeat as needed.",
        ),
    ] = None,
    exclude: Annotated[
        list[str] | None,
        typer.Option(
            "--exclude",
            help="Protected project-relative path that must not change; repeat as needed.",
        ),
    ] = None,
    parent: Annotated[
        str | None,
        typer.Option(
            "--parent", help="Related earlier Change name for an enhancement."
        ),
    ] = None,
    baseline_note: Annotated[
        str | None,
        typer.Option(
            "--baseline-note",
            help="Describe pre-existing partial work adopted as the Change baseline.",
        ),
    ] = None,
    change_type: Annotated[
        list[str] | None,
        typer.Option(
            "--type",
            help="Quality policy type; repeat for frontend, api, database, security, and other mixed Changes.",
        ),
    ] = None,
    profile: Annotated[
        str,
        typer.Option(
            "--profile",
            help="implementation, validation-only, or governance-only.",
        ),
    ] = "implementation",
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Create the minimal Change record, or resume one with the same name."""
    try:
        if profile not in CHANGE_PROFILES:
            raise ValueError(
                "Change profile must be one of: " + ", ".join(sorted(CHANGE_PROFILES))
            )
        root = find_project_root(directory)
        value = start_change(
            root,
            name,
            module=module,
            governance_scopes=governance_scope or [],
            skills=skill or [],
            allowed_paths=allow or [],
            excluded_paths=exclude or [],
            parent=parent,
            baseline_note=baseline_note,
            change_types=change_type,
            profile=profile,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("expand")
def change_expand(
    reason: Annotated[
        str,
        typer.Option(
            "--reason",
            help="Why the authorized scope, risk, or capability set is expanding.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    governance_scope: Annotated[
        list[str] | None,
        typer.Option("--scope", help="Additional completed Governance scope."),
    ] = None,
    skill: Annotated[
        list[str] | None,
        typer.Option("--skill", help="Additional active project Skill."),
    ] = None,
    allow: Annotated[
        list[str] | None,
        typer.Option("--allow", help="Additional authorized project-relative path."),
    ] = None,
    exclude: Annotated[
        list[str] | None,
        typer.Option("--exclude", help="Additional protected project-relative path."),
    ] = None,
    change_type: Annotated[
        list[str] | None,
        typer.Option("--type", help="Additional quality policy type."),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Expand an active Change while preserving its original baseline."""
    try:
        root = find_project_root(directory)
        value = expand_change(
            root,
            governance_scopes=governance_scope,
            skills=skill,
            allowed_paths=allow,
            excluded_paths=exclude,
            reason=reason,
            change_types=change_type,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("policy-refresh")
def change_policy_refresh(
    reason: Annotated[
        str,
        typer.Option(
            "--reason",
            help="Why this Change is adopting the current policy and exception state.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Explicitly adopt changed policies and reset affected approval evidence."""
    try:
        root = find_project_root(directory)
        value = refresh_change_policies(root, reason=reason)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("status")
def change_status(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Show active Change state."""
    project_status(directory=directory, json_output=json_output)


def _print_requirements(value: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Requirement baseline: [cyan]{value['status']}[/cyan]  "
        f"Sources: {value['source_count']}"
    )
    if value["blockers"]:
        console.print("Blockers: " + ", ".join(value["blockers"]))


@change_source_app.command("record")
def change_source_record(
    source_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case source ID.")
    ],
    kind: Annotated[
        str,
        typer.Option(
            "--kind",
            help="text, file, directory, url, image, design, ticket, or api.",
        ),
    ],
    location: Annotated[
        str,
        typer.Option(
            "--location", help="Project-relative path or external source reference."
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    status: Annotated[
        str,
        typer.Option("--status", help="pending, read, or unavailable."),
    ] = "pending",
    summary: Annotated[
        str | None,
        typer.Option("--summary", help="What was actually learned from the source."),
    ] = None,
    revision: Annotated[
        str | None,
        typer.Option("--revision", help="Source version, timestamp, or revision ID."),
    ] = None,
    digest: Annotated[
        str | None,
        typer.Option(
            "--digest", help="SHA-256 content digest for an external source snapshot."
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Register or refresh a source without copying it into .devora."""
    try:
        normalized_kind = kind.lower()
        normalized_status = status.lower()
        if normalized_kind not in SOURCE_KINDS:
            raise ValueError(
                "Source --kind must be one of: " + ", ".join(sorted(SOURCE_KINDS))
            )
        if normalized_status not in SOURCE_STATUSES:
            raise ValueError(
                "Source --status must be one of: " + ", ".join(sorted(SOURCE_STATUSES))
            )
        root = find_project_root(directory)
        value = record_requirement_source(
            root,
            source_id,
            kind=normalized_kind,
            location=location,
            status=normalized_status,
            summary=summary,
            revision=revision,
            digest=digest,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_source_app.command("list")
def change_source_list(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """List registered sources and their live drift/blocker state."""
    try:
        root = find_project_root(directory)
        value = change_requirement_status(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_requirements(value, json_output=json_output)


@change_requirement_app.command("status")
def change_requirements_status(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Show source, clarification, and baseline readiness."""
    try:
        root = find_project_root(directory)
        value = change_requirement_status(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_requirements(value, json_output=json_output)


@change_requirement_app.command("clarify")
def change_requirement_clarify(
    clarification_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case clarification ID.")
    ],
    summary: Annotated[
        str,
        typer.Option("--summary", help="Observed conflict, gap, or ambiguity."),
    ],
    impact: Annotated[
        str,
        typer.Option("--impact", help="Why the unresolved decision matters."),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    kind: Annotated[
        str,
        typer.Option("--kind", help="conflict, gap, or ambiguity."),
    ] = "ambiguity",
    source: Annotated[
        list[str] | None,
        typer.Option(
            "--source", help="Related registered source ID; repeat as needed."
        ),
    ] = None,
    non_material: Annotated[
        bool,
        typer.Option(
            "--non-material",
            help="Keep visible without blocking baseline confirmation.",
        ),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Record a source conflict, missing decision, or ambiguity."""
    try:
        normalized_kind = kind.lower()
        if normalized_kind not in CLARIFICATION_KINDS:
            raise ValueError(
                "Clarification --kind must be one of: "
                + ", ".join(sorted(CLARIFICATION_KINDS))
            )
        root = find_project_root(directory)
        value = record_requirement_clarification(
            root,
            clarification_id,
            kind=normalized_kind,
            summary=summary,
            source_ids=source or [],
            impact=impact,
            material=not non_material,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_requirement_app.command("resolve")
def change_requirement_resolve(
    clarification_id: Annotated[
        str, typer.Argument(help="Clarification ID to resolve.")
    ],
    resolution: Annotated[
        str,
        typer.Option("--resolution", help="Confirmed decision or accepted limitation."),
    ],
    actor: Annotated[
        str,
        typer.Option("--actor", help="Person or authority confirming the decision."),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Resolve a clarification without deleting its history."""
    try:
        root = find_project_root(directory)
        value = resolve_change_requirement(
            root,
            clarification_id,
            resolution=resolution,
            actor=actor,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_requirement_app.command("confirm")
def change_requirement_confirm(
    summary: Annotated[
        str, typer.Option("--summary", help="Unified confirmed requirement baseline.")
    ],
    acceptance: Annotated[
        list[str],
        typer.Option(
            "--acceptance", help="Observable acceptance criterion; repeat as needed."
        ),
    ],
    actor: Annotated[
        str,
        typer.Option("--actor", help="Person or authority confirming the baseline."),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Freeze source signatures, unified behavior, and acceptance criteria."""
    try:
        root = find_project_root(directory)
        value = confirm_change_requirements(
            root,
            summary=summary,
            acceptance_criteria=acceptance,
            actor=actor,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("audit")
def change_audit(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Compare actual project changes with the Change baseline and authorized paths."""
    try:
        root = find_project_root(directory)
        value = audit_change_scope(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("validate")
def change_validate(
    validation_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case Validation ID.")
    ],
    result: Annotated[
        str,
        typer.Option(
            "--result",
            help="passed, failed, blocked, not_run, or not_applicable.",
        ),
    ],
    evidence: Annotated[
        list[str],
        typer.Option(
            "--evidence", help="Observed validation evidence; repeat as needed."
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    kind: Annotated[
        str | None,
        typer.Option(
            "--kind",
            help="unit, integration, contract, security, business, recovery, or manual.",
        ),
    ] = None,
    command: Annotated[
        str | None,
        typer.Option("--command", help="Exact command or procedure used."),
    ] = None,
    environment: Annotated[
        str | None,
        typer.Option("--environment", help="Environment where validation ran."),
    ] = None,
    optional: Annotated[
        bool,
        typer.Option("--optional", help="Record an additional non-gating validation."),
    ] = False,
    execution: Annotated[
        str | None,
        typer.Option(
            "--execution", help="automatic, manual, or external evidence source."
        ),
    ] = None,
    provider: Annotated[
        str | None,
        typer.Option("--provider", help="Tool, reviewer, or external service name."),
    ] = None,
    target: Annotated[
        list[str] | None,
        typer.Option("--target", help="Project-relative code scope checked."),
    ] = None,
    risk: Annotated[
        list[str] | None,
        typer.Option("--risk", help="Governance risk link as scope/finding."),
    ] = None,
    control: Annotated[
        list[str] | None,
        typer.Option("--control", help="Governance Control link as scope/control."),
    ] = None,
    artifact: Annotated[
        list[str] | None,
        typer.Option(
            "--artifact", help="Existing report path or external evidence URL."
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Record one validation result and refresh the durable quality evidence package."""
    try:
        if result not in VALIDATION_RESULTS:
            raise ValueError(
                "Validation result must be one of: "
                + ", ".join(sorted(VALIDATION_RESULTS))
            )
        if kind is not None and kind not in VALIDATION_KINDS:
            raise ValueError(
                "Validation kind must be one of: " + ", ".join(sorted(VALIDATION_KINDS))
            )
        if execution is not None and execution not in EXECUTION_MODES:
            raise ValueError(
                "Validation execution must be one of: "
                + ", ".join(sorted(EXECUTION_MODES))
            )
        root = find_project_root(directory)
        value = record_validation(
            root,
            validation_id,
            result=result,
            evidence=evidence,
            kind=kind,
            command=command,
            environment=environment,
            required=not optional,
            execution=execution,
            provider=provider,
            target_paths=target,
            risk_links=risk,
            control_links=control,
            artifact_refs=artifact,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("ensure")
def change_ensure(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    tasks: Annotated[
        bool, typer.Option("--tasks", help="Add a task checklist.")
    ] = False,
    review: Annotated[
        bool, typer.Option("--review", help="Add a review record.")
    ] = False,
    evidence: Annotated[
        bool, typer.Option("--evidence", help="Add an evidence directory.")
    ] = False,
    handoff: Annotated[
        bool, typer.Option("--handoff", help="Add a cross-repository handoff.")
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Create only the optional artifacts needed by this Change."""
    requested = {
        name
        for name, enabled in {
            "tasks": tasks,
            "review": review,
            "evidence": evidence,
            "handoff": handoff,
        }.items()
        if enabled
    }
    try:
        if not requested:
            raise ValueError(
                "Select at least one artifact: " + ", ".join(sorted(ARTIFACTS))
            )
        root = find_project_root(directory)
        value = ensure_artifacts(root, requested)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("setup")
def change_setup(
    stage: Annotated[str, typer.Argument(help="Stage: design, build, or review.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Opt the active Change into the tracked Design/Build/Review workflow."""
    try:
        normalized = stage.lower()
        if normalized not in STAGES:
            raise ValueError("Stage must be one of: " + ", ".join(STAGES))
        root = find_project_root(directory)
        value = setup_stage(root, normalized)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("complete")
def change_complete(
    stage: Annotated[str, typer.Argument(help="Active stage to complete.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    result: Annotated[
        str | None,
        typer.Option(
            "--result",
            help="Review result: awaiting_human, approved, changes_required, or blocked.",
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Complete Design/Build, or record an explicit Review result."""
    try:
        normalized = stage.lower()
        if normalized not in STAGES:
            raise ValueError("Stage must be one of: " + ", ".join(STAGES))
        if normalized == "review" and result not in REVIEW_RESULTS:
            raise ValueError(
                "Review --result must be one of: " + ", ".join(sorted(REVIEW_RESULTS))
            )
        root = find_project_root(directory)
        value = complete_stage(root, normalized, result=result)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


@change_app.command("close")
def change_close(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    result: Annotated[
        str,
        typer.Option(
            "--result",
            help="Close result: completed, approved, closed, or abandoned.",
        ),
    ] = "completed",
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Compact the active Change into history and clear the workspace."""
    try:
        normalized = result.lower()
        if normalized not in CLOSE_RESULTS:
            raise ValueError(
                "Close --result must be one of: " + ", ".join(sorted(CLOSE_RESULTS))
            )
        root = find_project_root(directory)
        value = close_change(root, normalized)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_payload(value, json_output=json_output)


def _print_governance(value: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    scan = value.get("scan")
    if isinstance(scan, dict):
        qualifier = "truncated" if scan.get("truncated") else "complete"
        console.print(
            f"Project scan: {scan.get('file_count')} files, {qualifier}, "
            f"sources={scan.get('source_candidate_count')}, "
            f"modules={scan.get('module_candidate_count')}, "
            f"risk hints={scan.get('risk_hint_count')}"
        )
    scopes = value.get("scopes")
    if isinstance(scopes, list):
        if not scopes:
            console.print("No Governance scopes.")
            return
        for scope in scopes:
            console.print(
                f"[cyan]{scope['name']:<24}[/cyan] {scope['status']:<12} "
                f"profile={scope['profile']} "
                f"readiness={scope.get('readiness') or scope['calculated_readiness']} "
                f"candidates={len(scope['candidates'])} "
                f"unresolved={len(scope['unresolved'])} "
                f"missing={len(scope['missing_targets'])} "
                f"risk={scope.get('max_risk_level') or 'none'}"
            )
        return
    scope = value["scope"]
    console.print(
        f"Governance [cyan]{scope['name']}[/cyan]: {scope['status']}  "
        f"profile={scope['profile']}  "
        f"readiness={scope.get('readiness') or scope['calculated_readiness']}"
    )
    console.print(
        f"Candidates: {len(scope['candidates'])}  "
        f"Unresolved: {len(scope['unresolved'])}  Unknown: {len(scope['unknown'])}  "
        f"Risk: {scope.get('max_risk_level') or 'none'}  "
        f"Next: [green]{scope['next_action']}[/green]"
    )
    if scope["missing_targets"]:
        console.print("Missing context: " + ", ".join(scope["missing_targets"]))
    relation_blockers = [*scope["conflicts"], *scope["missing_dependencies"]]
    if relation_blockers:
        console.print("Knowledge relation blockers: " + ", ".join(relation_blockers))
    if scope["missing_controls"]:
        console.print(
            "High risks missing controls: " + ", ".join(scope["missing_controls"])
        )


@govern_app.command("status")
def govern_status(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    scope: Annotated[
        str | None, typer.Option("--scope", help="Show one Governance scope.")
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Show Governance scopes, pending clarifications, and readiness."""
    try:
        root = find_project_root(directory)
        value = governance_status(root, scope)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("scan")
def govern_scan(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    max_files: Annotated[
        int,
        typer.Option(
            "--max-files",
            min=1,
            help="Maximum files to inventory before reporting a truncated scan.",
        ),
    ] = 50_000,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Inventory project structure and surface risk hints without changing code."""
    try:
        root = find_project_root(directory)
        value = scan_governance(root, max_files=max_files)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    qualifier = "truncated" if value["truncated"] else "complete"
    source_count = sum(len(items) for items in value["knowledge_sources"].values())
    console.print(
        f"Scanned [cyan]{value['file_count']}[/cyan] files ({qualifier}); "
        f"languages={len(value['languages'])}, "
        f"source candidates={source_count}, "
        f"module candidates={len(value['module_candidates'])}, "
        f"risk hints={len(value['risk_hints'])}."
    )


@govern_app.command("start")
def govern_start(
    scope: Annotated[str, typer.Argument(help="Local domain or module scope.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    profile: Annotated[
        str | None,
        typer.Option(
            "--profile",
            help="Coverage profile: focused, module, or project; new scopes default to focused.",
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Start or resume governance for one bounded scope."""
    try:
        if profile is not None and profile not in GOVERNANCE_PROFILES:
            raise ValueError(
                "Profile must be one of: " + ", ".join(sorted(GOVERNANCE_PROFILES))
            )
        root = find_project_root(directory)
        value = start_governance(root, scope, profile=profile)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("observe")
def govern_observe(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    finding_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case Finding ID.")
    ],
    category: Annotated[
        str,
        typer.Option(
            "--category",
            help="knowledge, technical_risk, or business_risk.",
        ),
    ],
    statement: Annotated[
        str, typer.Option("--statement", help="Evidence-grounded candidate conclusion.")
    ],
    evidence: Annotated[
        list[str],
        typer.Option(
            "--evidence",
            help="Evidence path or human source; repeat for multiple sources.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    confidence: Annotated[
        str,
        typer.Option(
            "--confidence",
            help="observed for direct evidence, or inferred for interpretation.",
        ),
    ] = "observed",
    target: Annotated[
        str | None,
        typer.Option(
            "--target",
            help="Context target: product, engineering, architecture, rules, risks, or decisions.",
        ),
    ] = None,
    risk_level: Annotated[
        str | None,
        typer.Option(
            "--risk-level",
            help="Risk level L1-L4 for technical or business risk Findings.",
        ),
    ] = None,
    relation: Annotated[
        list[str] | None,
        typer.Option(
            "--relation",
            help="Finding relation as type:finding-id; repeat as needed.",
        ),
    ] = None,
    validation: Annotated[
        list[str] | None,
        typer.Option(
            "--validation",
            help="Required validation ID inherited by Changes; repeat as needed.",
        ),
    ] = None,
    mandatory: Annotated[
        bool,
        typer.Option(
            "--mandatory",
            help="Mark a knowledge Finding as an organization-wide mandatory rule.",
        ),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Record a knowledge or risk candidate grounded in project evidence."""
    try:
        if category not in CATEGORIES:
            raise ValueError(
                "Category must be one of: " + ", ".join(sorted(CATEGORIES))
            )
        if confidence not in CONFIDENCE:
            raise ValueError(
                "Confidence must be one of: " + ", ".join(sorted(CONFIDENCE))
            )
        if target is not None and target not in CONTEXT_TARGETS:
            raise ValueError(
                "Target must be one of: " + ", ".join(sorted(CONTEXT_TARGETS))
            )
        if risk_level is not None and risk_level not in RISK_LEVELS:
            raise ValueError(
                "Risk level must be one of: " + ", ".join(sorted(RISK_LEVELS))
            )
        parsed_relations: list[tuple[str, str]] = []
        for value in relation or []:
            relation_type, separator, related_id = value.partition(":")
            if not separator or relation_type not in RELATION_TYPES or not related_id:
                raise ValueError(
                    "Relation must use type:finding-id where type is one of: "
                    + ", ".join(sorted(RELATION_TYPES))
                )
            parsed_relations.append((relation_type, related_id))
        root = find_project_root(directory)
        value = record_finding(
            root,
            scope,
            finding_id,
            category=category,
            statement=statement,
            evidence=evidence,
            confidence=confidence,
            target=target,
            risk_level=risk_level,
            relations=parsed_relations,
            validation_requirements=validation,
            mandatory=mandatory,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("conclude")
def govern_conclude(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    finding_id: Annotated[str, typer.Argument(help="Finding ID.")],
    outcome: Annotated[
        str,
        typer.Option(
            "--outcome",
            help="fact, rule, exception, unknown, corrected, or rejected.",
        ),
    ],
    conclusion: Annotated[
        str,
        typer.Option(
            "--conclusion",
            help="Confirmed conclusion, correction, unknown, or rejection reason.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Conclude a Finding and write accepted knowledge to project context."""
    try:
        if outcome not in FINDING_OUTCOMES:
            raise ValueError(
                "Outcome must be one of: " + ", ".join(sorted(FINDING_OUTCOMES))
            )
        root = find_project_root(directory)
        value = conclude_finding(
            root,
            scope,
            finding_id,
            outcome=outcome,
            conclusion=conclusion,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("control")
def govern_control(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    control_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case Control ID.")
    ],
    finding: Annotated[
        str, typer.Option("--finding", help="Accepted risk Finding this controls.")
    ],
    kind: Annotated[
        str,
        typer.Option("--kind", help="prevent, detect, recover, or approve."),
    ],
    statement: Annotated[
        str, typer.Option("--statement", help="Required control behavior.")
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    status: Annotated[
        str,
        typer.Option(
            "--status",
            help="planned, verified, unavailable, or waived.",
        ),
    ] = "planned",
    evidence: Annotated[
        list[str] | None,
        typer.Option("--evidence", help="Control evidence; repeat as needed."),
    ] = None,
    mandatory: Annotated[
        bool,
        typer.Option("--mandatory", help="Mark this as a non-waivable control."),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Define or update a Control for an accepted technical or business risk."""
    try:
        if kind not in CONTROL_KINDS:
            raise ValueError(
                "Control kind must be one of: " + ", ".join(sorted(CONTROL_KINDS))
            )
        if status not in CONTROL_STATUSES:
            raise ValueError(
                "Control status must be one of: " + ", ".join(sorted(CONTROL_STATUSES))
            )
        root = find_project_root(directory)
        value = record_control(
            root,
            scope,
            control_id,
            finding_id=finding,
            kind=kind,
            statement=statement,
            status=status,
            evidence=evidence,
            mandatory=mandatory,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("record")
def govern_record(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    clarification_id: Annotated[
        str, typer.Argument(help="Stable lowercase kebab-case clarification ID.")
    ],
    category: Annotated[
        str,
        typer.Option(
            "--category",
            help="knowledge, technical_risk, or business_risk.",
        ),
    ],
    observation: Annotated[
        str, typer.Option("--observation", help="Evidence-grounded observation.")
    ],
    question: Annotated[
        str, typer.Option("--question", help="Material question for the user.")
    ],
    impact: Annotated[
        str, typer.Option("--impact", help="Why a wrong interpretation matters.")
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    recommendation: Annotated[
        str | None,
        typer.Option("--recommendation", help="Recommended interpretation."),
    ] = None,
    finding: Annotated[
        str | None,
        typer.Option(
            "--finding",
            help="Finding ID this clarification should resolve.",
        ),
    ] = None,
    target: Annotated[
        str | None,
        typer.Option(
            "--target",
            help="Context target when this is not inherited from a Finding.",
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Record one material clarification before asking it conversationally."""
    try:
        if category not in CATEGORIES:
            raise ValueError(
                "Category must be one of: " + ", ".join(sorted(CATEGORIES))
            )
        if target is not None and target not in CONTEXT_TARGETS:
            raise ValueError(
                "Target must be one of: " + ", ".join(sorted(CONTEXT_TARGETS))
            )
        root = find_project_root(directory)
        value = record_clarification(
            root,
            scope,
            clarification_id,
            category=category,
            observation=observation,
            question=question,
            impact=impact,
            recommendation=recommendation,
            finding_id=finding,
            target=target,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("resolve")
def govern_resolve(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    clarification_id: Annotated[str, typer.Argument(help="Clarification ID.")],
    outcome: Annotated[
        str,
        typer.Option(
            "--outcome",
            help="fact, rule, exception, unknown, or corrected.",
        ),
    ],
    answer: Annotated[
        str, typer.Option("--answer", help="User-confirmed answer or conclusion.")
    ],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    revisit_after: Annotated[
        str | None,
        typer.Option(
            "--revisit-after",
            help="Optional ISO-8601 time after which the same question may be asked again.",
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Resolve a clarification after the user answers it conversationally."""
    try:
        if outcome not in OUTCOMES:
            raise ValueError("Outcome must be one of: " + ", ".join(sorted(OUTCOMES)))
        root = find_project_root(directory)
        value = resolve_clarification(
            root,
            scope,
            clarification_id,
            outcome=outcome,
            answer=answer,
            revisit_after=revisit_after,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("complete")
def govern_complete(
    scope: Annotated[str, typer.Argument(help="Governance scope.")],
    readiness: Annotated[
        str | None,
        typer.Option(
            "--readiness",
            help="Optional expected result; Devora calculates ready or limited.",
        ),
    ] = None,
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Calculate and persist local readiness after every candidate is concluded."""
    try:
        if readiness is not None and readiness not in READINESS:
            raise ValueError(
                "Readiness must be one of: " + ", ".join(sorted(READINESS))
            )
        root = find_project_root(directory)
        value = complete_governance(root, scope, readiness=readiness)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _print_governance(value, json_output=json_output)


@govern_app.command("drift")
def govern_drift(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Compare governed evidence and quality capabilities with their sealed state."""
    try:
        root = find_project_root(directory)
        value = scan_drift(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Governance drift: [cyan]{value['status']}[/cyan]; "
        f"issues={len(value['issues'])}"
    )
    for issue in value["issues"]:
        console.print(f"  - {issue['id']}: {issue['status']} ({issue['kind']})")


@govern_app.command("policy")
def govern_policy(
    policy_id: Annotated[str, typer.Argument(help="Stable Policy ID.")],
    statement: Annotated[str, typer.Option("--statement", help="Policy statement.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    enforcement: Annotated[
        str, typer.Option("--enforcement", help="mandatory or default.")
    ] = "default",
    scope: Annotated[
        list[str] | None,
        typer.Option(
            "--scope", help="global, module:<name>, path:<path>, or type:<change-type>."
        ),
    ] = None,
    validation: Annotated[
        list[str] | None,
        typer.Option("--validation", help="Required validation ID; repeat as needed."),
    ] = None,
    risk_level: Annotated[
        str | None, typer.Option("--risk-level", help="Optional L1-L4 risk floor.")
    ] = None,
    exceptions_allowed: Annotated[
        bool,
        typer.Option(
            "--exceptions-allowed/--no-exceptions",
            help="Whether approved, scoped exceptions may bypass this policy.",
        ),
    ] = True,
    revision: Annotated[str | None, typer.Option("--revision")] = None,
    effective_at: Annotated[str | None, typer.Option("--effective-at")] = None,
    expires_at: Annotated[str | None, typer.Option("--expires-at")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create or update an organization policy without replacing human notes."""
    try:
        if enforcement not in POLICY_ENFORCEMENT:
            raise ValueError("Enforcement must be mandatory or default")
        root = find_project_root(directory)
        value = record_policy(
            root,
            policy_id,
            statement=statement,
            enforcement=enforcement,
            scopes=scope,
            validations=validation,
            risk_level=risk_level,
            exceptions_allowed=exceptions_allowed,
            revision=revision,
            effective_at=effective_at,
            expires_at=expires_at,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Policy [cyan]{policy_id}[/cyan] recorded ({enforcement}).")


@govern_app.command("policy-sync")
def govern_policy_sync(
    source_id: Annotated[str, typer.Argument(help="Stable shared source ID.")],
    path: Annotated[
        Path, typer.Option("--file", help="Project-local policy JSON file.")
    ],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Synchronize versioned policies from a project-local shared JSON source."""
    try:
        root = find_project_root(directory)
        value = sync_policy_source(
            root, source_id, path if path.is_absolute() else root / path
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"Policy source [cyan]{source_id}[/cyan] synced; "
            f"active={len(value['policies'])}, retired={len(value['retired'])}."
        )


@govern_app.command("policy-status")
def govern_policy_status(
    policy_id: Annotated[str, typer.Argument(help="Local Policy ID.")],
    status: Annotated[str, typer.Option("--status", help="active or retired.")],
    reason: Annotated[str, typer.Option("--reason")],
    actor: Annotated[str, typer.Option("--actor")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Activate or retire a local Policy while retaining its decision history."""
    try:
        root = find_project_root(directory)
        value = set_policy_status(
            root, policy_id, status=status, reason=reason, actor=actor
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Policy [cyan]{policy_id}[/cyan] is now {status}.")


@govern_app.command("exception")
def govern_exception(
    exception_id: Annotated[str, typer.Argument(help="Stable exception ID.")],
    policy: Annotated[str, typer.Option("--policy", help="Policy being excepted.")],
    scope: Annotated[
        str, typer.Option("--scope", help="global, module:<name>, or path:<path>.")
    ],
    reason: Annotated[str, typer.Option("--reason")],
    approver: Annotated[str, typer.Option("--approver")],
    expires_at: Annotated[str, typer.Option("--expires-at")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Record an approved, scoped, expiring policy exception."""
    try:
        root = find_project_root(directory)
        value = approve_exception(
            root,
            exception_id,
            policy_id=policy,
            scope=scope,
            reason=reason,
            approver=approver,
            expires_at=expires_at,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"Exception [cyan]{exception_id}[/cyan] approved until {expires_at}."
        )


@govern_app.command("exception-revoke")
def govern_exception_revoke(
    exception_id: Annotated[str, typer.Argument(help="Approved exception ID.")],
    reason: Annotated[str, typer.Option("--reason")],
    actor: Annotated[str, typer.Option("--actor")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Revoke an approved exception without deleting its audit record."""
    try:
        root = find_project_root(directory)
        value = revoke_exception(root, exception_id, reason=reason, actor=actor)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Exception [cyan]{exception_id}[/cyan] revoked.")


@govern_app.command("repository")
def govern_repository(
    repository_id: Annotated[str, typer.Argument(help="Repository ID.")],
    location: Annotated[str, typer.Option("--location")],
    role: Annotated[str, typer.Option("--role", help="producer, consumer, or both.")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Register a related repository for explicit producer/consumer handoff."""
    try:
        if role not in REPOSITORY_ROLES:
            raise ValueError("Role must be producer, consumer, or both")
        root = find_project_root(directory)
        value = register_repository(root, repository_id, location=location, role=role)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Repository [cyan]{repository_id}[/cyan] registered as {role}.")


@govern_app.command("feedback")
def govern_feedback(
    feedback_id: Annotated[str, typer.Argument(help="Incident or review feedback ID.")],
    kind: Annotated[str, typer.Option("--kind", help="incident or review.")],
    summary: Annotated[str, typer.Option("--summary")],
    severity: Annotated[str, typer.Option("--severity", help="L1-L4.")],
    evidence: Annotated[list[str], typer.Option("--evidence")],
    action: Annotated[str, typer.Option("--action")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    scope: Annotated[list[str] | None, typer.Option("--scope")] = None,
    skill: Annotated[list[str] | None, typer.Option("--skill")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Feed incident or review learning back into Governance and Skills."""
    try:
        if kind not in FEEDBACK_KINDS:
            raise ValueError("Invalid feedback kind")
        root = find_project_root(directory)
        value = record_feedback(
            root,
            feedback_id,
            kind=kind,
            summary=summary,
            severity=severity,
            evidence=evidence,
            scopes=scope,
            skills=skill,
            action=action,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Feedback [cyan]{feedback_id}[/cyan] recorded (open).")


@govern_app.command("feedback-status")
def govern_feedback_status(
    feedback_id: Annotated[str, typer.Argument(help="Open feedback ID.")],
    status: Annotated[str, typer.Option("--status", help="addressed or dismissed.")],
    evidence: Annotated[str, typer.Option("--evidence")],
    actor: Annotated[str, typer.Option("--actor")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Resolve feedback without repeating or deleting the original observation."""
    try:
        root = find_project_root(directory)
        value = set_feedback_status(
            root,
            feedback_id,
            status=status,
            evidence=evidence,
            actor=actor,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Feedback [cyan]{feedback_id}[/cyan] is now {status}.")


@govern_app.command("coverage")
def govern_coverage(
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show Governance, Skill, quality, policy, contract, and feedback freshness."""
    try:
        root = find_project_root(directory)
        value = coverage(root)
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"Continuous coverage: [cyan]{value['status']}[/cyan]; "
            f"blockers={len(value['blockers'])}"
        )
        for blocker in value["blockers"]:
            console.print(f"  - {blocker}")


@change_app.command("contract")
def change_contract(
    contract_id: Annotated[str, typer.Argument(help="Stable contract ID.")],
    producer: Annotated[
        str, typer.Option("--producer", help="Producer repository ID.")
    ],
    consumer: Annotated[
        list[str], typer.Option("--consumer", help="Consumer repository ID.")
    ],
    kind: Annotated[
        str,
        typer.Option("--kind", help="API, event, schema, or another contract kind."),
    ],
    version: Annotated[str, typer.Option("--version")],
    source: Annotated[
        str, typer.Option("--source", help="Contract document or source reference.")
    ],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Version a producer/consumer contract in the active Change handoff."""
    try:
        root = find_project_root(directory)
        value = record_contract(
            root,
            contract_id,
            producer=producer,
            consumers=consumer,
            kind=kind,
            version=version,
            source=source,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"Contract [cyan]{contract_id}[/cyan] {version} recorded (proposed)."
        )


@change_app.command("contract-status")
def change_contract_status(
    contract_id: Annotated[str, typer.Argument(help="Active Change contract ID.")],
    status: Annotated[
        str,
        typer.Option(
            "--status", help="confirmed, implemented, or retired lifecycle state."
        ),
    ],
    evidence: Annotated[str, typer.Option("--evidence")],
    actor: Annotated[str, typer.Option("--actor")],
    directory: Annotated[Path, typer.Argument()] = Path("."),
    json_output: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Advance a versioned contract after producer/consumer review."""
    try:
        root = find_project_root(directory)
        value = set_contract_status(
            root,
            contract_id,
            status=status,
            evidence=evidence,
            actor=actor,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        console.print(f"Contract [cyan]{contract_id}[/cyan] is now {status}.")


@skill_app.command("create")
def skill_create(
    name: Annotated[str, typer.Argument(help="Project Skill name.")],
    description: Annotated[
        str,
        typer.Option(
            "--description",
            help="Discriminating description of what the Skill does and when it applies.",
        ),
    ],
    instructions: Annotated[
        str,
        typer.Option(
            "--instructions",
            help="Concise project-specific instructions for the Skill body.",
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Initialized Devora project directory.")
    ] = Path("."),
    force: Annotated[
        bool, typer.Option("--force", help="Replace an existing SKILL.md entry point.")
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Create a minimal project Skill for later dependency and scenario validation."""
    try:
        root = find_project_root(directory)
        value = create_skill(
            root,
            name,
            description=description,
            instructions=instructions,
            force=force,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Created Skill [cyan]{value['name']}[/cyan]; validate dependencies and scenarios next."
    )


@skill_app.command("list")
def skill_list(
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """List project Skills and show whether validation is current."""
    try:
        root = find_project_root(directory)
        value = {"project_root": str(root), "skills": list_skills(root)}
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    if not value["skills"]:
        console.print("No project Skills.")
        return
    for skill in value["skills"]:
        console.print(
            f"[cyan]{skill['name']:<24}[/cyan] {skill['status']:<12} "
            f"{skill.get('description') or skill.get('error', '')}"
        )


@skill_app.command("validate")
def skill_validate(
    name: Annotated[str, typer.Argument(help="Project Skill name.")],
    directory: Annotated[
        Path, typer.Argument(help="Project directory or a path inside it.")
    ] = Path("."),
    source: Annotated[
        str | None,
        typer.Option(
            "--source",
            help="Origin such as skill-creator, a repository URL, or a registry.",
        ),
    ] = None,
    revision: Annotated[
        str | None,
        typer.Option("--revision", help="Pinned source revision when applicable."),
    ] = None,
    governance_scope: Annotated[
        list[str] | None,
        typer.Option(
            "--scope",
            help="Governance scope dependency; repeat as needed.",
        ),
    ] = None,
    finding: Annotated[
        list[str] | None,
        typer.Option(
            "--finding",
            help="Finding dependency as scope/finding-id; repeat as needed.",
        ),
    ] = None,
    control: Annotated[
        list[str] | None,
        typer.Option(
            "--control",
            help="Control dependency as scope/control-id; repeat as needed.",
        ),
    ] = None,
    scenario: Annotated[
        list[str] | None,
        typer.Option(
            "--scenario",
            help="Required scenario as id=description; repeat as needed.",
        ),
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Validate a project Skill and record its current content digest."""
    try:
        scenario_definitions: dict[str, str] = {}
        for value in scenario or []:
            scenario_id, separator, description = value.partition("=")
            if not separator or not scenario_id or not description.strip():
                raise ValueError("Scenario must use id=description format")
            if scenario_id in scenario_definitions:
                raise ValueError(f"Scenario cannot be repeated: {scenario_id}")
            scenario_definitions[scenario_id] = description
        root = find_project_root(directory)
        value = validate_skill(
            root,
            name,
            source=source,
            revision=revision,
            governance_scopes=governance_scope,
            finding_dependencies=finding,
            control_dependencies=control,
            scenario_definitions=scenario_definitions,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Skill [cyan]{value['name']}[/cyan] is [green]{value['status']}[/green]."
    )


@skill_app.command("scenario")
def skill_scenario(
    name: Annotated[str, typer.Argument(help="Project Skill name.")],
    scenario_id: Annotated[str, typer.Argument(help="Declared scenario ID.")],
    result: Annotated[
        str,
        typer.Option("--result", help="passed, failed, or blocked."),
    ],
    evidence: Annotated[
        list[str],
        typer.Option(
            "--evidence", help="Observed scenario evidence; repeat as needed."
        ),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Initialized Devora project directory.")
    ] = Path("."),
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Record an observable Skill scenario result and recalculate activation."""
    try:
        if result not in SCENARIO_RESULTS:
            raise ValueError(
                "Scenario result must be one of: " + ", ".join(sorted(SCENARIO_RESULTS))
            )
        root = find_project_root(directory)
        value = record_skill_scenario(
            root,
            name,
            scenario_id,
            result=result,
            evidence=evidence,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Skill [cyan]{value['name']}[/cyan] is [green]{value['status']}[/green]."
    )


@skill_app.command("install")
def skill_install(
    source_path: Annotated[
        Path,
        typer.Argument(help="Reviewed local Skill directory, or its SKILL.md file."),
    ],
    directory: Annotated[
        Path, typer.Argument(help="Initialized Devora project directory.")
    ] = Path("."),
    source: Annotated[
        str | None,
        typer.Option(
            "--source",
            help="Original registry or repository URL for provenance.",
        ),
    ] = None,
    revision: Annotated[
        str | None,
        typer.Option("--revision", help="Pinned source revision or version."),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace an existing project Skill."),
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable JSON.")
    ] = False,
) -> None:
    """Install a locally reviewed existing Skill into `.devora/skills`."""
    try:
        root = find_project_root(directory)
        value = install_skill(
            root,
            source_path,
            source=source,
            revision=revision,
            force=force,
        )
    except (ValueError, OSError) as exc:
        _fail(exc)
    if json_output:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2))
        return
    console.print(
        f"Installed Skill [cyan]{value['name']}[/cyan] from "
        f"{value['source']} ({value.get('revision') or 'unversioned'})."
    )


@app.command("integrations")
def list_integrations() -> None:
    """List supported coding-agent integrations."""
    for key, integration in INTEGRATIONS.items():
        console.print(f"[cyan]{key:<10}[/cyan] {integration.display_name}")


@integration_app.command("list")
def integration_list() -> None:
    """List supported coding-agent integrations."""
    list_integrations()


@integration_app.command("upgrade")
def integration_upgrade(
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace modified generated adapter files."),
    ] = False,
) -> None:
    """Upgrade the active integration and shared Devora files."""
    try:
        options = read_project_options(directory)
        integration_key = options.get("integration")
        if not isinstance(integration_key, str) or not integration_key:
            raise ValueError(
                "No active integration. Run devora init or devora integration use."
            )
        result = install(
            directory,
            get_integration(integration_key),
            force=force,
            artifact_language=options.get("artifact_language"),
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        _fail(exc)
    console.print(
        f"Upgraded [cyan]{result.integration}[/cyan]: "
        f"{len(result.written)} written, {len(result.removed)} removed, "
        f"{len(result.preserved)} preserved."
    )


@integration_app.command("use")
def integration_use(
    name: Annotated[str, typer.Argument(help="Integration to activate.")],
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace conflicting generated adapter files."),
    ] = False,
) -> None:
    """Switch the project to another coding-agent integration."""
    try:
        options = read_project_options(directory)
        result = install(
            directory,
            get_integration(name),
            force=force,
            artifact_language=options.get("artifact_language"),
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        _fail(exc)
    console.print(
        f"Active integration: [cyan]{result.integration}[/cyan]. "
        f"Removed {len(result.removed)} obsolete files; "
        f"preserved {len(result.preserved)} modified files."
    )


@integration_app.command("uninstall")
def integration_uninstall(
    name: Annotated[str, typer.Argument(help="Integration to uninstall.")],
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
) -> None:
    """Remove unmodified files owned by one integration."""
    try:
        result = uninstall_integration(directory, get_integration(name))
    except (ValueError, OSError) as exc:
        _fail(exc)
    console.print(
        f"Uninstalled [cyan]{result.integration}[/cyan]: "
        f"{len(result.removed)} removed, {len(result.preserved)} modified files preserved."
    )
    if result.preserved:
        console.print(
            "[yellow]Preserved modified files:[/yellow]\n"
            + "\n".join(f"  - {path.as_posix()}" for path in result.preserved)
        )
