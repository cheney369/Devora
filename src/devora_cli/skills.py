"""Install, validate, and track project-specific Devora Skills."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .continuity import continuity, organization_policy_dependencies
from .project import ProjectStateError, _atomic_write, load_state, write_state

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
IGNORED_INSTALL_NAMES = {".git", ".DS_Store", "__pycache__"}
SCENARIO_RESULTS = {"passed", "failed", "blocked"}


class SkillValidationError(ValueError):
    """A project Skill is missing or structurally invalid."""


def _validate_name(name: str) -> None:
    if not SKILL_NAME_RE.fullmatch(name) or len(name) > 64:
        raise SkillValidationError(
            "Skill name must be lowercase kebab-case and at most 64 characters"
        )


def _safe_skill_path(root: Path, name: str) -> Path:
    _validate_name(name)
    root = root.expanduser().resolve()
    destination = root / ".devora" / "skills" / name / "SKILL.md"
    current = root
    for part in destination.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise SkillValidationError(f"refusing symlinked Skill path: {current}")
    try:
        destination.resolve().relative_to(root)
    except ValueError as exc:
        raise SkillValidationError("Skill path escapes the project") from exc
    return destination


def _decode_scalar(value: str) -> str:
    value = value.strip()
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError as exc:
            raise SkillValidationError("invalid quoted Skill frontmatter") from exc
        if not isinstance(decoded, str):
            raise SkillValidationError("Skill frontmatter values must be text")
        return decoded
    if value.startswith("'"):
        if len(value) < 2 or not value.endswith("'"):
            raise SkillValidationError("invalid quoted Skill frontmatter")
        return value[1:-1].replace("''", "'")
    return value


def _parse_skill(path: Path) -> tuple[dict[str, str], str]:
    if not path.is_file():
        raise SkillValidationError(f"missing project Skill: {path}")
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    if not lines or lines[0] != "---":
        raise SkillValidationError(f"Skill must start with YAML frontmatter: {path}")
    try:
        closing = lines[1:].index("---") + 1
    except ValueError as exc:
        raise SkillValidationError(f"unclosed Skill frontmatter: {path}") from exc

    metadata: dict[str, str] = {}
    for line_number, line in enumerate(lines[1:closing], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in line:
            raise SkillValidationError(
                f"invalid Skill frontmatter entry at {path}:{line_number}"
            )
        key, value = line.split(":", 1)
        key = key.strip()
        if not key or key in metadata:
            raise SkillValidationError(
                f"invalid or duplicate Skill key at {path}:{line_number}"
            )
        metadata[key] = _decode_scalar(value)
    return metadata, "\n".join(lines[closing + 1 :]).strip()


def _validate_document(path: Path, expected_name: str) -> dict[str, str]:
    metadata, body = _parse_skill(path)
    if metadata.get("name") != expected_name:
        raise SkillValidationError(
            f"Skill frontmatter name must match its directory: {expected_name}"
        )
    description = metadata.get("description", "").strip()
    if not description or len(description) > 1024:
        raise SkillValidationError(
            "Skill description must contain 1 to 1024 characters"
        )
    if "<" in description or ">" in description:
        raise SkillValidationError("Skill description cannot contain angle brackets")
    if not body:
        raise SkillValidationError("Skill instructions cannot be empty")
    return metadata


def _skill_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(
        (item for item in directory.rglob("*") if item.is_file()),
        key=lambda item: item.relative_to(directory).as_posix(),
    )
    for item in (directory, *directory.rglob("*")):
        if item.is_symlink():
            raise SkillValidationError(f"refusing symlinked Skill content: {item}")
    for item in files:
        relative = item.relative_to(directory).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        content = item.read_bytes()
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _value_digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _active_findings(scope: dict[str, Any]) -> list[dict[str, Any]]:
    findings = scope.get("findings", [])
    if not isinstance(findings, list):
        raise ProjectStateError("invalid Governance findings in state.json")
    superseded = {
        relation["finding_id"]
        for item in findings
        if isinstance(item, dict) and item.get("outcome") not in {None, "rejected"}
        for relation in item.get("relations", [])
        if isinstance(relation, dict) and relation.get("type") == "supersedes"
    }
    return [
        item
        for item in findings
        if isinstance(item, dict)
        and item.get("outcome") not in {None, "rejected"}
        and item.get("id") not in superseded
    ]


def _governance_scopes(state: dict[str, Any]) -> dict[str, Any]:
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    if not isinstance(scopes, dict):
        raise ProjectStateError("invalid Governance scopes in state.json")
    return scopes


def _split_reference(reference: str, *, label: str) -> tuple[str, str]:
    scope_name, separator, item_id = reference.partition("/")
    if (
        not separator
        or not SKILL_NAME_RE.fullmatch(scope_name)
        or not SKILL_NAME_RE.fullmatch(item_id)
    ):
        raise SkillValidationError(
            f"{label} must use lowercase scope/item-id format: {reference}"
        )
    return scope_name, item_id


def _scope_dependency_value(scope: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": scope.get("status"),
        "readiness": scope.get("readiness"),
        "drift_status": scope.get("drift_status", "clean"),
        "profile": scope.get("profile"),
        "findings": _active_findings(scope),
        "controls": scope.get("controls", []),
    }


def _finding_dependency(scopes: dict[str, Any], reference: str) -> dict[str, Any]:
    scope_name, finding_id = _split_reference(reference, label="Finding dependency")
    scope = scopes.get(scope_name)
    if not isinstance(scope, dict):
        raise SkillValidationError(f"unknown Governance scope dependency: {scope_name}")
    finding = next(
        (item for item in _active_findings(scope) if item.get("id") == finding_id),
        None,
    )
    if not isinstance(finding, dict):
        raise SkillValidationError(f"unknown active Finding dependency: {reference}")
    return finding


def _control_dependency(scopes: dict[str, Any], reference: str) -> dict[str, Any]:
    scope_name, control_id = _split_reference(reference, label="Control dependency")
    scope = scopes.get(scope_name)
    if not isinstance(scope, dict):
        raise SkillValidationError(f"unknown Governance scope dependency: {scope_name}")
    controls = scope.get("controls", [])
    control = next(
        (
            item
            for item in controls
            if isinstance(item, dict) and item.get("id") == control_id
        ),
        None,
    )
    if not isinstance(control, dict):
        raise SkillValidationError(f"unknown Control dependency: {reference}")
    return control


def _mandatory_findings(scopes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        f"{scope_name}/{item['id']}": item
        for scope_name, scope in sorted(scopes.items())
        if isinstance(scope, dict)
        for item in _active_findings(scope)
        if item.get("mandatory") is True
    }


def _dependency_snapshot(
    state: dict[str, Any],
    *,
    scope_names: list[str],
    finding_references: list[str],
    control_references: list[str],
    skill_name: str | None = None,
    feedback_references: list[str] | None = None,
) -> dict[str, dict[str, str]]:
    scopes = _governance_scopes(state)
    scope_values: dict[str, str] = {}
    for name in sorted(set(scope_names)):
        if not SKILL_NAME_RE.fullmatch(name):
            raise SkillValidationError(
                f"Governance scope dependency must be lowercase kebab-case: {name}"
            )
        scope = scopes.get(name)
        if not isinstance(scope, dict):
            raise SkillValidationError(f"unknown Governance scope dependency: {name}")
        if scope.get("status") != "complete" or scope.get("readiness") not in {
            "ready",
            "limited",
        }:
            raise SkillValidationError(f"Governance scope is not ready: {name}")
        scope_values[name] = _value_digest(_scope_dependency_value(scope))
    finding_values = {
        reference: _value_digest(_finding_dependency(scopes, reference))
        for reference in sorted(set(finding_references))
    }
    control_values = {
        reference: _value_digest(_control_dependency(scopes, reference))
        for reference in sorted(set(control_references))
    }
    mandatory_values = {
        reference: _value_digest(value)
        for reference, value in _mandatory_findings(scopes).items()
    }
    feedback = {
        item["id"]: item
        for item in continuity(state)["feedback"]
        if isinstance(item, dict)
        and (
            item.get("id") in set(feedback_references or [])
            or (
                skill_name is not None
                and skill_name in item.get("skills", [])
                and item.get("status") == "open"
            )
        )
    }
    return {
        "scopes": scope_values,
        "findings": finding_values,
        "controls": control_values,
        "mandatory_findings": mandatory_values,
        "organization_policies": organization_policy_dependencies(state),
        "feedback": {
            reference: _value_digest(value)
            for reference, value in sorted(feedback.items())
        },
    }


def _refresh_dependency_snapshot(
    state: dict[str, Any], snapshot: object
) -> dict[str, dict[str, str]]:
    if not isinstance(snapshot, dict):
        return _dependency_snapshot(
            state,
            scope_names=[],
            finding_references=[],
            control_references=[],
        )
    groups = {
        key: value if isinstance(value, dict) else {} for key, value in snapshot.items()
    }
    return _dependency_snapshot(
        state,
        scope_names=list(groups.get("scopes", {})),
        finding_references=list(groups.get("findings", {})),
        control_references=list(groups.get("controls", {})),
        feedback_references=list(groups.get("feedback", {})),
    )


def _validate_registered_capability(registered: dict[str, Any]) -> None:
    dependencies = registered.get("dependencies", {})
    expected_groups = {
        "scopes",
        "findings",
        "controls",
        "mandatory_findings",
        "organization_policies",
        "feedback",
    }
    if (
        not isinstance(dependencies, dict)
        or set(dependencies) != expected_groups
        or any(
            not isinstance(group, dict)
            or not all(
                isinstance(reference, str)
                and isinstance(digest, str)
                and re.fullmatch(r"[0-9a-f]{64}", digest)
                for reference, digest in group.items()
            )
            for group in dependencies.values()
        )
    ):
        raise ProjectStateError("invalid Skill dependencies in state.json")
    required = registered.get("required_scenarios", [])
    definitions = registered.get("scenario_definitions", {})
    scenarios = registered.get("scenarios", {})
    if (
        not isinstance(required, list)
        or len(required) != len(set(required))
        or not all(
            isinstance(value, str) and SKILL_NAME_RE.fullmatch(value)
            for value in required
        )
        or not isinstance(definitions, dict)
        or set(definitions) != set(required)
        or not all(isinstance(value, str) and value for value in definitions.values())
        or not isinstance(scenarios, dict)
        or not set(scenarios).issubset(required)
        or any(
            not isinstance(value, dict)
            or value.get("result") not in SCENARIO_RESULTS
            or not isinstance(value.get("evidence"), list)
            or not value["evidence"]
            or not all(isinstance(item, str) and item for item in value["evidence"])
            for value in scenarios.values()
        )
    ):
        raise ProjectStateError("invalid Skill scenarios in state.json")


def inspect_skill(root: Path, name: str) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    path = _safe_skill_path(root, name)
    try:
        metadata = _validate_document(path, name)
        digest = _skill_digest(path.parent)
    except (OSError, UnicodeError, SkillValidationError) as exc:
        return {
            "name": name,
            "path": str(path),
            "status": "invalid",
            "error": str(exc),
        }

    capabilities = state.get("capabilities", {})
    if not isinstance(capabilities, dict):
        raise ProjectStateError("invalid capabilities in .devora/state.json")
    registered = capabilities.get(name)
    status = "unvalidated"
    validated_at = None
    source = None
    revision = None
    stale_reasons: list[str] = []
    required_scenarios: list[str] = []
    scenarios: dict[str, Any] = {}
    scenario_definitions: dict[str, str] = {}
    dependencies: dict[str, Any] = {}
    if isinstance(registered, dict):
        _validate_registered_capability(registered)
        dependencies = registered.get("dependencies", {})
        required_scenarios = registered.get("required_scenarios", [])
        scenarios = registered.get("scenarios", {})
        scenario_definitions = registered.get("scenario_definitions", {})
        if (
            not isinstance(required_scenarios, list)
            or not isinstance(scenarios, dict)
            or not isinstance(scenario_definitions, dict)
        ):
            raise ProjectStateError("invalid Skill scenarios in state.json")
        if registered.get("digest") != digest:
            stale_reasons.append("skill-content-changed")
        try:
            refreshed_dependencies = _refresh_dependency_snapshot(state, dependencies)
        except (ProjectStateError, SkillValidationError):
            refreshed_dependencies = None
            stale_reasons.append("governance-dependency-missing")
        if (
            refreshed_dependencies is not None
            and refreshed_dependencies != dependencies
        ):
            stale_reasons.append("governance-dependency-changed")
        acknowledged_feedback = dependencies.get("feedback", {})
        if any(
            isinstance(item, dict)
            and item.get("status") == "open"
            and name in item.get("skills", [])
            and item.get("id") not in acknowledged_feedback
            for item in continuity(state)["feedback"]
        ):
            stale_reasons.append("governance-feedback-open")
        failed = [
            scenario_id
            for scenario_id in required_scenarios
            if isinstance(scenarios.get(scenario_id), dict)
            and scenarios[scenario_id].get("result") == "failed"
        ]
        incomplete = [
            scenario_id
            for scenario_id in required_scenarios
            if not isinstance(scenarios.get(scenario_id), dict)
            or scenarios[scenario_id].get("result") != "passed"
        ]
        if stale_reasons:
            status = "stale"
        elif failed:
            status = "validation_failed"
        elif incomplete:
            status = "pending_validation"
        else:
            status = "active"
        validated_at = registered.get("validated_at")
        source = registered.get("source")
        revision = registered.get("revision")
    return {
        "name": name,
        "path": str(path),
        "description": metadata["description"],
        "status": status,
        "digest": digest,
        "validated_at": validated_at,
        "source": source,
        "revision": revision,
        "dependencies": dependencies,
        "required_scenarios": required_scenarios,
        "scenario_definitions": scenario_definitions,
        "scenarios": scenarios,
        "stale_reasons": stale_reasons,
    }


def list_skills(root: Path) -> list[dict[str, Any]]:
    root = root.expanduser().resolve()
    load_state(root)
    skills_root = root / ".devora" / "skills"
    if skills_root.is_symlink():
        raise SkillValidationError(f"refusing symlinked Skill path: {skills_root}")
    if not skills_root.is_dir():
        return []
    result: list[dict[str, Any]] = []
    for directory in sorted(skills_root.iterdir(), key=lambda path: path.name):
        if directory.name.startswith("."):
            continue
        if directory.is_symlink() or not directory.is_dir():
            result.append(
                {
                    "name": directory.name,
                    "path": str(directory),
                    "status": "invalid",
                    "error": "Skill entry must be a real directory",
                }
            )
            continue
        try:
            result.append(inspect_skill(root, directory.name))
        except SkillValidationError as exc:
            result.append(
                {
                    "name": directory.name,
                    "path": str(directory),
                    "status": "invalid",
                    "error": str(exc),
                }
            )
    return result


def validate_skill(
    root: Path,
    name: str,
    *,
    source: str | None = None,
    revision: str | None = None,
    governance_scopes: list[str] | None = None,
    finding_dependencies: list[str] | None = None,
    control_dependencies: list[str] | None = None,
    scenario_definitions: dict[str, str] | None = None,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    result = inspect_skill(root, name)
    if result["status"] == "invalid":
        raise SkillValidationError(str(result["error"]))
    state = load_state(root)
    capabilities = state.setdefault("capabilities", {})
    if not isinstance(capabilities, dict):
        raise ProjectStateError("invalid capabilities in .devora/state.json")
    existing = capabilities.get(name)
    existing_source = existing.get("source") if isinstance(existing, dict) else None
    existing_revision = existing.get("revision") if isinstance(existing, dict) else None
    existing_scenarios = (
        existing.get("scenarios", {}) if isinstance(existing, dict) else {}
    )
    if not isinstance(existing_scenarios, dict):
        raise ProjectStateError("invalid Skill scenarios in state.json")
    definitions = scenario_definitions or {}
    for scenario_id, description in definitions.items():
        _validate_name(scenario_id)
        if not description.strip():
            raise SkillValidationError("Skill scenario description cannot be empty")
    dependencies = _dependency_snapshot(
        state,
        scope_names=governance_scopes or [],
        finding_references=finding_dependencies or [],
        control_references=control_dependencies or [],
        skill_name=name,
    )
    preserve_scenarios = (
        isinstance(existing, dict)
        and existing.get("digest") == result["digest"]
        and existing.get("dependencies") == dependencies
        and existing.get("scenario_definitions") == definitions
    )
    timestamp = datetime.now(UTC).isoformat()
    relative = Path(result["path"]).relative_to(root).as_posix()
    capabilities[name] = {
        "path": relative,
        "digest": result["digest"],
        "status": "pending_validation" if definitions else "active",
        "source": source or existing_source or "project-created",
        "revision": revision or existing_revision,
        "dependencies": dependencies,
        "required_scenarios": sorted(definitions),
        "scenario_definitions": {
            scenario_id: " ".join(description.split())
            for scenario_id, description in sorted(definitions.items())
        },
        "scenarios": {
            scenario_id: existing_scenarios[scenario_id]
            for scenario_id in sorted(definitions)
            if preserve_scenarios and scenario_id in existing_scenarios
        },
        "validated_at": timestamp,
    }
    write_state(root, state)
    return inspect_skill(root, name)


def record_skill_scenario(
    root: Path,
    name: str,
    scenario_id: str,
    *,
    result: str,
    evidence: list[str],
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_name(name)
    _validate_name(scenario_id)
    if result not in SCENARIO_RESULTS:
        raise SkillValidationError(
            "Scenario result must be one of: " + ", ".join(sorted(SCENARIO_RESULTS))
        )
    normalized_evidence = [" ".join(value.split()) for value in evidence]
    if not normalized_evidence or not all(normalized_evidence):
        raise SkillValidationError("Scenario result requires non-empty evidence")
    state = load_state(root)
    capabilities = state.get("capabilities", {})
    registered = capabilities.get(name) if isinstance(capabilities, dict) else None
    if not isinstance(registered, dict):
        raise SkillValidationError(f"Skill is not validated: {name}")
    required = registered.get("required_scenarios", [])
    if scenario_id not in required:
        raise SkillValidationError(
            f"Scenario is not declared for Skill {name}: {scenario_id}"
        )
    scenarios = registered.setdefault("scenarios", {})
    if not isinstance(scenarios, dict):
        raise ProjectStateError("invalid Skill scenarios in state.json")
    scenarios[scenario_id] = {
        "result": result,
        "evidence": normalized_evidence,
        "validated_at": datetime.now(UTC).isoformat(),
    }
    required_scenarios = registered["required_scenarios"]
    if any(
        isinstance(scenarios.get(required_id), dict)
        and scenarios[required_id].get("result") == "failed"
        for required_id in required_scenarios
    ):
        registered["status"] = "validation_failed"
    elif all(
        isinstance(scenarios.get(required_id), dict)
        and scenarios[required_id].get("result") == "passed"
        for required_id in required_scenarios
    ):
        registered["status"] = "active"
    else:
        registered["status"] = "pending_validation"
    write_state(root, state)
    return inspect_skill(root, name)


def create_skill(
    root: Path,
    name: str,
    *,
    description: str,
    instructions: str,
    force: bool = False,
) -> dict[str, Any]:
    """Create a concise project Skill entry point without extra placeholder files."""
    root = root.expanduser().resolve()
    load_state(root)
    _validate_name(name)
    normalized_description = " ".join(description.split())
    if not normalized_description or len(normalized_description) > 1024:
        raise SkillValidationError(
            "Skill description must contain 1 to 1024 characters"
        )
    normalized_instructions = instructions.strip()
    if not normalized_instructions:
        raise SkillValidationError("Skill instructions cannot be empty")
    path = _safe_skill_path(root, name)
    if path.exists() and not force:
        raise SkillValidationError(
            f"Project Skill already exists: {path.parent}; use --force to replace it"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    title = name.replace("-", " ").title()
    content = (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(normalized_description, ensure_ascii=False)}\n"
        "---\n\n"
        f"# {title}\n\n"
        f"{normalized_instructions}\n"
    )
    _atomic_write(path, content.encode("utf-8"))
    return inspect_skill(root, name)


def _copy_ignore(_: str, names: list[str]) -> set[str]:
    return {name for name in names if name in IGNORED_INSTALL_NAMES}


def install_skill(
    root: Path,
    source_path: Path,
    *,
    name: str | None = None,
    source: str | None = None,
    revision: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Install a locally reviewed Skill package into the current project."""
    root = root.expanduser().resolve()
    load_state(root)
    source_directory = source_path.expanduser().resolve()
    if source_directory.is_file() and source_directory.name == "SKILL.md":
        source_directory = source_directory.parent
    if not source_directory.is_dir() or source_directory.is_symlink():
        raise SkillValidationError(
            f"Skill source must be a real directory containing SKILL.md: {source_path}"
        )
    metadata, _ = _parse_skill(source_directory / "SKILL.md")
    skill_name = name or metadata.get("name", "")
    _validate_name(skill_name)
    _validate_document(source_directory / "SKILL.md", skill_name)
    _skill_digest(source_directory)

    destination_file = _safe_skill_path(root, skill_name)
    destination = destination_file.parent
    if destination.exists() and not force:
        raise SkillValidationError(
            f"Project Skill already exists: {destination}; use --force to replace it"
        )
    skills_root = destination.parent
    skills_root.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".skill-install-", dir=skills_root))
    staged = temporary / skill_name
    backup: Path | None = None
    try:
        shutil.copytree(source_directory, staged, ignore=_copy_ignore)
        _validate_document(staged / "SKILL.md", skill_name)
        _skill_digest(staged)
        if destination.exists():
            backup = temporary / ".previous"
            destination.replace(backup)
        staged.replace(destination)
        result = validate_skill(
            root,
            skill_name,
            source=source or source_directory.as_posix(),
            revision=revision,
        )
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        return result
    except Exception:
        if destination.exists():
            shutil.rmtree(destination)
        if backup is not None and backup.exists():
            backup.replace(destination)
        raise
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
