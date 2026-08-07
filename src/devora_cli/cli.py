"""Command-line entry point for Devora."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel

from .installer import (
    ARTIFACT_LANGUAGES,
    ROLES,
    SCRIPT_TYPES,
    InstallConflictError,
    install,
    read_init_options,
)
from .installer import (
    uninstall as uninstall_integration,
)
from .integrations import INTEGRATIONS, get_integration
from .version import __version__

app = typer.Typer(
    name="devora",
    help="Install project-aware, role-driven workflows for coding agents.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
integration_app = typer.Typer(
    help="List, upgrade, switch, or uninstall coding-agent integrations.",
    no_args_is_help=True,
)
role_app = typer.Typer(help="List or select a development role.", no_args_is_help=True)
app.add_typer(integration_app, name="integration")
app.add_typer(role_app, name="role")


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
    """Devora installs workflow instructions; your coding agent does the implementation."""


@app.command("init")
def init_project(
    directory: Annotated[
        Path,
        typer.Argument(help="Project directory to initialize."),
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
        typer.Option(
            "--force", help="Replace modified Devora-managed templates and commands."
        ),
    ] = False,
    language: Annotated[
        str | None,
        typer.Option(
            "--language",
            help="Artifact language: auto, zh-CN, or en. Existing choice is preserved when omitted.",
        ),
    ] = None,
    script_type: Annotated[
        str | None,
        typer.Option(
            "--script-type",
            help="Workflow script backend: py (default) or sh. Existing choice is preserved when omitted.",
        ),
    ] = None,
    role: Annotated[
        str | None,
        typer.Option(
            "--role", help="Development role: frontend, backend, or full-stack."
        ),
    ] = None,
) -> None:
    """Install Devora workflow files into a project."""
    try:
        selected = get_integration(integration)
        if language is not None and language not in ARTIFACT_LANGUAGES:
            supported = ", ".join(ARTIFACT_LANGUAGES)
            raise ValueError(
                f"Unsupported artifact language {language!r}. Choose one of: {supported}"
            )
        if script_type is not None and script_type not in SCRIPT_TYPES:
            supported = ", ".join(SCRIPT_TYPES)
            raise ValueError(
                f"Unsupported script type {script_type!r}. Choose one of: {supported}"
            )
        if role is not None and role not in ROLES:
            supported = ", ".join(ROLES)
            raise ValueError(f"Unsupported role {role!r}. Choose one of: {supported}")
        result = install(
            directory,
            selected,
            force=force,
            artifact_language=language,
            script_type=script_type,
            role=role,
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    command = selected.invocation("run")
    console.print(
        Panel.fit(
            f"Initialized [bold]{result.project_root}[/bold]\n"
            f"Integration: [cyan]{selected.display_name}[/cyan]\n"
            f"Artifact language: [cyan]{result.artifact_language}[/cyan]\n"
            f"Script backend: [cyan]{result.script_type}[/cyan]\n"
            f"Development role: [cyan]{result.role}[/cyan]\n"
            f"Written: {len(result.written)}  Unchanged: {len(result.unchanged)}  "
            f"Removed: {len(result.removed)}\n\n"
            f"Start or continue development:\n[green]{command}[/green]",
            title="Devora ready",
        )
    )
    if result.preserved:
        console.print(
            "[yellow]Preserved modified files:[/yellow]\n"
            + "\n".join(f"  - {path.as_posix()}" for path in result.preserved)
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


@role_app.command("list")
def role_list() -> None:
    """List built-in development roles."""
    for role in ROLES:
        console.print(role)


@role_app.command("current")
def role_current(
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
) -> None:
    """Show the project's active development role."""
    try:
        role = read_init_options(directory).get("role")
        if role not in ROLES:
            raise ValueError(
                "No valid development role. Run devora init --role <role>."
            )
    except (ValueError, OSError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(str(role))


@role_app.command("use")
def role_use(
    name: Annotated[str, typer.Argument(help="Role to activate.")],
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
) -> None:
    """Select the development role used by the workflow."""
    try:
        options = read_init_options(directory)
        integration_key = options.get("integration")
        if not isinstance(integration_key, str) or not integration_key:
            raise ValueError("No active integration. Run devora init first.")
        result = install(
            directory,
            get_integration(integration_key),
            artifact_language=options.get("artifact_language"),
            script_type=options.get("script_type"),
            role=name,
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Active role: [cyan]{result.role}[/cyan].")


@integration_app.command("upgrade")
def integration_upgrade(
    directory: Annotated[
        Path, typer.Argument(help="Initialized project directory.")
    ] = Path("."),
    force: Annotated[
        bool,
        typer.Option("--force", help="Replace modified Devora-managed files."),
    ] = False,
) -> None:
    """Upgrade the active integration and shared workflow files."""
    try:
        options = read_init_options(directory)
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
            script_type=options.get("script_type"),
            role=options.get("role"),
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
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
        typer.Option("--force", help="Replace conflicting managed files."),
    ] = False,
) -> None:
    """Switch the project to another coding-agent integration."""
    try:
        options = read_init_options(directory)
        result = install(
            directory,
            get_integration(name),
            force=force,
            artifact_language=options.get("artifact_language"),
            script_type=options.get("script_type"),
            role=options.get("role"),
        )
    except (ValueError, InstallConflictError, OSError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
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
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(
        f"Uninstalled [cyan]{result.integration}[/cyan]: "
        f"{len(result.removed)} removed, {len(result.preserved)} modified files preserved."
    )
    if result.preserved:
        console.print(
            "[yellow]Preserved modified files:[/yellow]\n"
            + "\n".join(f"  - {path.as_posix()}" for path in result.preserved)
        )
