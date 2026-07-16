"""Install Devora workflow files into a target project."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .assets import asset_root
from .integrations import Integration
from .version import __version__


COMMANDS = (
    "project-context",
    "constitution",
    "specify",
    "clarify",
    "plan",
    "tasks",
    "analyze",
    "resolve",
    "implement",
    "review",
)

ARTIFACT_LANGUAGES = ("auto", "zh-CN", "en")


@dataclass(frozen=True)
class InstallResult:
    project_root: Path
    integration: str
    artifact_language: str
    written: tuple[Path, ...]
    unchanged: tuple[Path, ...]


class InstallConflictError(RuntimeError):
    def __init__(self, paths: list[Path]) -> None:
        self.paths = paths
        labels = "\n".join(f"  - {path.as_posix()}" for path in paths)
        super().__init__(
            "Refusing to overwrite modified Devora files:\n"
            f"{labels}\n"
            "Re-run with --force to replace them. The project constitution is never overwritten."
        )


def _quote_yaml(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _strip_frontmatter(content: str) -> tuple[dict[str, str], str]:
    if not content.startswith("---"):
        return {}, content
    parts = content.split("---", 2)
    if len(parts) < 3:
        return {}, content
    metadata: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip('"')
    return metadata, parts[2].lstrip("\n")


def _render_command(source: Path, integration: Integration) -> str:
    raw = source.read_text(encoding="utf-8")
    metadata, body = _strip_frontmatter(raw)
    replacements = {
        "__DEVORA_COMMAND_PROJECT_CONTEXT__": integration.invocation("project-context"),
        "__DEVORA_COMMAND_CONSTITUTION__": integration.invocation("constitution"),
        "__DEVORA_COMMAND_SPECIFY__": integration.invocation("specify"),
        "__DEVORA_COMMAND_CLARIFY__": integration.invocation("clarify"),
        "__DEVORA_COMMAND_PLAN__": integration.invocation("plan"),
        "__DEVORA_COMMAND_TASKS__": integration.invocation("tasks"),
        "__DEVORA_COMMAND_ANALYZE__": integration.invocation("analyze"),
        "__DEVORA_COMMAND_RESOLVE__": integration.invocation("resolve"),
        "__DEVORA_COMMAND_IMPLEMENT__": integration.invocation("implement"),
        "__DEVORA_COMMAND_REVIEW__": integration.invocation("review"),
    }
    for placeholder, value in replacements.items():
        body = body.replace(placeholder, value)

    if not integration.skills:
        frontmatter = "---\n"
        if metadata:
            for key, value in metadata.items():
                frontmatter += f"{key}: {value}\n"
        frontmatter += "---\n\n"
        return frontmatter + body

    command = source.stem
    name = f"devora-{command}"
    description = metadata.get("description", f"Devora {command} workflow")
    return (
        "---\n"
        f"name: {_quote_yaml(name)}\n"
        f"description: {_quote_yaml(description)}\n"
        f"compatibility: {_quote_yaml('Requires a Devora project with a .devora directory')}\n"
        "metadata:\n"
        f"  author: {_quote_yaml('devora')}\n"
        f"  source: {_quote_yaml('templates/commands/' + source.name)}\n"
        "---\n\n"
        f"{body}"
    )


def _render_openai_metadata(source: Path, integration: Integration) -> str:
    raw = source.read_text(encoding="utf-8")
    metadata, _ = _strip_frontmatter(raw)
    command = source.stem
    display_name = "Devora " + command.replace("-", " ").title()
    description = metadata.get("description", f"Run the Devora {command} workflow")
    invocation = integration.invocation(command)
    return (
        "interface:\n"
        f"  display_name: {_quote_yaml(display_name)}\n"
        f"  short_description: {_quote_yaml(description)}\n"
        f"  default_prompt: {_quote_yaml(f'Use {invocation} for this task.')}\n"
        "policy:\n"
        "  allow_implicit_invocation: true\n"
    )


def _ensure_inside(root: Path, destination: Path) -> None:
    root_resolved = root.resolve()
    try:
        destination.resolve().relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(
            f"Installation path escapes project root: {destination}"
        ) from exc

    current = root
    relative = destination.relative_to(root)
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise ValueError(
                f"Refusing to install through symlinked directory: {current}"
            )

    if destination.is_symlink():
        raise ValueError(f"Refusing to overwrite symlinked file: {destination}")


def _atomic_write(path: Path, content: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _installation_files(
    project_root: Path, integration: Integration, artifact_language: str
) -> dict[Path, tuple[bytes, int]]:
    assets = asset_root()
    planned: dict[Path, tuple[bytes, int]] = {}

    for source in sorted((assets / "templates").glob("*-template.md")):
        destination = project_root / ".devora" / "templates" / source.name
        planned[destination] = (source.read_bytes(), 0o644)

    for source in sorted((assets / "scripts" / "bash").glob("*.sh")):
        destination = project_root / ".devora" / "scripts" / "bash" / source.name
        planned[destination] = (source.read_bytes(), 0o755)

    for command in COMMANDS:
        source = assets / "templates" / "commands" / f"{command}.md"
        destination = project_root / integration.command_path(command)
        planned[destination] = (
            _render_command(source, integration).encode("utf-8"),
            0o644,
        )
        metadata_path = integration.metadata_path(command)
        if metadata_path is not None:
            planned[project_root / metadata_path] = (
                _render_openai_metadata(source, integration).encode("utf-8"),
                0o644,
            )

    init_options = {
        "version": 2,
        "integration": integration.key,
        "feature_numbering": "sequential",
        "artifact_language": artifact_language,
    }
    planned[project_root / ".devora" / "init-options.json"] = (
        (json.dumps(init_options, indent=2) + "\n").encode("utf-8"),
        0o644,
    )
    return planned


def install(
    project_root: Path,
    integration: Integration,
    *,
    force: bool = False,
    artifact_language: str | None = None,
) -> InstallResult:
    project_root = project_root.expanduser().resolve()
    project_root.mkdir(parents=True, exist_ok=True)
    if not project_root.is_dir():
        raise ValueError(f"Project path is not a directory: {project_root}")

    options_path = project_root / ".devora" / "init-options.json"
    if artifact_language is None and options_path.is_file():
        try:
            existing_options = json.loads(options_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            existing_options = {}
        artifact_language = existing_options.get("artifact_language", "auto")
    artifact_language = artifact_language or "auto"
    if artifact_language not in ARTIFACT_LANGUAGES:
        supported = ", ".join(ARTIFACT_LANGUAGES)
        raise ValueError(
            f"Unsupported artifact language {artifact_language!r}. Choose one of: {supported}"
        )

    planned = _installation_files(project_root, integration, artifact_language)
    constitution_source = asset_root() / "templates" / "constitution-template.md"
    constitution_path = project_root / ".devora" / "memory" / "constitution.md"
    if not constitution_path.exists():
        planned[constitution_path] = (constitution_source.read_bytes(), 0o644)

    conflicts: list[Path] = []
    unchanged: list[Path] = []
    for destination, (content, _) in planned.items():
        _ensure_inside(project_root, destination)
        if destination.exists():
            if not destination.is_file():
                conflicts.append(destination.relative_to(project_root))
            elif destination.read_bytes() == content:
                unchanged.append(destination.relative_to(project_root))
            elif not force:
                conflicts.append(destination.relative_to(project_root))

    if conflicts:
        raise InstallConflictError(conflicts)

    written: list[Path] = []
    for destination, (content, mode) in planned.items():
        relative = destination.relative_to(project_root)
        if relative in unchanged:
            continue
        _atomic_write(destination, content, mode)
        written.append(relative)

    tracked_files = {
        path.as_posix(): hashlib.sha256((project_root / path).read_bytes()).hexdigest()
        for path in sorted((*written, *unchanged), key=lambda item: item.as_posix())
        if (project_root / path).is_file()
    }
    manifest = {
        "schema_version": 1,
        "devora_version": __version__,
        "integration": integration.key,
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "files": tracked_files,
    }
    manifest_path = (
        project_root / ".devora" / "integrations" / f"{integration.key}.manifest.json"
    )
    _ensure_inside(project_root, manifest_path)
    _atomic_write(
        manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    )
    manifest_relative = manifest_path.relative_to(project_root)
    if manifest_relative not in written:
        written.append(manifest_relative)

    return InstallResult(
        project_root=project_root,
        integration=integration.key,
        artifact_language=artifact_language,
        written=tuple(written),
        unchanged=tuple(unchanged),
    )
