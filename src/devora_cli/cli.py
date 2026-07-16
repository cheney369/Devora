"""Command-line entry point for Devora."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel

from .installer import ARTIFACT_LANGUAGES, InstallConflictError, install
from .integrations import INTEGRATIONS, get_integration
from .version import __version__


app = typer.Typer(
    name="devora",
    help="Install project-aware spec-driven workflows for coding agents.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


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
            help="Coding-agent integration: codex, claude, or generic.",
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
) -> None:
    """Install Devora workflow files into a project."""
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
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    command = selected.invocation("project-context")
    console.print(
        Panel.fit(
            f"Initialized [bold]{result.project_root}[/bold]\n"
            f"Integration: [cyan]{selected.display_name}[/cyan]\n"
            f"Artifact language: [cyan]{result.artifact_language}[/cyan]\n"
            f"Written: {len(result.written)}  Unchanged: {len(result.unchanged)}\n\n"
            f"Optional first step for an existing project:\n[green]{command}[/green]",
            title="Devora ready",
        )
    )


@app.command("integrations")
def list_integrations() -> None:
    """List supported coding-agent integrations."""
    for key, integration in INTEGRATIONS.items():
        console.print(f"[cyan]{key:<10}[/cyan] {integration.display_name}")
