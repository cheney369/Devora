"""Install and manage Devora workflow files in a target project."""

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
SCRIPT_TYPES = ("py", "sh")
MANIFEST_SCHEMA_VERSION = 2
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

SCRIPT_NAMES = {
    "CREATE_FEATURE": ("create_new_feature.py", "create-new-feature.sh"),
    "CHECK_PREREQUISITES": (
        "check_prerequisites.py",
        "check-prerequisites.sh",
    ),
    "SETUP_PLAN": ("setup_plan.py", "setup-plan.sh"),
    "SETUP_TASKS": ("setup_tasks.py", "setup-tasks.sh"),
    "SETUP_REVIEW": ("setup_review.py", "setup-review.sh"),
}


@dataclass(frozen=True)
class InstallResult:
    project_root: Path
    integration: str
    artifact_language: str
    script_type: str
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
            "Re-run with --force to replace them. The project constitution is never overwritten."
        )


class DevoraStateError(ValueError):
    """Invalid persisted Devora state or manifest data."""


def _hash_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _quote_yaml(value: str) -> str:
    # JSON double-quoted strings are valid YAML and correctly escape controls/newlines.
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


def _script_invocations(script_type: str) -> dict[str, str]:
    if script_type not in SCRIPT_TYPES:
        supported = ", ".join(SCRIPT_TYPES)
        raise ValueError(
            f"Unsupported script type {script_type!r}. Choose one of: {supported}"
        )
    invocations: dict[str, str] = {}
    for key, (python_name, bash_name) in SCRIPT_NAMES.items():
        if script_type == "py":
            value = f"python .devora/scripts/python/{python_name}"
        else:
            value = f"bash .devora/scripts/bash/{bash_name}"
        invocations[f"__DEVORA_SCRIPT_{key}__"] = value
    return invocations


def _render_command(source: Path, integration: Integration, script_type: str) -> str:
    raw = source.read_text(encoding="utf-8")
    metadata, body = _strip_frontmatter(raw, source=source)
    replacements = {
        **{
            f"__DEVORA_COMMAND_{command.upper().replace('-', '_')}__": (
                integration.invocation(command)
            )
            for command in COMMANDS
        },
        **_script_invocations(script_type),
    }
    for placeholder, value in replacements.items():
        body = body.replace(placeholder, value)

    if not integration.skills:
        if not integration.include_frontmatter:
            return body
        frontmatter = "---\n"
        for key, value in metadata.items():
            frontmatter += f"{key}: {_quote_yaml(value)}\n"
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
    metadata, _ = _strip_frontmatter(raw, source=source)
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


def _safe_relative(raw_path: str | Path) -> Path:
    raw_text = str(raw_path)
    windows_path = PureWindowsPath(raw_text)
    if "\\" in raw_text or windows_path.is_absolute() or windows_path.drive:
        raise ValueError(f"Unsafe manifest path: {raw_path}")
    path = Path(raw_path)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError(f"Unsafe manifest path: {path}")
    normalized = Path(*[part for part in path.parts if part not in ("", ".")])
    if not normalized.parts:
        raise ValueError(f"Unsafe manifest path: {path}")
    return normalized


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
                f"Refusing to access through symlinked directory: {current}"
            )
    if destination.is_symlink():
        raise ValueError(f"Refusing to access symlinked file: {destination}")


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


def _load_options(project_root: Path) -> dict[str, Any]:
    path = project_root / ".devora" / "init-options.json"
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Invalid Devora initialization options: {path}: {exc}"
        ) from exc
    if not isinstance(value, dict):
        raise DevoraStateError(f"Invalid Devora initialization options: {path}")
    return value


def read_init_options(project_root: Path) -> dict[str, Any]:
    """Read validated initialization options for CLI lifecycle commands."""
    return _load_options(project_root.expanduser().resolve())


def _manifest_path(project_root: Path, owner: str) -> Path:
    return project_root / ".devora" / "integrations" / f"{owner}.manifest.json"


def _load_manifest(project_root: Path, owner: str) -> dict[str, str]:
    path = _manifest_path(project_root, owner)
    if not path.is_file():
        return {}
    _ensure_inside(project_root, path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid Devora manifest: {path}: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict):
        raise DevoraStateError(f"Invalid Devora manifest structure: {path}")
    schema_version = value.get("schema_version")
    if schema_version not in (1, MANIFEST_SCHEMA_VERSION):
        raise DevoraStateError(
            f"Unsupported Devora manifest schema {schema_version!r}: {path}"
        )
    if schema_version == MANIFEST_SCHEMA_VERSION and value.get("owner") != owner:
        raise DevoraStateError(f"Devora manifest owner mismatch for {owner!r}: {path}")

    files: dict[str, str] = {}
    for raw_relative, digest in value["files"].items():
        if not isinstance(raw_relative, str) or not isinstance(digest, str):
            raise DevoraStateError(f"Invalid Devora manifest entry: {path}")
        relative = _safe_relative(raw_relative)
        if not HASH_RE.fullmatch(digest):
            raise ValueError(
                f"Invalid Devora manifest hash for {relative.as_posix()}: {path}"
            )
        files[relative.as_posix()] = digest
    return files


def _is_integration_file(relative: Path, integration: Integration) -> bool:
    try:
        relative.relative_to(integration.command_root)
    except ValueError:
        return False
    return True


def _prior_files(
    project_root: Path, integration: Integration
) -> tuple[dict[str, str], dict[str, str]]:
    core = _load_manifest(project_root, "core")
    integration_files = _load_manifest(project_root, integration.key)
    if core:
        return core, integration_files

    # Migrate the 0.3 combined manifest in memory. Constitution becomes user-owned.
    migrated_core: dict[str, str] = {}
    migrated_integration: dict[str, str] = {}
    for raw_relative, digest in integration_files.items():
        relative = _safe_relative(raw_relative)
        if _is_integration_file(relative, integration):
            migrated_integration[relative.as_posix()] = digest
        elif relative.as_posix() != ".devora/memory/constitution.md":
            migrated_core[relative.as_posix()] = digest
    return migrated_core, migrated_integration


def _core_files(
    project_root: Path,
    integration: Integration,
    artifact_language: str,
    script_type: str,
) -> dict[Path, tuple[bytes, int]]:
    assets = asset_root()
    planned: dict[Path, tuple[bytes, int]] = {}
    for source in sorted((assets / "templates").glob("*-template.md")):
        destination = project_root / ".devora" / "templates" / source.name
        planned[destination] = (source.read_bytes(), 0o644)

    for folder, extension, mode in (
        ("python", "*.py", 0o755),
        ("bash", "*.sh", 0o755),
    ):
        for source in sorted((assets / "scripts" / folder).glob(extension)):
            destination = project_root / ".devora" / "scripts" / folder / source.name
            planned[destination] = (source.read_bytes(), mode)

    init_options = {
        "version": 3,
        "integration": integration.key,
        "feature_numbering": "sequential",
        "artifact_language": artifact_language,
        "script_type": script_type,
    }
    planned[project_root / ".devora" / "init-options.json"] = (
        (json.dumps(init_options, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        0o644,
    )
    return planned


def _integration_files(
    project_root: Path, integration: Integration, script_type: str
) -> dict[Path, tuple[bytes, int]]:
    assets = asset_root()
    planned: dict[Path, tuple[bytes, int]] = {}
    for command in COMMANDS:
        source = assets / "templates" / "commands" / f"{command}.md"
        destination = project_root / integration.command_path(command)
        planned[destination] = (
            _render_command(source, integration, script_type).encode("utf-8"),
            0o644,
        )
        metadata_path = integration.metadata_path(command)
        if metadata_path is not None:
            planned[project_root / metadata_path] = (
                _render_openai_metadata(source, integration).encode("utf-8"),
                0o644,
            )
    return planned


def _apply_plan(
    project_root: Path,
    planned: dict[Path, tuple[bytes, int]],
    prior: dict[str, str],
    *,
    force: bool,
) -> tuple[list[Path], list[Path], list[Path], list[Path]]:
    conflicts, unchanged, preserved_planned = _find_conflicts(
        project_root, planned, prior, force=force
    )
    if conflicts:
        raise InstallConflictError(conflicts)

    written: list[Path] = []
    for destination, (content, mode) in planned.items():
        relative = destination.relative_to(project_root)
        if relative in unchanged or relative in preserved_planned:
            continue
        _atomic_write(destination, content, mode)
        written.append(relative)

    planned_names = {
        destination.relative_to(project_root).as_posix() for destination in planned
    }
    removed: list[Path] = []
    preserved: list[Path] = list(preserved_planned)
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


def _find_conflicts(
    project_root: Path,
    planned: dict[Path, tuple[bytes, int]],
    prior: dict[str, str],
    *,
    force: bool,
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
        if not destination.exists():
            continue
        if not destination.is_file():
            conflicts.append(relative)
            continue
        if destination.read_bytes() == content:
            unchanged.append(relative)
            continue
        previous_hash = prior.get(relative.as_posix())
        if force:
            continue
        if previous_hash is None:
            conflicts.append(relative)
        elif _hash_file(destination) != previous_hash:
            if relative.as_posix() == ".devora/init-options.json":
                conflicts.append(relative)
            else:
                preserved.append(relative)
    if conflicts:
        conflicts = sorted(conflicts, key=lambda path: path.as_posix())
    return conflicts, unchanged, preserved


def _write_manifest(
    project_root: Path,
    owner: str,
    planned: dict[Path, tuple[bytes, int]],
    *,
    integration: str | None = None,
) -> Path:
    tracked = {
        destination.relative_to(project_root).as_posix(): _hash_bytes(content)
        for destination, (content, _) in sorted(
            planned.items(), key=lambda item: item[0].as_posix()
        )
    }
    return _write_manifest_hashes(
        project_root,
        owner,
        tracked,
        integration=integration,
    )


def _write_manifest_hashes(
    project_root: Path,
    owner: str,
    tracked: dict[str, str],
    *,
    integration: str | None = None,
) -> Path:
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "devora_version": __version__,
        "owner": owner,
        "integration": integration,
        "installed_at": datetime.now(UTC).isoformat(),
        "files": tracked,
    }
    path = _manifest_path(project_root, owner)
    _ensure_inside(project_root, path)
    _atomic_write(
        path,
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    return path.relative_to(project_root)


def _remove_integration_files(
    project_root: Path, integration: Integration
) -> UninstallResult:
    tracked = _load_manifest(project_root, integration.key)
    candidates: list[tuple[Path, str]] = []
    for raw_relative, digest in tracked.items():
        relative = _safe_relative(raw_relative)
        if _is_integration_file(relative, integration):
            _ensure_inside(project_root, project_root / relative)
            candidates.append((relative, digest))
    manifest_path = _manifest_path(project_root, integration.key)
    if manifest_path.exists():
        _ensure_inside(project_root, manifest_path)

    removed: list[Path] = []
    preserved: list[Path] = []
    for relative, digest in candidates:
        destination = project_root / relative
        if not destination.exists():
            continue
        if destination.is_file() and _hash_file(destination) == digest:
            destination.unlink()
            removed.append(relative)
        else:
            preserved.append(relative)

    if manifest_path.exists():
        manifest_path.unlink()
        removed.append(manifest_path.relative_to(project_root))
    return UninstallResult(
        project_root=project_root,
        integration=integration.key,
        removed=tuple(removed),
        preserved=tuple(preserved),
    )


def uninstall(project_root: Path, integration: Integration) -> UninstallResult:
    """Remove unmodified files owned by one integration and preserve customizations."""
    root = project_root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project path is not a directory: {root}")
    core_manifest_exists = _manifest_path(root, "core").is_file()
    _load_manifest(root, "core")
    legacy_core, _ = _prior_files(root, integration)
    result = _remove_integration_files(root, integration)

    options = _load_options(root)
    if options.get("integration") == integration.key:
        options["integration"] = None
        options_path = root / ".devora" / "init-options.json"
        _ensure_inside(root, options_path)
        _atomic_write(
            options_path,
            (json.dumps(options, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
        core_manifest_path = _manifest_path(root, "core")
        if core_manifest_path.is_file():
            core_value = json.loads(core_manifest_path.read_text(encoding="utf-8"))
            files = core_value.get("files", {})
            if ".devora/init-options.json" in files:
                files[".devora/init-options.json"] = _hash_file(options_path)
                _atomic_write(
                    core_manifest_path,
                    (
                        json.dumps(core_value, ensure_ascii=False, indent=2) + "\n"
                    ).encode("utf-8"),
                )
        elif legacy_core and not core_manifest_exists:
            legacy_core[".devora/init-options.json"] = _hash_file(options_path)
            remaining = {
                relative: digest
                for relative, digest in legacy_core.items()
                if (root / _safe_relative(relative)).is_file()
            }
            _write_manifest_hashes(root, "core", remaining)
    return result


def install(
    project_root: Path,
    integration: Integration,
    *,
    force: bool = False,
    artifact_language: str | None = None,
    script_type: str | None = None,
) -> InstallResult:
    project_root = project_root.expanduser().resolve()
    project_root.mkdir(parents=True, exist_ok=True)
    if not project_root.is_dir():
        raise ValueError(f"Project path is not a directory: {project_root}")

    existing_options = _load_options(project_root)
    if artifact_language is None:
        configured_language = existing_options.get("artifact_language", "auto")
        artifact_language = (
            configured_language if isinstance(configured_language, str) else "auto"
        )
    artifact_language = artifact_language or "auto"
    if artifact_language not in ARTIFACT_LANGUAGES:
        supported = ", ".join(ARTIFACT_LANGUAGES)
        raise ValueError(
            f"Unsupported artifact language {artifact_language!r}. Choose one of: {supported}"
        )

    if script_type is None:
        configured_script = existing_options.get("script_type", "py")
        script_type = configured_script if isinstance(configured_script, str) else "py"
    script_type = script_type or "py"
    if script_type not in SCRIPT_TYPES:
        supported = ", ".join(SCRIPT_TYPES)
        raise ValueError(
            f"Unsupported script type {script_type!r}. Choose one of: {supported}"
        )

    previous_key = existing_options.get("integration")
    prior_core, prior_integration = _prior_files(project_root, integration)
    if (
        not prior_core
        and isinstance(previous_key, str)
        and previous_key
        and previous_key != integration.key
    ):
        legacy_core, _ = _prior_files(project_root, get_integration(previous_key))
        prior_core = legacy_core

    core = _core_files(project_root, integration, artifact_language, script_type)
    integration_plan = _integration_files(project_root, integration, script_type)
    combined_plan = {**core, **integration_plan}
    combined_prior = {**prior_core, **prior_integration}
    conflicts, _, _ = _find_conflicts(
        project_root, combined_plan, combined_prior, force=force
    )
    if conflicts:
        raise InstallConflictError(conflicts)

    switched_removed: list[Path] = []
    switched_preserved: list[Path] = []
    if (
        isinstance(previous_key, str)
        and previous_key
        and previous_key != integration.key
    ):
        previous = get_integration(previous_key)
        switch_result = _remove_integration_files(project_root, previous)
        switched_removed.extend(switch_result.removed)
        switched_preserved.extend(switch_result.preserved)

    written, unchanged, removed, preserved = _apply_plan(
        project_root, combined_plan, combined_prior, force=force
    )

    constitution_source = asset_root() / "templates" / "constitution-template.md"
    constitution_path = project_root / ".devora" / "memory" / "constitution.md"
    _ensure_inside(project_root, constitution_path)
    if not constitution_path.exists():
        _atomic_write(constitution_path, constitution_source.read_bytes())
        written.append(constitution_path.relative_to(project_root))

    core_manifest = _write_manifest(project_root, "core", core)
    integration_manifest = _write_manifest(
        project_root,
        integration.key,
        integration_plan,
        integration=integration.key,
    )
    written.extend((core_manifest, integration_manifest))

    # Remove the superseded legacy manifest only when switching ownership names.
    return InstallResult(
        project_root=project_root,
        integration=integration.key,
        artifact_language=artifact_language,
        script_type=script_type,
        written=tuple(dict.fromkeys(written)),
        unchanged=tuple(unchanged),
        removed=tuple(dict.fromkeys((*switched_removed, *removed))),
        preserved=tuple(dict.fromkeys((*switched_preserved, *preserved))),
    )
