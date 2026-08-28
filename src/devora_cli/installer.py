"""Install Devora project context and coding-agent adapters."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from .assets import asset_root
from .integrations import Integration, get_integration
from .project import load_state, new_state, write_state

COMMANDS = ("run", "design", "build", "review")
ARTIFACT_LANGUAGES = ("auto", "zh-CN", "en")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
PRE_V2_MARKERS = (
    Path(".devora/init-options.json"),
    Path(".devora/change.json"),
    Path(".devora/integrations"),
    Path(".devora/custom"),
    Path(".devora/roles"),
    Path(".devora/scripts"),
    Path(".devora/templates"),
)


@dataclass(frozen=True)
class InstallResult:
    project_root: Path
    integration: str
    artifact_language: str
    written: tuple[Path, ...]
    unchanged: tuple[Path, ...]
    removed: tuple[Path, ...]
    preserved: tuple[Path, ...]


@dataclass(frozen=True)
class UninstallResult:
    project_root: Path
    integration: str
    removed: tuple[Path, ...]
    preserved: tuple[Path, ...]


class InstallConflictError(RuntimeError):
    def __init__(self, paths: list[Path]) -> None:
        self.paths = paths
        labels = "\n".join(f"  - {path.as_posix()}" for path in paths)
        super().__init__(
            "Refusing to overwrite modified or untracked Devora files:\n"
            f"{labels}\n"
            "Re-run with --force to replace generated adapter files. "
            "Project context is always preserved."
        )


class DevoraStateError(ValueError):
    """Invalid persisted Devora installation state."""


def _hash_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _quote_yaml(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _decode_frontmatter_scalar(value: str, *, source: Path, line: int) -> str:
    value = value.strip()
    if not value:
        return ""
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid quoted frontmatter value in {source}:{line}: {exc.msg}"
            ) from exc
        if not isinstance(decoded, str):
            raise ValueError(f"Frontmatter value must be text in {source}:{line}")
        return decoded
    if value.startswith("'"):
        if len(value) < 2 or not value.endswith("'"):
            raise ValueError(f"Invalid quoted frontmatter value in {source}:{line}")
        return value[1:-1].replace("''", "'")
    return value


def _strip_frontmatter(content: str, *, source: Path) -> tuple[dict[str, str], str]:
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return {}, content

    closing_index: int | None = None
    for index, line in enumerate(lines[1:], start=1):
        if line.rstrip("\r\n") == "---":
            closing_index = index
            break
    if closing_index is None:
        raise ValueError(f"Unclosed YAML frontmatter in {source}")

    metadata: dict[str, str] = {}
    for index, line in enumerate(lines[1:closing_index], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Invalid frontmatter entry in {source}:{index}")
        key, raw_value = line.split(":", 1)
        key = key.strip()
        if not key or key in metadata:
            raise ValueError(
                f"Invalid or duplicate frontmatter key in {source}:{index}"
            )
        metadata[key] = _decode_frontmatter_scalar(raw_value, source=source, line=index)
    return metadata, "".join(lines[closing_index + 1 :]).lstrip("\r\n")


def _render_command(source: Path, integration: Integration) -> str:
    raw = source.read_text(encoding="utf-8")
    metadata, body = _strip_frontmatter(raw, source=source)
    for command in COMMANDS:
        placeholder = f"__DEVORA_COMMAND_{command.upper().replace('-', '_')}__"
        body = body.replace(placeholder, integration.invocation(command))

    if not integration.skills:
        if not integration.include_frontmatter:
            return body
        frontmatter = "---\n"
        for key, value in metadata.items():
            frontmatter += f"{key}: {_quote_yaml(value)}\n"
        return frontmatter + "---\n\n" + body

    command = source.stem
    name = "devora" if command == "run" else f"devora-{command}"
    description = metadata.get("description", f"Devora {command} workflow")
    return (
        "---\n"
        f"name: {_quote_yaml(name)}\n"
        f"description: {_quote_yaml(description)}\n"
        "---\n\n"
        f"{body}"
    )


def _render_openai_metadata(source: Path, integration: Integration) -> str:
    command = source.stem
    display_name = "Devora" if command == "run" else "Devora " + command.title()
    descriptions = {
        "run": "Handle a development task with project-aware Devora context.",
        "design": "Clarify and design an implementation-ready change.",
        "build": "Implement and validate an active change.",
        "review": "Review risk, evidence, and release readiness.",
    }
    invocation = integration.invocation(command)
    return (
        "interface:\n"
        f"  display_name: {_quote_yaml(display_name)}\n"
        f"  short_description: {_quote_yaml(descriptions[command])}\n"
        f"  default_prompt: {_quote_yaml(f'Use {invocation} to handle this development task.')}\n"
        "policy:\n"
        "  allow_implicit_invocation: true\n"
    )


def _safe_relative(raw_path: str | Path) -> Path:
    raw_text = str(raw_path)
    windows_path = PureWindowsPath(raw_text)
    if "\\" in raw_text or windows_path.is_absolute() or windows_path.drive:
        raise DevoraStateError(f"Unsafe installation path: {raw_path}")
    path = Path(raw_path)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise DevoraStateError(f"Unsafe installation path: {path}")
    normalized = Path(*[part for part in path.parts if part not in ("", ".")])
    if not normalized.parts:
        raise DevoraStateError(f"Unsafe installation path: {path}")
    return normalized


def _ensure_inside(root: Path, destination: Path) -> None:
    try:
        destination.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise DevoraStateError(
            f"Installation path escapes project root: {destination}"
        ) from exc

    current = root
    for part in destination.relative_to(root).parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise DevoraStateError(
                f"Refusing to access through symlinked directory: {current}"
            )
    if destination.is_symlink():
        raise DevoraStateError(f"Refusing to access symlinked file: {destination}")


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


def _reject_pre_v2_project(project_root: Path) -> None:
    markers = [path for path in PRE_V2_MARKERS if (project_root / path).exists()]
    if markers:
        labels = ", ".join(path.as_posix() for path in markers)
        raise DevoraStateError(
            "This is a pre-v2 Devora project and automatic migration is not supported. "
            f"Pre-v2 markers: {labels}. Initialize v2 from a clean .devora directory."
        )


def read_project_options(project_root: Path) -> dict[str, Any]:
    """Read lifecycle options from an initialized v2 project."""
    root = project_root.expanduser().resolve()
    state = load_state(root)
    return {
        "integration": state.get("integration"),
        "artifact_language": state.get("artifact_language", "auto"),
    }


def _validate_hashes(value: object, *, source: Path) -> dict[str, str]:
    if not isinstance(value, dict):
        raise DevoraStateError(f"Invalid installed file state: {source}")
    result: dict[str, str] = {}
    for raw_relative, digest in value.items():
        if not isinstance(raw_relative, str) or not isinstance(digest, str):
            raise DevoraStateError(f"Invalid installed file entry: {source}")
        relative = _safe_relative(raw_relative)
        if not HASH_RE.fullmatch(digest):
            raise DevoraStateError(
                f"Invalid installed file hash for {relative.as_posix()}: {source}"
            )
        result[relative.as_posix()] = digest
    return result


def _installed_files(
    project_root: Path, state: dict[str, Any], owner: str
) -> dict[str, str]:
    install_state = state.get("install", {})
    if not isinstance(install_state, dict):
        raise DevoraStateError("Invalid install data in .devora/state.json")
    entry = install_state.get(owner)
    if entry is None:
        return {}
    if not isinstance(entry, dict):
        raise DevoraStateError(f"Invalid install owner {owner!r} in state.json")
    return _validate_hashes(
        entry.get("files"), source=project_root / ".devora" / "state.json"
    )


def _core_files(project_root: Path) -> dict[Path, tuple[bytes, int]]:
    assets = asset_root() / "templates"
    planned: dict[Path, tuple[bytes, int]] = {
        project_root / ".devora" / "project.md": (
            (assets / "artifacts" / "project.md").read_bytes(),
            0o644,
        )
    }
    for source in sorted((assets / "context").glob("*.md")):
        planned[project_root / ".devora" / "context" / source.name] = (
            source.read_bytes(),
            0o644,
        )
    for relative in (
        Path(".devora/skills/.gitkeep"),
        Path(".devora/changes/history/.gitkeep"),
    ):
        planned[project_root / relative] = (b"", 0o644)
    return planned


def _integration_files(
    project_root: Path, integration: Integration
) -> dict[Path, tuple[bytes, int]]:
    commands = asset_root() / "templates" / "commands"
    planned: dict[Path, tuple[bytes, int]] = {}
    for command in COMMANDS:
        source = commands / f"{command}.md"
        planned[project_root / integration.command_path(command)] = (
            _render_command(source, integration).encode("utf-8"),
            0o644,
        )
        metadata_path = integration.metadata_path(command)
        if metadata_path is not None:
            planned[project_root / metadata_path] = (
                _render_openai_metadata(source, integration).encode("utf-8"),
                0o644,
            )
    return planned


def _find_conflicts(
    project_root: Path,
    planned: dict[Path, tuple[bytes, int]],
    prior: dict[str, str],
    *,
    force: bool,
    protected: set[str],
) -> tuple[list[Path], list[Path], list[Path]]:
    conflicts: list[Path] = []
    unchanged: list[Path] = []
    preserved: list[Path] = []
    planned_names = {
        destination.relative_to(project_root).as_posix() for destination in planned
    }
    for raw_relative in prior:
        if raw_relative not in planned_names:
            relative = _safe_relative(raw_relative)
            _ensure_inside(project_root, project_root / relative)

    for destination, (content, _) in planned.items():
        _ensure_inside(project_root, destination)
        relative = destination.relative_to(project_root)
        label = relative.as_posix()
        if not destination.exists():
            continue
        if not destination.is_file():
            conflicts.append(relative)
            continue
        if destination.read_bytes() == content:
            unchanged.append(relative)
            continue
        previous_hash = prior.get(label)
        if label in protected:
            preserved.append(relative)
        elif force:
            continue
        elif previous_hash is None:
            conflicts.append(relative)
        elif _hash_file(destination) != previous_hash:
            preserved.append(relative)
    return sorted(conflicts, key=lambda path: path.as_posix()), unchanged, preserved


def _apply_plan(
    project_root: Path,
    planned: dict[Path, tuple[bytes, int]],
    prior: dict[str, str],
    *,
    force: bool,
    protected: set[str],
) -> tuple[list[Path], list[Path], list[Path], list[Path]]:
    conflicts, unchanged, preserved_planned = _find_conflicts(
        project_root, planned, prior, force=force, protected=protected
    )
    if conflicts:
        raise InstallConflictError(conflicts)

    written: list[Path] = []
    preserved_names = {path.as_posix() for path in preserved_planned}
    unchanged_names = {path.as_posix() for path in unchanged}
    for destination, (content, mode) in planned.items():
        relative = destination.relative_to(project_root)
        if relative.as_posix() in preserved_names | unchanged_names:
            continue
        _atomic_write(destination, content, mode)
        written.append(relative)

    planned_names = {
        destination.relative_to(project_root).as_posix() for destination in planned
    }
    removed: list[Path] = []
    preserved = list(preserved_planned)
    for raw_relative, old_hash in prior.items():
        if raw_relative in planned_names:
            continue
        relative = _safe_relative(raw_relative)
        destination = project_root / relative
        _ensure_inside(project_root, destination)
        if not destination.exists():
            continue
        if destination.is_file() and _hash_file(destination) == old_hash:
            destination.unlink()
            removed.append(relative)
        else:
            preserved.append(relative)
    return written, unchanged, removed, preserved


def _is_integration_file(relative: Path, integration: Integration) -> bool:
    try:
        relative.relative_to(integration.command_root)
    except ValueError:
        return False
    return True


def _remove_integration_files(
    project_root: Path, state: dict[str, Any], integration: Integration
) -> UninstallResult:
    tracked = _installed_files(project_root, state, integration.key)
    removed: list[Path] = []
    preserved: list[Path] = []
    for raw_relative, digest in tracked.items():
        relative = _safe_relative(raw_relative)
        if not _is_integration_file(relative, integration):
            continue
        destination = project_root / relative
        _ensure_inside(project_root, destination)
        if not destination.exists():
            continue
        if destination.is_file() and _hash_file(destination) == digest:
            destination.unlink()
            removed.append(relative)
        else:
            preserved.append(relative)
    install_state = state.setdefault("install", {})
    if isinstance(install_state, dict):
        install_state.pop(integration.key, None)
    return UninstallResult(
        project_root=project_root,
        integration=integration.key,
        removed=tuple(removed),
        preserved=tuple(preserved),
    )


def _tracked_hashes(
    project_root: Path,
    planned: dict[Path, tuple[bytes, int]],
    preserved: set[str],
) -> dict[str, str]:
    result: dict[str, str] = {}
    for destination, (content, _) in sorted(
        planned.items(), key=lambda item: item[0].as_posix()
    ):
        relative = destination.relative_to(project_root).as_posix()
        if relative in preserved and destination.is_file():
            continue
        result[relative] = _hash_bytes(content)
    return result


def _record_install(state: dict[str, Any], owner: str, files: dict[str, str]) -> None:
    install_state = state.setdefault("install", {})
    if not isinstance(install_state, dict):
        raise DevoraStateError("Invalid install data in .devora/state.json")
    install_state[owner] = {
        "installed_at": datetime.now(UTC).isoformat(),
        "files": files,
    }


def uninstall(project_root: Path, integration: Integration) -> UninstallResult:
    """Remove unmodified files owned by one coding-agent adapter."""
    root = project_root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project path is not a directory: {root}")
    state = load_state(root)
    result = _remove_integration_files(root, state, integration)
    if state.get("integration") == integration.key:
        state["integration"] = None
    write_state(root, state)
    return result


def install(
    project_root: Path,
    integration: Integration,
    *,
    force: bool = False,
    artifact_language: str | None = None,
) -> InstallResult:
    """Initialize or upgrade a Devora v2 project."""
    root = project_root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError(f"Project path is not a directory: {root}")

    state = load_state(root, required=False)
    if not state:
        _reject_pre_v2_project(root)
        state = new_state(
            integration=None,
            artifact_language=artifact_language or "auto",
        )

    language = artifact_language or state.get("artifact_language", "auto")
    if not isinstance(language, str) or language not in ARTIFACT_LANGUAGES:
        supported = ", ".join(ARTIFACT_LANGUAGES)
        raise ValueError(
            f"Unsupported artifact language {language!r}. Choose one of: {supported}"
        )

    previous_key = state.get("integration")
    prior_core = _installed_files(root, state, "core")
    prior_integration = _installed_files(root, state, integration.key)
    core = _core_files(root)
    adapter = _integration_files(root, integration)
    combined = {**core, **adapter}
    combined_prior = {**prior_core, **prior_integration}
    protected = {
        path.relative_to(root).as_posix() for path in core if path.name != ".gitkeep"
    }
    conflicts, _, _ = _find_conflicts(
        root,
        combined,
        combined_prior,
        force=force,
        protected=protected,
    )
    if conflicts:
        raise InstallConflictError(conflicts)

    switched_removed: list[Path] = []
    switched_preserved: list[Path] = []
    if isinstance(previous_key, str) and previous_key != integration.key:
        previous = get_integration(previous_key)
        switch_result = _remove_integration_files(root, state, previous)
        switched_removed.extend(switch_result.removed)
        switched_preserved.extend(switch_result.preserved)

    written, unchanged, removed, preserved = _apply_plan(
        root,
        combined,
        combined_prior,
        force=force,
        protected=protected,
    )
    preserved_names = {path.as_posix() for path in preserved}
    _record_install(state, "core", _tracked_hashes(root, core, preserved_names))
    _record_install(
        state, integration.key, _tracked_hashes(root, adapter, preserved_names)
    )
    state["integration"] = integration.key
    state["artifact_language"] = language
    write_state(root, state)
    written.append(Path(".devora/state.json"))

    return InstallResult(
        project_root=root,
        integration=integration.key,
        artifact_language=language,
        written=tuple(dict.fromkeys(written)),
        unchanged=tuple(unchanged),
        removed=tuple(dict.fromkeys((*switched_removed, *removed))),
        preserved=tuple(dict.fromkeys((*switched_preserved, *preserved))),
    )
