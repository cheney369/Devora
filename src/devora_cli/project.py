"""Deterministic project state and lightweight Change lifecycle for Devora v2."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .assets import asset_root
from .change_control import (
    VALIDATION_KINDS,
    VALIDATION_RESULTS,
    capture_project_files,
    compare_project_files,
    infer_validation_kind,
    normalize_scope_path,
    validation_summary,
)
from .continuity import (
    continuity,
    contract_blockers,
    new_continuity_state,
    policies_for_change,
    policy_blockers,
)
from .quality import (
    CHANGE_PROFILES,
    EXECUTION_MODES,
    build_policy_matrix,
    infer_change_types,
    inspect_quality_baseline,
    normalize_change_types,
    quality_overview,
)
from .requirements import (
    add_clarification,
    confirm_requirement_baseline,
    new_requirement_state,
    record_source,
    requirement_blockers,
    requirement_overview,
    resolve_requirement_clarification,
    valid_requirement_state,
)
from .version import __version__

PROJECT_SCHEMA_VERSION = 6
MINIMUM_MIGRATABLE_SCHEMA_VERSION = 5
STATE_LOCK_TIMEOUT_SECONDS = 10.0
STATE_BACKUP_RELATIVE_PATH = Path(".devora/backups/state.previous.json")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_CHANGE_NAMES = {"history"}
STAGES = ("design", "build", "review")
REVIEW_RESULTS = {"awaiting_human", "approved", "changes_required", "blocked"}
CLOSE_RESULTS = {"completed", "approved", "closed", "abandoned"}
ARTIFACTS = {"tasks", "review", "evidence", "handoff"}


class ProjectStateError(ValueError):
    """Invalid or unsafe Devora project state."""


class ProjectStateConflictError(ProjectStateError):
    """The project state changed after the caller loaded it."""


def now() -> str:
    return datetime.now(UTC).isoformat()


def state_path(root: Path) -> Path:
    return root / ".devora" / "state.json"


def _ensure_safe_project_path(root: Path, destination: Path, *, label: str) -> None:
    root = root.resolve()
    try:
        relative = destination.relative_to(root)
        destination.resolve().relative_to(root)
    except ValueError as exc:
        raise ProjectStateError(f"{label} escapes the project") from exc

    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ProjectStateError(f"refusing symlinked {label}: {current}")


def _atomic_write(path: Path, content: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def _state_lock(root: Path) -> Iterator[None]:
    """Serialize state migrations and updates with an OS-released file lock."""
    lock_path = root / ".devora" / "state.lock"
    _ensure_safe_project_path(root, lock_path, label="Devora state lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            deadline = time.monotonic() + STATE_LOCK_TIMEOUT_SECONDS
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise ProjectStateError(
                            "timed out waiting for another Devora state update"
                        ) from exc
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return

        import fcntl

        deadline = time.monotonic() + STATE_LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise ProjectStateError(
                        "timed out waiting for another Devora state update"
                    ) from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _decode_state(content: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(content.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ProjectStateError(f"invalid Devora project state: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ProjectStateError(f"invalid Devora project state structure: {path}")
    return value


def _encoded_state(state: dict[str, Any]) -> bytes:
    return (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _backup_state(root: Path, content: bytes) -> Path:
    backup = root / STATE_BACKUP_RELATIVE_PATH
    _ensure_safe_project_path(root, backup, label="Devora state backup")
    _atomic_write(backup, content)
    return backup


def _migrate_state_value(value: dict[str, Any], *, path: Path) -> dict[str, Any]:
    version = value.get("schema_version")
    if version == PROJECT_SCHEMA_VERSION:
        return value
    if version != MINIMUM_MIGRATABLE_SCHEMA_VERSION:
        raise ProjectStateError(
            f"unsupported Devora project schema {version!r}: {path}; "
            f"automatic migration supports schema {MINIMUM_MIGRATABLE_SCHEMA_VERSION}"
        )
    migrated = deepcopy(value)
    migrated["schema_version"] = PROJECT_SCHEMA_VERSION
    migrated["state_revision"] = 1
    migrated["devora_version"] = __version__
    migrated["updated_at"] = now()
    return migrated


def _relative_path(root: Path, raw_path: object, *, label: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path:
        raise ProjectStateError(f"invalid {label} in .devora/state.json")
    relative = Path(raw_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ProjectStateError(f"unsafe {label} in .devora/state.json")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ProjectStateError(f"{label} escapes the project") from exc
    _ensure_safe_project_path(root, root / relative, label=label)
    return resolved


def new_state(*, integration: str | None, artifact_language: str) -> dict[str, Any]:
    timestamp = now()
    return {
        "schema_version": PROJECT_SCHEMA_VERSION,
        "state_revision": 0,
        "devora_version": __version__,
        "integration": integration,
        "artifact_language": artifact_language,
        "active_change": None,
        "history": [],
        "capabilities": {},
        "governance": {"scan": None, "scopes": {}},
        "quality": {"baseline": None, "updated_at": timestamp},
        "continuity": new_continuity_state(),
        "install": {},
        "created_at": timestamp,
        "updated_at": timestamp,
    }


def _validate_state(root: Path, path: Path, value: dict[str, Any]) -> None:
    if value.get("schema_version") != PROJECT_SCHEMA_VERSION:
        raise ProjectStateError(
            f"unsupported Devora project schema {value.get('schema_version')!r}: {path}"
        )
    revision = value.get("state_revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise ProjectStateError(f"invalid state_revision in {path}")
    active = value.get("active_change")
    if active is not None and not isinstance(active, dict):
        raise ProjectStateError(f"invalid active_change in {path}")
    if isinstance(active, dict):
        name = active.get("name")
        module = active.get("module")
        governance_scopes = active.get("governance_scopes", {})
        expected_path = _change_relative_path(str(name), module).as_posix()
        if (
            not isinstance(name, str)
            or not SLUG_RE.fullmatch(name)
            or name in RESERVED_CHANGE_NAMES
            or not _valid_module(module)
            or not _valid_governance_scopes(governance_scopes)
            or not _valid_change_control_state(active)
            or active.get("path") != expected_path
        ):
            raise ProjectStateError(f"invalid active Change identity in {path}")
        directory = _relative_path(root, active.get("path"), label="active Change path")
        if not directory.is_dir():
            raise ProjectStateError(f"missing active Change workspace: {directory}")
    if not isinstance(value.get("install", {}), dict):
        raise ProjectStateError(f"invalid install state in {path}")
    if not isinstance(value.get("history", []), list):
        raise ProjectStateError(f"invalid history state in {path}")
    if not isinstance(value.get("capabilities", {}), dict):
        raise ProjectStateError(f"invalid capabilities state in {path}")
    if not isinstance(value.get("governance", {}), dict):
        raise ProjectStateError(f"invalid governance state in {path}")
    if not _valid_quality_state(value.get("quality")):
        raise ProjectStateError(f"invalid quality state in {path}")
    try:
        continuity(value)
    except ValueError as exc:
        raise ProjectStateError(str(exc)) from exc


def load_state(root: Path, *, required: bool = True) -> dict[str, Any]:
    root = root.expanduser().resolve()
    path = state_path(root)
    _ensure_safe_project_path(root, path, label="Devora state path")
    if not path.is_file():
        if required:
            raise ProjectStateError(
                f"Devora v2 is not initialized at {root}; run devora init first"
            )
        return {}
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise ProjectStateError(f"invalid Devora project state: {path}: {exc}") from exc
    value = _decode_state(content, path)
    if value.get("schema_version") != PROJECT_SCHEMA_VERSION:
        with _state_lock(root):
            try:
                content = path.read_bytes()
            except OSError as exc:
                raise ProjectStateError(
                    f"invalid Devora project state: {path}: {exc}"
                ) from exc
            current = _decode_state(content, path)
            value = _migrate_state_value(current, path=path)
            _validate_state(root, path, value)
            if current.get("schema_version") != PROJECT_SCHEMA_VERSION:
                _backup_state(root, content)
                _atomic_write(path, _encoded_state(value))
    _validate_state(root, path, value)
    return value


def write_state(root: Path, state: dict[str, Any]) -> None:
    root = root.expanduser().resolve()
    path = state_path(root)
    _ensure_safe_project_path(root, path, label="Devora state path")
    expected_revision = state.get("state_revision", 0)
    if (
        not isinstance(expected_revision, int)
        or isinstance(expected_revision, bool)
        or expected_revision < 0
    ):
        raise ProjectStateError("invalid in-memory Devora state revision")
    with _state_lock(root):
        current_content: bytes | None = None
        current_revision = 0
        if path.exists():
            try:
                current_content = path.read_bytes()
            except OSError as exc:
                raise ProjectStateError(
                    f"cannot read current Devora project state: {path}: {exc}"
                ) from exc
            current = _decode_state(current_content, path)
            if current.get("schema_version") != PROJECT_SCHEMA_VERSION:
                raise ProjectStateError(
                    "Devora state requires migration; reload the project before updating it"
                )
            current_revision = current.get("state_revision")
            if (
                not isinstance(current_revision, int)
                or isinstance(current_revision, bool)
                or current_revision < 1
            ):
                raise ProjectStateError(f"invalid state_revision in {path}")
        if expected_revision != current_revision:
            raise ProjectStateConflictError(
                "Devora project state changed after it was loaded; "
                "reload the project and retry the operation"
            )
        candidate = deepcopy(state)
        candidate["schema_version"] = PROJECT_SCHEMA_VERSION
        candidate["state_revision"] = current_revision + 1
        candidate["devora_version"] = __version__
        candidate["updated_at"] = now()
        _validate_state(root, path, candidate)
        if current_content is not None:
            _backup_state(root, current_content)
        _atomic_write(path, _encoded_state(candidate))
        state["schema_version"] = candidate["schema_version"]
        state["state_revision"] = candidate["state_revision"]
        state["devora_version"] = candidate["devora_version"]
        state["updated_at"] = candidate["updated_at"]


def restore_previous_state(root: Path) -> dict[str, Any]:
    """Restore the last valid state backup when the primary state is unreadable."""
    root = root.expanduser().resolve()
    path = state_path(root)
    backup = root / STATE_BACKUP_RELATIVE_PATH
    _ensure_safe_project_path(root, path, label="Devora state path")
    _ensure_safe_project_path(root, backup, label="Devora state backup")
    with _state_lock(root):
        if not backup.is_file():
            raise ProjectStateError(f"no Devora state backup is available: {backup}")
        try:
            backup_content = backup.read_bytes()
        except OSError as exc:
            raise ProjectStateError(f"cannot read Devora state backup: {exc}") from exc
        backup_value = _decode_state(backup_content, backup)
        restored = _migrate_state_value(backup_value, path=backup)
        _validate_state(root, backup, restored)

        current_content: bytes | None = None
        if path.exists():
            try:
                current_content = path.read_bytes()
                current = _decode_state(current_content, path)
                current = _migrate_state_value(current, path=path)
                _validate_state(root, path, current)
            except ProjectStateError:
                pass
            else:
                raise ProjectStateError(
                    "current Devora state is valid; recovery is not required"
                )

        if current_content is not None:
            digest = hashlib.sha256(current_content).hexdigest()[:12]
            failed = root / ".devora" / "backups" / f"state.failed-{digest}.json"
            _ensure_safe_project_path(root, failed, label="Failed Devora state backup")
            if not failed.exists():
                _atomic_write(failed, current_content)
        restored = deepcopy(restored)
        # The unreadable primary was normally one revision after this backup.
        # Skip both values so an in-memory pre-failure writer cannot pass the
        # optimistic concurrency check after recovery (ABA protection).
        restored["state_revision"] = restored["state_revision"] + 2
        restored["devora_version"] = __version__
        restored["updated_at"] = now()
        _validate_state(root, path, restored)
        _atomic_write(path, _encoded_state(restored))
        return {
            "project_root": str(root),
            "state_path": str(path),
            "backup_path": str(backup),
            "schema_version": restored["schema_version"],
            "state_revision": restored["state_revision"],
            "recovered": True,
        }


def find_project_root(start: Path | None = None) -> Path:
    candidate = (start or Path.cwd()).expanduser().resolve()
    if candidate.is_file():
        candidate = candidate.parent
    for directory in (candidate, *candidate.parents):
        if (directory / ".devora" / "state.json").is_file():
            return directory
    raise ProjectStateError(
        f"no initialized Devora v2 project found from {candidate}; run devora init first"
    )


def active_change_dir(root: Path, state: dict[str, Any]) -> Path:
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    name = active.get("name")
    module = active.get("module")
    governance_scopes = active.get("governance_scopes", {})
    expected = _change_relative_path(str(name), module).as_posix()
    if (
        not isinstance(name, str)
        or not SLUG_RE.fullmatch(name)
        or name in RESERVED_CHANGE_NAMES
        or not _valid_module(module)
        or not _valid_governance_scopes(governance_scopes)
        or not _valid_change_control_state(active)
        or active.get("path") != expected
    ):
        raise ProjectStateError("invalid active Change identity")
    return _relative_path(root, active.get("path"), label="active Change path")


def _template(name: str) -> str:
    path = asset_root() / "templates" / "artifacts" / name
    if not path.is_file():
        raise ProjectStateError(f"missing bundled Devora template: {name}")
    return path.read_text(encoding="utf-8")


def _write_template_if_missing(
    path: Path,
    name: str,
    change_name: str,
    module: str | None = None,
    governance_scopes: dict[str, str] | None = None,
    skills: list[str] | None = None,
    risk_level: str = "L1",
    allowed_paths: list[str] | None = None,
    excluded_paths: list[str] | None = None,
    baseline_note: str | None = None,
    parent: str | None = None,
    change_types: list[str] | None = None,
    profile: str = "implementation",
) -> None:
    if path.exists():
        return
    content = (
        _template(name)
        .replace("[CHANGE NAME]", change_name)
        .replace("[MODULE]", module or "project-root")
        .replace(
            "[GOVERNANCE SCOPES]",
            ", ".join(
                f"{scope} ({readiness})"
                for scope, readiness in sorted((governance_scopes or {}).items())
            )
            or "not-required",
        )
        .replace("[SKILLS]", ", ".join(sorted(skills or [])) or "not-required")
        .replace("[RISK LEVEL]", risk_level)
        .replace("[CHANGE PROFILE]", profile)
        .replace("[ALLOWED PATHS]", ", ".join(allowed_paths or []) or "not-restricted")
        .replace("[EXCLUDED PATHS]", ", ".join(excluded_paths or []) or "none")
        .replace("[BASELINE NOTE]", baseline_note or "Captured at Change start")
        .replace("[PARENT CHANGE]", parent or "none")
        .replace("[CHANGE TYPES]", ", ".join(change_types or ["general"]))
        .replace("[DATE/TIME]", now())
    )
    _atomic_write(path, content.encode("utf-8"))


def _allowed_requirement_drift_locations(
    state: dict[str, Any], active: dict[str, Any]
) -> set[str]:
    """Return contract sources whose Build-stage changes are intentional."""
    stages = active.get("stages")
    build_started = isinstance(stages, dict) and stages.get("build") in {
        "in_progress",
        "complete",
    }
    contracts = continuity(state)["contracts"]
    allowed: set[str] = set()
    for contract_id in active.get("contracts", []):
        contract = contracts.get(contract_id)
        if not isinstance(contract, dict):
            continue
        status = contract.get("status")
        source = contract.get("source")
        if isinstance(source, str) and (
            status == "implemented" or (status == "confirmed" and build_started)
        ):
            allowed.add(source)
    return allowed


def _change_requirement_overview(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> dict[str, Any]:
    return requirement_overview(
        root,
        active["requirements"],
        allowed_drift_locations=_allowed_requirement_drift_locations(state, active),
    )


def payload(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    active = state.get("active_change")
    result: dict[str, Any] = {
        "schema_version": state.get("schema_version"),
        "integration": state.get("integration"),
        "artifact_language": state.get("artifact_language", "auto"),
        "active_change": active,
        "quality_baseline": quality_overview(state),
    }
    if not isinstance(active, dict):
        result["next_action"] = "start_change"
        return result
    directory = active_change_dir(root, state)
    governance_blockers = _governance_blockers(state, active)
    capability_blockers = _capability_blockers(root, active)
    organization_blockers = policy_blockers(state, active)
    repository_blockers = contract_blockers(state, active)
    requirements = _change_requirement_overview(root, state, active)
    quality = validation_summary(active.get("validation_matrix"))
    scope_audit = active.get("scope_audit")
    if governance_blockers:
        next_action = "govern"
    elif organization_blockers:
        next_action = "refresh_policy_scope"
    elif repository_blockers:
        next_action = "confirm_contract"
    elif capability_blockers:
        next_action = "build_capability"
    elif requirements["blockers"]:
        next_action = "normalize_requirements"
    elif isinstance(scope_audit, dict) and scope_audit.get("status") == "violated":
        next_action = "resolve_scope_violation"
    else:
        next_action = _next_action(active)
    result.update(
        {
            "CHANGE_DIR": str(directory),
            "CHANGE_FILE": str(directory / "change.md"),
            "TASKS_FILE": str(directory / "tasks.md"),
            "REVIEW_FILE": str(directory / "review.md"),
            "EVIDENCE_DIR": str(directory / "evidence"),
            "HANDOFF_DIR": str(directory / "handoff"),
            "governance_blockers": governance_blockers,
            "capability_blockers": capability_blockers,
            "policy_blockers": organization_blockers,
            "contract_blockers": repository_blockers,
            "requirements": requirements,
            "scope_audit": scope_audit,
            "quality": quality,
            "release_gate": _release_gate_summary(root, state, active),
            "next_action": next_action,
        }
    )
    return result


def _governance_blockers(state: dict[str, Any], active: dict[str, Any]) -> list[str]:
    recorded = active.get("governance_scopes", {})
    if not isinstance(recorded, dict):
        return ["invalid-governance-state"]
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    if not isinstance(scopes, dict):
        return sorted(recorded)
    return sorted(
        name
        for name in recorded
        if not isinstance(scopes.get(name), dict)
        or scopes[name].get("status") != "complete"
        or scopes[name].get("readiness") not in {"ready", "limited"}
        or scopes[name].get("drift_status", "clean") != "clean"
    )


def _next_action(active: dict[str, Any]) -> str:
    stages = active.get("stages")
    if not isinstance(stages, dict) or not stages:
        return "develop_or_close"
    if stages.get("design") != "complete":
        return "design"
    if stages.get("build") != "complete":
        return "build"
    if stages.get("review") != "approved":
        return "review"
    return "close"


def _valid_module(module: object) -> bool:
    return module is None or (
        isinstance(module, str)
        and bool(SLUG_RE.fullmatch(module))
        and module not in RESERVED_CHANGE_NAMES
    )


def _valid_governance_scopes(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(name, str)
        and bool(SLUG_RE.fullmatch(name))
        and readiness in {"ready", "limited"}
        for name, readiness in value.items()
    )


def _valid_change_control_state(active: dict[str, Any]) -> bool:
    allowed_paths = active.get("allowed_paths")
    excluded_paths = active.get("excluded_paths")
    skills = active.get("skills")
    baseline = active.get("baseline")
    matrix = active.get("validation_matrix")
    risk_level = active.get("risk_level")
    parent = active.get("parent")
    baseline_note = active.get("baseline_note")
    expansions = active.get("expansions")
    change_types = active.get("change_types")
    quality_baseline_snapshot = active.get("quality_baseline_snapshot")
    quality_baseline_status = active.get("quality_baseline_status")
    organization_policies = active.get("organization_policies")
    policy_exceptions = active.get("policy_exceptions")
    contracts = active.get("contracts")
    requirements = active.get("requirements")
    profile = active.get("profile")
    if (
        profile not in CHANGE_PROFILES
        or not isinstance(allowed_paths, list)
        or not isinstance(excluded_paths, list)
        or not isinstance(skills, list)
        or not all(
            isinstance(value, str)
            for value in (*allowed_paths, *excluded_paths, *skills)
        )
        or risk_level not in {"L1", "L2", "L3", "L4"}
        or not isinstance(baseline, dict)
        or not isinstance(baseline.get("snapshot"), str)
        or not isinstance(baseline.get("files"), dict)
        or not isinstance(matrix, dict)
        or (
            parent is not None
            and (not isinstance(parent, str) or not SLUG_RE.fullmatch(parent))
        )
        or (baseline_note is not None and not isinstance(baseline_note, str))
        or not isinstance(expansions, list)
        or not isinstance(change_types, list)
        or not all(isinstance(value, str) for value in change_types)
        or not isinstance(quality_baseline_snapshot, str)
        or not re.fullmatch(r"[0-9a-f]{64}", quality_baseline_snapshot)
        or quality_baseline_status not in {"complete", "limited"}
        or not isinstance(organization_policies, dict)
        or not all(
            isinstance(policy_id, str)
            and bool(SLUG_RE.fullmatch(policy_id))
            and isinstance(digest, str)
            and bool(re.fullmatch(r"[0-9a-f]{64}", digest))
            for policy_id, digest in organization_policies.items()
        )
        or not isinstance(policy_exceptions, list)
        or not all(
            isinstance(value, str) and bool(SLUG_RE.fullmatch(value))
            for value in policy_exceptions
        )
        or not isinstance(contracts, list)
        or not all(
            isinstance(value, str) and bool(SLUG_RE.fullmatch(value))
            for value in contracts
        )
        or not valid_requirement_state(requirements)
    ):
        return False
    try:
        if any(
            normalize_scope_path(value, label="Change path") != value
            for value in (*allowed_paths, *excluded_paths)
        ):
            return False
        if normalize_change_types(change_types) != change_types:
            return False
    except ValueError:
        return False
    if not all(SLUG_RE.fullmatch(name) for name in skills):
        return False
    if not re.fullmatch(r"[0-9a-f]{64}", baseline["snapshot"]):
        return False
    baseline_files = baseline["files"]
    try:
        if any(
            not isinstance(path, str)
            or normalize_scope_path(path, label="Baseline path") != path
            or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            for path, digest in baseline_files.items()
        ):
            return False
    except ValueError:
        return False
    if any(
        not isinstance(check_id, str)
        or not SLUG_RE.fullmatch(check_id)
        or not isinstance(check, dict)
        or check.get("kind") not in VALIDATION_KINDS
        or not isinstance(check.get("required"), bool)
        or check.get("result") not in {*VALIDATION_RESULTS, None}
        or check.get("execution") not in EXECUTION_MODES
        or (
            check.get("execution") == "external"
            and check.get("result") in {"passed", "failed"}
            and not isinstance(check.get("provider"), str)
        )
        or not isinstance(check.get("check_type"), str)
        or not isinstance(check.get("providers", []), list)
        or not isinstance(check.get("available"), bool)
        or not isinstance(check.get("sources", []), list)
        or not isinstance(check.get("evidence", []), list)
        or not isinstance(check.get("risk_links", []), list)
        or not isinstance(check.get("control_links", []), list)
        or not isinstance(check.get("target_paths", []), list)
        or not isinstance(check.get("artifact_refs", []), list)
        or check.get("provider") is not None
        and not isinstance(check.get("provider"), str)
        or check.get("command") is not None
        and not isinstance(check.get("command"), str)
        or check.get("environment") is not None
        and not isinstance(check.get("environment"), str)
        or check.get("updated_at") is not None
        and not isinstance(check.get("updated_at"), str)
        or not all(isinstance(value, str) for value in check.get("sources", []))
        or not all(isinstance(value, str) for value in check.get("evidence", []))
        or not all(isinstance(value, str) for value in check.get("providers", []))
        or not all(isinstance(value, str) for value in check.get("risk_links", []))
        or not all(isinstance(value, str) for value in check.get("control_links", []))
        or not all(isinstance(value, str) for value in check.get("target_paths", []))
        or not all(isinstance(value, str) for value in check.get("artifact_refs", []))
        or any(
            "://" not in value
            and (
                not value
                or Path(value).is_absolute()
                or ".." in Path(value).parts
                or value != Path(value).as_posix().strip("/")
            )
            for value in check.get("artifact_refs", [])
        )
        or any(
            not value
            or Path(value).is_absolute()
            or ".." in Path(value).parts
            or value != Path(value).as_posix().strip("/")
            for value in check.get("target_paths", [])
        )
        for check_id, check in matrix.items()
    ):
        return False
    try:
        for check in matrix.values():
            _validate_validation_targets(active, check.get("target_paths", []))
    except ProjectStateError:
        return False
    return True


def _valid_quality_state(value: object) -> bool:
    if not isinstance(value, dict) or not isinstance(value.get("updated_at"), str):
        return False
    baseline = value.get("baseline")
    if baseline is None:
        return True
    return (
        isinstance(baseline, dict)
        and isinstance(baseline.get("snapshot"), str)
        and bool(re.fullmatch(r"[0-9a-f]{64}", baseline["snapshot"]))
        and isinstance(baseline.get("status"), str)
        and isinstance(baseline.get("capabilities"), dict)
        and isinstance(baseline.get("categories"), list)
        and isinstance(baseline.get("gaps"), list)
        and isinstance(baseline.get("scanned_at"), str)
    )


def _require_governance_scopes(
    state: dict[str, Any], names: list[str]
) -> dict[str, str]:
    if len(names) != len(set(names)):
        raise ProjectStateError("Governance scopes cannot be repeated")
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    if not isinstance(scopes, dict):
        raise ProjectStateError("invalid Governance scopes in project state")
    result: dict[str, str] = {}
    for name in names:
        if not SLUG_RE.fullmatch(name):
            raise ProjectStateError("Governance scope must be lowercase kebab-case")
        scope = scopes.get(name)
        if not isinstance(scope, dict):
            raise ProjectStateError(f"unknown required Governance scope: {name}")
        readiness = scope.get("readiness")
        if scope.get("status") != "complete" or readiness not in {"ready", "limited"}:
            raise ProjectStateError(
                f"Governance scope is not ready for development: {name}"
            )
        result[name] = readiness
    return result


def _governance_scope_label(scopes: dict[str, str]) -> str:
    return (
        ", ".join(
            f"{scope} ({readiness})" for scope, readiness in sorted(scopes.items())
        )
        or "not-required"
    )


def _sync_change_governance(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> None:
    recorded = active.get("governance_scopes", {})
    if not _valid_governance_scopes(recorded):
        raise ProjectStateError("invalid Change Governance scopes")
    current = _require_governance_scopes(state, list(recorded))
    if current == recorded:
        return
    change_file = active_change_dir(root, state) / "change.md"
    if not change_file.is_file():
        raise ProjectStateError(f"missing active Change record: {change_file}")
    lines = change_file.read_text(encoding="utf-8").splitlines()
    matches = [
        index
        for index, line in enumerate(lines)
        if line.startswith("**Governance scopes**:")
    ]
    if len(matches) != 1:
        raise ProjectStateError(
            f"active Change must contain one Governance scopes field: {change_file}"
        )
    lines[matches[0]] = f"**Governance scopes**: {_governance_scope_label(current)}"
    _atomic_write(change_file, ("\n".join(lines) + "\n").encode("utf-8"))
    active["governance_scopes"] = current
    active["updated_at"] = now()
    write_state(root, state)


def _update_change_metadata(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> None:
    change_file = active_change_dir(root, state) / "change.md"
    if not change_file.is_file():
        raise ProjectStateError(f"missing active Change record: {change_file}")
    replacements = {
        "**Governance scopes**:": _governance_scope_label(active["governance_scopes"]),
        "**Skills**:": ", ".join(active["skills"]) or "not-required",
        "**Risk level**:": active["risk_level"],
        "**Change types**:": ", ".join(active["change_types"]),
        "- **Allowed paths**:": ", ".join(active["allowed_paths"]) or "not-restricted",
        "- **Protected paths**:": ", ".join(active["excluded_paths"]) or "none",
    }
    lines = change_file.read_text(encoding="utf-8").splitlines()
    for prefix, value in replacements.items():
        matches = [index for index, line in enumerate(lines) if line.startswith(prefix)]
        if len(matches) != 1:
            raise ProjectStateError(
                f"active Change must contain one {prefix} field: {change_file}"
            )
        lines[matches[0]] = f"{prefix} {value}"
    _atomic_write(change_file, ("\n".join(lines) + "\n").encode("utf-8"))


def _active_scope_findings(scope: dict[str, Any]) -> list[dict[str, Any]]:
    findings = scope.get("findings", [])
    if not isinstance(findings, list):
        raise ProjectStateError("invalid Governance findings")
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


def scan_quality(root: Path) -> dict[str, Any]:
    """Refresh the project test/tool capability baseline without running tools."""
    root = root.expanduser().resolve()
    state = load_state(root)
    baseline = inspect_quality_baseline(root)
    baseline["scanned_at"] = now()
    state["quality"] = {"baseline": baseline, "updated_at": now()}
    write_state(root, state)
    return quality_status(root, state=state)


def quality_status(
    root: Path, *, state: dict[str, Any] | None = None
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    current = state or load_state(root)
    result = {"project_root": str(root), **quality_overview(current)}
    active = current.get("active_change")
    if isinstance(active, dict):
        result["change"] = {
            "name": active["name"],
            "profile": active["profile"],
            "change_types": active["change_types"],
            "risk_level": active["risk_level"],
            "baseline_snapshot": active["quality_baseline_snapshot"],
            "baseline_status": active["quality_baseline_status"],
            "validation": validation_summary(active["validation_matrix"]),
        }
        result["release_gate"] = _release_gate_summary(root, current, active)
    else:
        result["change"] = None
        result["release_gate"] = None
    return result


def _ensure_quality_baseline(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    quality = state.get("quality")
    baseline = quality.get("baseline") if isinstance(quality, dict) else None
    if isinstance(baseline, dict):
        return baseline
    baseline = inspect_quality_baseline(root)
    baseline["scanned_at"] = now()
    state["quality"] = {"baseline": baseline, "updated_at": now()}
    return baseline


def _new_governance_validation(
    validation_id: str,
    *,
    source: str,
    control_links: list[str],
) -> dict[str, Any]:
    return {
        "kind": infer_validation_kind(validation_id),
        "check_type": infer_validation_kind(validation_id),
        "execution": "automatic",
        "providers": [],
        "available": False,
        "required": True,
        "sources": [source],
        "risk_links": [source],
        "control_links": sorted(control_links),
        "target_paths": [],
        "result": None,
        "command": None,
        "environment": None,
        "provider": None,
        "evidence": [],
        "artifact_refs": [],
        "updated_at": None,
    }


def _change_risk_and_validations(
    state: dict[str, Any], scope_names: list[str]
) -> tuple[str, dict[str, dict[str, Any]]]:
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    levels = ["L1"]
    matrix: dict[str, dict[str, Any]] = {}
    for scope_name in scope_names:
        scope = scopes.get(scope_name) if isinstance(scopes, dict) else None
        if not isinstance(scope, dict):
            continue
        controls = scope.get("controls", [])
        for finding in _active_scope_findings(scope):
            level = finding.get("risk_level")
            if level in {"L1", "L2", "L3", "L4"}:
                levels.append(level)
            source = f"{scope_name}/{finding['id']}"
            control_links = [
                f"{scope_name}/{control['id']}"
                for control in controls
                if isinstance(control, dict)
                and control.get("finding_id") == finding["id"]
            ]
            for validation_id in finding.get("validation_requirements", []):
                check = matrix.setdefault(
                    validation_id,
                    _new_governance_validation(
                        validation_id,
                        source=source,
                        control_links=control_links,
                    ),
                )
                check["sources"].append(source)
                check["risk_links"].append(source)
                check["control_links"].extend(control_links)
    for check in matrix.values():
        check["sources"] = sorted(set(check["sources"]))
        check["risk_links"] = sorted(set(check["risk_links"]))
        check["control_links"] = sorted(set(check["control_links"]))
    risk_level = max(levels, key=lambda value: int(value[1]))
    return risk_level, matrix


def _merge_validation_matrices(
    governance: dict[str, dict[str, Any]],
    policy: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    merged = {check_id: dict(check) for check_id, check in policy.items()}
    for check_id, check in governance.items():
        existing = merged.get(check_id)
        if existing is None:
            merged[check_id] = check
            continue
        for field in ("sources", "risk_links", "control_links"):
            existing[field] = sorted({*existing.get(field, []), *check.get(field, [])})
        existing["required"] = True
    return dict(sorted(merged.items()))


def _require_capabilities(root: Path, names: list[str]) -> None:
    if len(names) != len(set(names)):
        raise ProjectStateError("Change Skills cannot be repeated")
    from .skills import inspect_skill

    for name in names:
        if not SLUG_RE.fullmatch(name):
            raise ProjectStateError("Change Skill must be lowercase kebab-case")
        skill = inspect_skill(root, name)
        if skill.get("status") != "active":
            raise ProjectStateError(
                f"Change Skill is not active: {name} ({skill.get('status')})"
            )


def _capability_blockers(root: Path, active: dict[str, Any]) -> list[str]:
    from .skills import inspect_skill

    return sorted(
        name
        for name in active.get("skills", [])
        if inspect_skill(root, name).get("status") != "active"
    )


def _devora_owned_paths(state: dict[str, Any]) -> set[str]:
    result: set[str] = set()
    install_state = state.get("install", {})
    if not isinstance(install_state, dict):
        return result
    for owner in install_state.values():
        files = owner.get("files", {}) if isinstance(owner, dict) else {}
        if isinstance(files, dict):
            result.update(path for path in files if isinstance(path, str))
    return result


def _change_relative_path(name: str, module: object) -> Path:
    base = Path(".devora") / "changes"
    return base / str(module) / name if isinstance(module, str) else base / name


def start_change(
    root: Path,
    name: str,
    *,
    module: str | None = None,
    governance_scopes: list[str] | None = None,
    skills: list[str] | None = None,
    allowed_paths: list[str] | None = None,
    excluded_paths: list[str] | None = None,
    parent: str | None = None,
    baseline_note: str | None = None,
    change_types: list[str] | None = None,
    profile: str = "implementation",
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not SLUG_RE.fullmatch(name):
        raise ProjectStateError(
            "Change name must be lowercase kebab-case using letters, digits, and hyphens"
        )
    if name in RESERVED_CHANGE_NAMES:
        raise ProjectStateError(f"Change name is reserved: {name}")
    if profile not in CHANGE_PROFILES:
        raise ProjectStateError(
            "Change profile must be one of: " + ", ".join(sorted(CHANGE_PROFILES))
        )
    if not _valid_module(module):
        raise ProjectStateError(
            "Change module must be lowercase kebab-case and cannot be history"
        )
    state = load_state(root)
    required_governance = _require_governance_scopes(state, governance_scopes or [])
    selected_skills = sorted(skills or [])
    _require_capabilities(root, selected_skills)
    normalized_allowed = sorted(
        {
            normalize_scope_path(path, label="Allowed Change path")
            for path in allowed_paths or []
        }
    )
    normalized_excluded = sorted(
        {
            normalize_scope_path(path, label="Excluded Change path")
            for path in excluded_paths or []
        }
    )
    if parent is not None and not SLUG_RE.fullmatch(parent):
        raise ProjectStateError("Parent Change must be lowercase kebab-case")
    risk_level, governance_matrix = _change_risk_and_validations(
        state, list(required_governance)
    )
    quality_baseline = _ensure_quality_baseline(root, state)
    selected_change_types = normalize_change_types(
        change_types or infer_change_types(normalized_allowed)
    )
    captured_policies, policy_exceptions, policy_matrix, policy_risk = (
        policies_for_change(
            state,
            module=module,
            paths=normalized_allowed,
            change_types=selected_change_types,
        )
    )
    if policy_risk is not None and int(policy_risk[1]) > int(risk_level[1]):
        risk_level = policy_risk
    validation_matrix = _merge_validation_matrices(
        _merge_validation_matrices(governance_matrix, policy_matrix),
        build_policy_matrix(
            change_types=selected_change_types,
            risk_level=risk_level,
            baseline=quality_baseline,
            profile=profile,
        ),
    )
    if (
        profile == "implementation"
        and risk_level in {"L3", "L4"}
        and not normalized_allowed
    ):
        raise ProjectStateError(
            f"{risk_level} Change requires at least one explicit allowed path"
        )
    active = state.get("active_change")
    if isinstance(active, dict):
        if (
            active.get("name") == name
            and active.get("module") == module
            and set(active.get("governance_scopes", {})) == set(required_governance)
            and active.get("skills") == selected_skills
            and active.get("allowed_paths") == normalized_allowed
            and active.get("excluded_paths") == normalized_excluded
            and active.get("change_types") == selected_change_types
            and active.get("profile") == profile
        ):
            _sync_change_governance(root, state, active)
            return payload(root, state)
        raise ProjectStateError(
            f"Change {active.get('name')!r} is already active; finish or close it first"
        )

    relative = _change_relative_path(name, module)
    directory = root / relative
    _ensure_safe_project_path(root, directory, label="Change workspace")
    if directory.exists():
        raise ProjectStateError(f"Change workspace already exists: {directory}")
    directory.mkdir(parents=True)
    baseline = capture_project_files(
        root,
        ignored_paths=_devora_owned_paths(state),
    )
    if baseline["truncated"]:
        shutil.rmtree(directory)
        raise ProjectStateError(
            "Change baseline exceeded 50000 files; narrow the project before development"
        )
    if baseline["errors"]:
        shutil.rmtree(directory)
        raise ProjectStateError(
            "Change baseline could not read every project file: "
            + "; ".join(baseline["errors"])
        )
    if baseline["symlinks"]:
        shutil.rmtree(directory)
        raise ProjectStateError(
            "Change baseline contains symlinked business paths that cannot be audited: "
            + ", ".join(baseline["symlinks"])
        )
    _write_template_if_missing(
        directory / "change.md",
        "change.md",
        name,
        module=module,
        governance_scopes=required_governance,
        skills=selected_skills,
        risk_level=risk_level,
        allowed_paths=normalized_allowed,
        excluded_paths=normalized_excluded,
        baseline_note=baseline_note,
        parent=parent,
        change_types=selected_change_types,
        profile=profile,
    )
    tracked = risk_level in {"L3", "L4"} or profile != "implementation"
    if tracked:
        _write_template_if_missing(
            directory / "tasks.md", "tasks.md", name, module=module
        )
        (directory / "evidence").mkdir(exist_ok=True)
    timestamp = now()
    state["active_change"] = {
        "name": name,
        "profile": profile,
        "module": module,
        "governance_scopes": required_governance,
        "skills": selected_skills,
        "risk_level": risk_level,
        "change_types": selected_change_types,
        "quality_baseline_snapshot": quality_baseline["snapshot"],
        "quality_baseline_status": quality_baseline["status"],
        "organization_policies": captured_policies,
        "policy_exceptions": policy_exceptions,
        "contracts": [],
        "requirements": new_requirement_state(),
        "allowed_paths": normalized_allowed,
        "excluded_paths": normalized_excluded,
        "parent": parent,
        "baseline_note": baseline_note,
        "baseline": baseline,
        "scope_audit": None,
        "validation_matrix": validation_matrix,
        "expansions": [],
        "path": relative.as_posix(),
        "status": "in_progress",
        "workflow": "tracked" if tracked else "quick",
        "stage": None,
        "stages": {
            "design": "not_started",
            "build": "not_started",
            "review": "not_started",
        }
        if tracked
        else {},
        "artifacts": ["change.md", "evidence/", "tasks.md"]
        if tracked
        else ["change.md"],
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    write_state(root, state)
    return payload(root, state)


def _invalidate_requirement_dependent_work(
    active: dict[str, Any], *, previous_baseline: str
) -> None:
    """Require a fresh Design and evidence after material requirement changes."""
    stages = active.get("stages")
    had_dependent_work = previous_baseline == "confirmed" or (
        isinstance(stages, dict)
        and any(
            value not in {"not_started", "in_progress"} for value in stages.values()
        )
    )
    if not isinstance(stages, dict) or not stages:
        stages = {
            "design": "not_started",
            "build": "not_started",
            "review": "not_started",
        }
        active["stages"] = stages
    elif active.get("stage") == "design" and stages.get("design") == "in_progress":
        stages["build"] = "not_started"
        stages["review"] = "not_started"
    else:
        active["stage"] = None
        active["stages"] = {
            "design": "not_started",
            "build": "not_started",
            "review": "not_started",
        }
    active["workflow"] = "tracked"
    active["scope_audit"] = None
    if had_dependent_work:
        for check in active["validation_matrix"].values():
            check["result"] = None
            check["evidence"] = []
            check["artifact_refs"] = []
            check["updated_at"] = None


def record_requirement_source(
    root: Path,
    source_id: str,
    *,
    kind: str,
    location: str,
    status: str = "pending",
    summary: str | None = None,
    revision: str | None = None,
    digest: str | None = None,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    requirements = active["requirements"]
    previous_baseline = requirements["baseline"]["status"]
    changed = record_source(
        root,
        requirements,
        source_id,
        kind=kind,
        location=location,
        status=status,
        summary=summary,
        revision=revision,
        digest=digest,
        timestamp=now(),
    )
    if changed:
        _invalidate_requirement_dependent_work(
            active, previous_baseline=previous_baseline
        )
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def record_requirement_clarification(
    root: Path,
    clarification_id: str,
    *,
    kind: str,
    summary: str,
    source_ids: list[str],
    impact: str,
    material: bool = True,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    requirements = active["requirements"]
    previous_baseline = requirements["baseline"]["status"]
    add_clarification(
        requirements,
        clarification_id,
        kind=kind,
        summary=summary,
        source_ids=source_ids,
        impact=impact,
        material=material,
        timestamp=now(),
    )
    if material:
        _invalidate_requirement_dependent_work(
            active, previous_baseline=previous_baseline
        )
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def resolve_change_requirement(
    root: Path,
    clarification_id: str,
    *,
    resolution: str,
    actor: str,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    resolve_requirement_clarification(
        active["requirements"],
        clarification_id,
        resolution=resolution,
        actor=actor,
        timestamp=now(),
    )
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def confirm_change_requirements(
    root: Path,
    *,
    summary: str,
    acceptance_criteria: list[str],
    actor: str,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    confirm_requirement_baseline(
        root,
        active["requirements"],
        summary=summary,
        acceptance_criteria=acceptance_criteria,
        actor=actor,
        timestamp=now(),
    )
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def change_requirement_status(root: Path) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    return _change_requirement_overview(root, state, active)


def expand_change(
    root: Path,
    *,
    governance_scopes: list[str] | None = None,
    skills: list[str] | None = None,
    allowed_paths: list[str] | None = None,
    excluded_paths: list[str] | None = None,
    reason: str,
    change_types: list[str] | None = None,
) -> dict[str, Any]:
    """Expand an active Change without replacing its original file baseline."""
    root = root.expanduser().resolve()
    normalized_reason = " ".join(reason.split())
    if not normalized_reason:
        raise ProjectStateError("Change expansion reason cannot be empty")
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    combined_scope_names = sorted(
        {*active["governance_scopes"], *(governance_scopes or [])}
    )
    combined_governance = _require_governance_scopes(state, combined_scope_names)
    combined_skills = sorted({*active["skills"], *(skills or [])})
    _require_capabilities(root, combined_skills)
    combined_allowed = sorted(
        {
            *active["allowed_paths"],
            *(
                normalize_scope_path(path, label="Allowed Change path")
                for path in allowed_paths or []
            ),
        }
    )
    combined_excluded = sorted(
        {
            *active["excluded_paths"],
            *(
                normalize_scope_path(path, label="Excluded Change path")
                for path in excluded_paths or []
            ),
        }
    )
    risk_level, governance_matrix = _change_risk_and_validations(
        state, combined_scope_names
    )
    added_change_types = (
        change_types
        if change_types is not None
        else infer_change_types(allowed_paths or [])
        if allowed_paths
        else []
    )
    combined_change_types = normalize_change_types(
        [*active["change_types"], *added_change_types]
    )
    quality_baseline = _ensure_quality_baseline(root, state)
    captured_policies, policy_exceptions, policy_matrix, policy_risk = (
        policies_for_change(
            state,
            module=active.get("module"),
            paths=combined_allowed,
            change_types=combined_change_types,
        )
    )
    if policy_risk is not None and int(policy_risk[1]) > int(risk_level[1]):
        risk_level = policy_risk
    inherited_matrix = _merge_validation_matrices(
        _merge_validation_matrices(governance_matrix, policy_matrix),
        build_policy_matrix(
            change_types=combined_change_types,
            risk_level=risk_level,
            baseline=quality_baseline,
            profile=active["profile"],
        ),
    )
    if (
        active["profile"] == "implementation"
        and risk_level in {"L3", "L4"}
        and not combined_allowed
    ):
        raise ProjectStateError(
            f"{risk_level} Change requires at least one explicit allowed path"
        )
    matrix = active["validation_matrix"]
    for validation_id, inherited in inherited_matrix.items():
        if validation_id in matrix:
            existing = matrix[validation_id]
            existing["required"] = True
            existing["sources"] = inherited["sources"]
            for key in (
                "kind",
                "check_type",
                "execution",
                "providers",
                "available",
            ):
                existing[key] = inherited[key]
            if existing.get("result") is None:
                existing["provider"] = inherited["provider"]
        else:
            matrix[validation_id] = inherited
    original_snapshot = active["baseline"]["snapshot"]
    previous_quality_baseline = {
        "snapshot": active["quality_baseline_snapshot"],
        "status": active["quality_baseline_status"],
    }
    quality_baseline_changed = previous_quality_baseline != {
        "snapshot": quality_baseline["snapshot"],
        "status": quality_baseline["status"],
    }
    additions = {
        "governance_scopes": sorted(
            set(combined_scope_names) - set(active["governance_scopes"])
        ),
        "skills": sorted(set(combined_skills) - set(active["skills"])),
        "allowed_paths": sorted(set(combined_allowed) - set(active["allowed_paths"])),
        "excluded_paths": sorted(
            set(combined_excluded) - set(active["excluded_paths"])
        ),
        "change_types": sorted(
            set(combined_change_types) - set(active["change_types"])
        ),
        "quality_baseline": (
            [f"{quality_baseline['status']}:{quality_baseline['snapshot']}"]
            if quality_baseline_changed
            else []
        ),
    }
    if not any(additions.values()):
        raise ProjectStateError(
            "Change expansion must add scope, Skill, paths, or a changed quality baseline"
        )
    active["governance_scopes"] = combined_governance
    active["skills"] = combined_skills
    active["allowed_paths"] = combined_allowed
    active["excluded_paths"] = combined_excluded
    active["risk_level"] = risk_level
    active["change_types"] = combined_change_types
    active["quality_baseline_snapshot"] = quality_baseline["snapshot"]
    active["quality_baseline_status"] = quality_baseline["status"]
    active["organization_policies"] = captured_policies
    active["policy_exceptions"] = policy_exceptions
    active["validation_matrix"] = matrix
    active["workflow"] = "tracked"
    active["stage"] = None
    active["stages"] = {
        "design": "not_started",
        "build": "not_started",
        "review": "not_started",
    }
    expansions = active.setdefault("expansions", [])
    if not isinstance(expansions, list):
        raise ProjectStateError("invalid Change expansion history")
    expansions.append(
        {
            "reason": normalized_reason,
            "additions": additions,
            "quality_baseline": {
                "previous": previous_quality_baseline,
                "adopted": {
                    "snapshot": quality_baseline["snapshot"],
                    "status": quality_baseline["status"],
                },
            },
            "expanded_at": now(),
        }
    )
    active["updated_at"] = now()
    _update_change_metadata(root, state, active)
    if active["baseline"]["snapshot"] != original_snapshot:
        raise ProjectStateError("Change expansion cannot replace its original baseline")
    write_state(root, state)
    if risk_level in {"L3", "L4"} or active["profile"] != "implementation":
        return ensure_artifacts(root, {"tasks", "evidence"})
    return payload(root, state)


def refresh_change_policies(root: Path, *, reason: str) -> dict[str, Any]:
    """Explicitly adopt current organization policy and exception state."""
    root = root.expanduser().resolve()
    normalized_reason = " ".join(reason.split())
    if not normalized_reason:
        raise ProjectStateError("Policy refresh reason cannot be empty")
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    blockers = policy_blockers(state, active)
    if not blockers:
        raise ProjectStateError("Change organization policies are already current")
    governance_risk, governance_matrix = _change_risk_and_validations(
        state, list(active["governance_scopes"])
    )
    captured, exceptions, policy_matrix, policy_risk = policies_for_change(
        state,
        module=active.get("module"),
        paths=active["allowed_paths"],
        change_types=active["change_types"],
    )
    risk_level = governance_risk
    if policy_risk is not None and int(policy_risk[1]) > int(risk_level[1]):
        risk_level = policy_risk
    if (
        active["profile"] == "implementation"
        and risk_level in {"L3", "L4"}
        and not active["allowed_paths"]
    ):
        raise ProjectStateError(
            f"{risk_level} policy refresh requires at least one explicit allowed path"
        )
    quality_baseline = _ensure_quality_baseline(root, state)
    active["risk_level"] = risk_level
    active["organization_policies"] = captured
    active["policy_exceptions"] = exceptions
    active["validation_matrix"] = _merge_validation_matrices(
        _merge_validation_matrices(governance_matrix, policy_matrix),
        build_policy_matrix(
            change_types=active["change_types"],
            risk_level=risk_level,
            baseline=quality_baseline,
            profile=active["profile"],
        ),
    )
    active["workflow"] = "tracked"
    active["stage"] = None
    active["stages"] = {
        "design": "not_started",
        "build": "not_started",
        "review": "not_started",
    }
    active["expansions"].append(
        {
            "reason": normalized_reason,
            "additions": {"organization_policies": blockers},
            "expanded_at": now(),
        }
    )
    active["updated_at"] = now()
    _update_change_metadata(root, state, active)
    write_state(root, state)
    if risk_level in {"L3", "L4"}:
        return ensure_artifacts(root, {"tasks", "evidence"})
    return payload(root, state)


def ensure_artifacts(root: Path, names: set[str]) -> dict[str, Any]:
    unknown = names - ARTIFACTS
    if unknown:
        raise ProjectStateError(
            f"unknown Change artifacts: {', '.join(sorted(unknown))}"
        )
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    directory = active_change_dir(root, state)
    change_name = str(active.get("name"))
    module = active.get("module")
    if "tasks" in names:
        _write_template_if_missing(
            directory / "tasks.md", "tasks.md", change_name, module=module
        )
    if "review" in names:
        _write_template_if_missing(
            directory / "review.md", "review.md", change_name, module=module
        )
    if "evidence" in names:
        (directory / "evidence").mkdir(exist_ok=True)
    if "handoff" in names:
        handoff = directory / "handoff"
        handoff.mkdir(exist_ok=True)
        _write_template_if_missing(
            handoff / "handoff.md", "handoff.md", change_name, module=module
        )

    artifacts = set(active.get("artifacts", []))
    artifacts.update(
        "handoff/"
        if name == "handoff"
        else "evidence/"
        if name == "evidence"
        else f"{name}.md"
        for name in names
    )
    active["artifacts"] = sorted(artifacts)
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def _calculate_scope_audit(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> dict[str, Any]:
    current = capture_project_files(
        root,
        ignored_paths=_devora_owned_paths(state),
    )
    audit = compare_project_files(
        active["baseline"],
        current,
        allowed_paths=active["allowed_paths"],
        excluded_paths=active["excluded_paths"],
    )
    if (
        active.get("profile") in {"validation-only", "governance-only"}
        and audit["changed"]
    ):
        audit["unexpected"] = sorted({*audit["unexpected"], *audit["changed"]})
        audit["status"] = "violated"
        audit["profile_violation"] = "read-only-profile"
    if audit["current_truncated"] or audit["errors"]:
        audit["status"] = "incomplete"
    active["scope_audit"] = audit
    active["updated_at"] = now()
    evidence_dir = active_change_dir(root, state) / "evidence"
    if evidence_dir.is_dir():
        _write_quality_evidence(root, state, active)
    return audit


def _write_quality_evidence(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> None:
    evidence_dir = active_change_dir(root, state) / "evidence"
    _ensure_safe_project_path(root, evidence_dir, label="Change evidence")
    evidence_dir.mkdir(exist_ok=True)
    evidence_payload = {
        "change": active["name"],
        "profile": active["profile"],
        "risk_level": active["risk_level"],
        "change_types": active["change_types"],
        "quality_baseline_snapshot": active["quality_baseline_snapshot"],
        "quality_baseline_status": active["quality_baseline_status"],
        "governance_scopes": active["governance_scopes"],
        "skills": active["skills"],
        "allowed_paths": active["allowed_paths"],
        "excluded_paths": active["excluded_paths"],
        "requirements": _change_requirement_overview(root, state, active),
        "baseline_snapshot": active["baseline"]["snapshot"],
        "scope_audit": active.get("scope_audit"),
        "summary": validation_summary(active["validation_matrix"]),
        "matrix": active["validation_matrix"],
    }
    _atomic_write(
        evidence_dir / "validation.json",
        (json.dumps(evidence_payload, ensure_ascii=False, indent=2) + "\n").encode(
            "utf-8"
        ),
    )


def audit_change_scope(root: Path) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    _sync_change_governance(root, state, active)
    _require_capabilities(root, active["skills"])
    _calculate_scope_audit(root, state, active)
    write_state(root, state)
    return payload(root, state)


def record_validation(
    root: Path,
    validation_id: str,
    *,
    result: str,
    evidence: list[str],
    kind: str | None = None,
    command: str | None = None,
    environment: str | None = None,
    required: bool = True,
    execution: str | None = None,
    provider: str | None = None,
    target_paths: list[str] | None = None,
    risk_links: list[str] | None = None,
    control_links: list[str] | None = None,
    artifact_refs: list[str] | None = None,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if not SLUG_RE.fullmatch(validation_id):
        raise ProjectStateError("Validation ID must be lowercase kebab-case")
    if result not in VALIDATION_RESULTS:
        raise ProjectStateError(
            "Validation result must be one of: " + ", ".join(sorted(VALIDATION_RESULTS))
        )
    selected_kind = kind or infer_validation_kind(validation_id)
    if selected_kind not in VALIDATION_KINDS:
        raise ProjectStateError(
            "Validation kind must be one of: " + ", ".join(sorted(VALIDATION_KINDS))
        )
    normalized_evidence = [" ".join(value.split()) for value in evidence]
    if not normalized_evidence or not all(normalized_evidence):
        raise ProjectStateError("Validation result requires non-empty evidence")
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    matrix = active["validation_matrix"]
    existing = matrix.get(validation_id)
    if result == "not_applicable" and isinstance(existing, dict):
        sources = existing.get("sources", [])
        if (
            existing.get("risk_links")
            or existing.get("control_links")
            or (
                validation_id == "dependency-vulnerability-audit"
                and existing.get("providers")
            )
            or any(
                isinstance(source, str)
                and (
                    source.startswith(("risk-policy:", "organization-policy:"))
                    or source == "change-type:dependency"
                )
                for source in sources
            )
        ):
            raise ProjectStateError(
                f"Risk- or control-required Validation cannot be not applicable: {validation_id}"
            )
    if (
        isinstance(existing, dict)
        and existing.get("required") is True
        and existing.get("sources")
        and not required
    ):
        raise ProjectStateError(
            f"Risk-required Validation cannot be made optional: {validation_id}"
        )
    sources = existing.get("sources", []) if isinstance(existing, dict) else []
    selected_execution = execution or (
        existing.get("execution", "automatic")
        if isinstance(existing, dict)
        else "automatic"
    )
    if selected_execution not in EXECUTION_MODES:
        raise ProjectStateError(
            "Validation execution must be one of: " + ", ".join(sorted(EXECUTION_MODES))
        )
    normalized_provider = " ".join(provider.split()) if provider else None
    if (
        selected_execution == "external"
        and result in {"passed", "failed"}
        and not normalized_provider
    ):
        raise ProjectStateError("External Validation requires a provider")
    normalized_targets = sorted(
        {
            normalize_scope_path(value, label="Validation target path")
            for value in (target_paths or [])
        }
    )
    _validate_validation_targets(active, normalized_targets)
    inherited_risks = (
        existing.get("risk_links", []) if isinstance(existing, dict) else []
    )
    inherited_controls = (
        existing.get("control_links", []) if isinstance(existing, dict) else []
    )
    normalized_risks = sorted({*inherited_risks, *(risk_links or [])})
    normalized_controls = sorted({*inherited_controls, *(control_links or [])})
    _validate_governance_links(
        state,
        active,
        risk_links=normalized_risks,
        control_links=normalized_controls,
    )
    normalized_artifacts = _normalize_artifact_refs(root, artifact_refs or [])
    providers = existing.get("providers", []) if isinstance(existing, dict) else []
    if normalized_provider:
        providers = sorted({*providers, normalized_provider})
    matrix[validation_id] = {
        "kind": selected_kind,
        "check_type": (
            existing.get("check_type", selected_kind)
            if isinstance(existing, dict)
            else selected_kind
        ),
        "execution": selected_execution,
        "providers": providers,
        "available": bool(
            (isinstance(existing, dict) and existing.get("available"))
            or result in {"passed", "failed"}
        ),
        "required": bool(
            required
            or (
                isinstance(existing, dict)
                and existing.get("required")
                and existing.get("sources")
            )
        ),
        "sources": sources,
        "risk_links": normalized_risks,
        "control_links": normalized_controls,
        "target_paths": normalized_targets,
        "result": result,
        "command": " ".join(command.split()) if command else None,
        "environment": " ".join(environment.split()) if environment else None,
        "provider": normalized_provider,
        "evidence": normalized_evidence,
        "artifact_refs": normalized_artifacts,
        "updated_at": now(),
    }
    directory = active_change_dir(root, state)
    evidence_dir = directory / "evidence"
    _ensure_safe_project_path(root, evidence_dir, label="Change evidence")
    evidence_dir.mkdir(exist_ok=True)
    artifacts = set(active.get("artifacts", []))
    artifacts.add("evidence/")
    active["artifacts"] = sorted(artifacts)
    active["updated_at"] = now()
    _write_quality_evidence(root, state, active)
    write_state(root, state)
    return payload(root, state)


def _validate_validation_targets(active: dict[str, Any], targets: list[str]) -> None:
    # Targets describe read-only validation coverage. Mutation authorization is
    # enforced independently by the baseline scope audit.
    del active, targets


def _validate_governance_links(
    state: dict[str, Any],
    active: dict[str, Any],
    *,
    risk_links: list[str],
    control_links: list[str],
) -> None:
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    active_scopes = set(active.get("governance_scopes", {}))
    for link, collection in (
        *((link, "finding") for link in risk_links),
        *((link, "control") for link in control_links),
    ):
        parts = link.split("/")
        if len(parts) != 2 or parts[0] not in active_scopes:
            raise ProjectStateError(
                f"Validation {collection} link is outside the Change: {link}"
            )
        scope = scopes.get(parts[0]) if isinstance(scopes, dict) else None
        items = scope.get(f"{collection}s", []) if isinstance(scope, dict) else []
        if not any(
            isinstance(item, dict) and item.get("id") == parts[1] for item in items
        ):
            raise ProjectStateError(f"Unknown Validation {collection} link: {link}")


def _normalize_artifact_refs(root: Path, values: list[str]) -> list[str]:
    normalized: set[str] = set()
    for raw in values:
        value = raw.strip()
        if not value:
            raise ProjectStateError("Validation artifact reference cannot be empty")
        if "://" in value:
            normalized.add(value)
            continue
        relative = normalize_scope_path(value, label="Validation artifact reference")
        path = root / relative
        _ensure_safe_project_path(root, path, label="Validation artifact")
        if not path.is_file():
            raise ProjectStateError(f"Validation artifact does not exist: {relative}")
        if _is_executable_evidence_path(relative):
            raise ProjectStateError(
                "Validation evidence cannot use a source-code extension inside "
                f".devora; store it as .snapshot, .json, .log, or .txt: {relative}"
            )
        normalized.add(relative)
    return sorted(normalized)


_EXECUTABLE_EVIDENCE_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".dart",
    ".ex",
    ".exs",
    ".go",
    ".h",
    ".hpp",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".kts",
    ".mjs",
    ".mts",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".scala",
    ".sh",
    ".swift",
    ".ts",
    ".tsx",
    ".vue",
}


def _is_executable_evidence_path(relative: str) -> bool:
    path = Path(relative)
    return (
        ".devora" in path.parts
        and "evidence" in path.parts
        and path.suffix.lower() in _EXECUTABLE_EVIDENCE_SUFFIXES
    )


def _release_gate_summary(
    root: Path, state: dict[str, Any], active: dict[str, Any]
) -> dict[str, Any]:
    governance_blockers = _governance_blockers(state, active)
    capability_blockers = _capability_blockers(root, active)
    organization_blockers = policy_blockers(state, active)
    repository_blockers = contract_blockers(state, active)
    requirements = _change_requirement_overview(root, state, active)
    requirement_issues = requirements["blockers"]
    scope = active.get("scope_audit")
    scope_status = scope.get("status") if isinstance(scope, dict) else "pending"
    validation = validation_summary(active.get("validation_matrix"))
    stages = active.get("stages", {})
    review_required = active.get("workflow") == "tracked"
    review_status = stages.get("review") if isinstance(stages, dict) else None
    blockers: list[str] = []
    blockers.extend(f"governance:{name}" for name in governance_blockers)
    blockers.extend(f"skill:{name}" for name in capability_blockers)
    blockers.extend(f"policy:{name}" for name in organization_blockers)
    blockers.extend(f"contract:{name}" for name in repository_blockers)
    blockers.extend(f"requirement:{name}" for name in requirement_issues)
    if active["quality_baseline_status"] != "complete":
        blockers.append(f"quality-baseline:{active['quality_baseline_status']}")
    if scope_status != "clean":
        blockers.append(f"scope:{scope_status}")
    blockers.extend(f"validation:{name}" for name in validation["failed"])
    blockers.extend(f"validation:{name}" for name in validation["blocked"])
    blockers.extend(f"validation:{name}" for name in validation["pending"])
    if review_required and review_status in {"changes_required", "blocked"}:
        blockers.append(f"review:{review_status.replace('_', '-')}")
    if (
        governance_blockers
        or capability_blockers
        or organization_blockers
        or repository_blockers
        or requirement_issues
        or active["quality_baseline_status"] != "complete"
        or scope_status
        in {
            "violated",
            "incomplete",
        }
        or validation["status"] in {"failed", "blocked"}
        or review_required
        and review_status in {"changes_required", "blocked"}
    ):
        decision = "blocked"
    elif scope_status != "clean" or validation["status"] != "passed":
        decision = "pending"
    elif review_required and review_status != "approved":
        decision = "awaiting_approval"
        blockers.append("review:explicit-approval")
    else:
        decision = "ready"
    matrix = active.get("validation_matrix", {})
    executions = {
        mode: sorted(
            check_id
            for check_id, check in matrix.items()
            if isinstance(check, dict) and check.get("execution") == mode
        )
        for mode in sorted(EXECUTION_MODES)
    }
    security_results = [
        {
            "id": check_id,
            "check_type": check.get("check_type"),
            "result": check.get("result"),
            "provider": check.get("provider"),
            "risk_links": check.get("risk_links", []),
            "control_links": check.get("control_links", []),
            "target_paths": check.get("target_paths", []),
            "artifact_refs": check.get("artifact_refs", []),
        }
        for check_id, check in sorted(matrix.items())
        if isinstance(check, dict) and check.get("kind") == "security"
    ]
    optional_advisories = sorted(
        check_id
        for check_id, check in matrix.items()
        if isinstance(check, dict)
        and check.get("required") is False
        and check.get("result") in {"failed", "blocked", "not_run", None}
    )
    return {
        "change": active["name"],
        "profile": active["profile"],
        "decision": decision,
        "risk_level": active["risk_level"],
        "change_types": active["change_types"],
        "quality_baseline_snapshot": active["quality_baseline_snapshot"],
        "quality_baseline_status": active["quality_baseline_status"],
        "governance_scopes": active["governance_scopes"],
        "skills": active["skills"],
        "organization_policies": active["organization_policies"],
        "policy_exceptions": active["policy_exceptions"],
        "contracts": active["contracts"],
        "requirements": requirements,
        "allowed_paths": active["allowed_paths"],
        "excluded_paths": active["excluded_paths"],
        "scope_status": scope_status,
        "scope_audit": scope if isinstance(scope, dict) else None,
        "validation": validation,
        "review_required": review_required,
        "review_status": review_status,
        "blockers": sorted(set(blockers)),
        "optional_advisories": optional_advisories,
        "executions": executions,
        "checks": matrix,
        "security_results": security_results,
    }


def _release_markdown(active: dict[str, Any], gate: dict[str, Any]) -> str:
    lines = [
        f"# Release Readiness: {active['name']}",
        "",
        f"- **Decision**: {gate['decision']}",
        f"- **Profile**: {gate['profile']}",
        f"- **Risk level**: {gate['risk_level']}",
        f"- **Change types**: {', '.join(gate['change_types'])}",
        f"- **Quality baseline**: {gate['quality_baseline_status']}",
        f"- **Scope audit**: {gate['scope_status']}",
        f"- **Validation**: {gate['validation']['status']}",
        f"- **Requirements**: {gate['requirements']['status']}",
        f"- **Review**: {gate['review_status'] or 'not-required'}",
        "",
        "## Blockers",
        "",
        *(f"- {value}" for value in gate["blockers"]),
    ]
    if not gate["blockers"]:
        lines.append("- None")
    lines.extend(("", "## Validation Matrix", ""))
    for check_id, check in sorted(active["validation_matrix"].items()):
        lines.append(
            f"- **{check_id}**: {check.get('result') or 'not_run'} "
            f"({check.get('execution')}, {check.get('check_type')})"
        )
        if check.get("provider"):
            lines.append(f"  - Provider: {check['provider']}")
        for evidence in check.get("evidence", []):
            lines.append(f"  - Evidence: {evidence}")
        for artifact in check.get("artifact_refs", []):
            lines.append(f"  - Artifact: {artifact}")
    lines.extend(("", "## Optional Advisories", ""))
    lines.extend(f"- {value}" for value in gate["optional_advisories"])
    if not gate["optional_advisories"]:
        lines.append("- None")
    return "\n".join(lines) + "\n"


def release_readiness(root: Path) -> dict[str, Any]:
    """Audit the active Change and export an independently reviewable release gate."""
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    _sync_change_governance(root, state, active)
    state = load_state(root)
    active = state["active_change"]
    _calculate_scope_audit(root, state, active)
    gate = _release_gate_summary(root, state, active)
    evidence_dir = active_change_dir(root, state) / "evidence"
    _ensure_safe_project_path(root, evidence_dir, label="Change evidence")
    evidence_dir.mkdir(exist_ok=True)
    artifacts = set(active.get("artifacts", []))
    artifacts.add("evidence/")
    active["artifacts"] = sorted(artifacts)
    active["updated_at"] = now()
    _atomic_write(
        evidence_dir / "release-readiness.json",
        (json.dumps(gate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    _atomic_write(
        evidence_dir / "release-readiness.md",
        _release_markdown(active, gate).encode("utf-8"),
    )
    _write_quality_evidence(root, state, active)
    write_state(root, state)
    return {
        **payload(root, state),
        "release_gate": gate,
        "release_json": str(evidence_dir / "release-readiness.json"),
        "release_markdown": str(evidence_dir / "release-readiness.md"),
    }


def _assert_change_controls(
    root: Path,
    state: dict[str, Any],
    active: dict[str, Any],
    *,
    require_validation: bool = True,
) -> None:
    governance_blockers = _governance_blockers(state, active)
    if governance_blockers:
        raise ProjectStateError(
            "Change has incomplete or drifted Governance: "
            + ", ".join(governance_blockers)
        )
    blockers = _capability_blockers(root, active)
    if blockers:
        raise ProjectStateError(
            "Change has stale or inactive Skills: " + ", ".join(blockers)
        )
    organization_blockers = policy_blockers(state, active)
    if organization_blockers:
        raise ProjectStateError(
            "Change organization policies changed: " + ", ".join(organization_blockers)
        )
    repository_blockers = contract_blockers(state, active)
    if repository_blockers:
        raise ProjectStateError(
            "Change repository contracts are not confirmed: "
            + ", ".join(repository_blockers)
        )
    requirement_issues = requirement_blockers(
        root,
        active["requirements"],
        allowed_drift_locations=_allowed_requirement_drift_locations(state, active),
    )
    if requirement_issues:
        raise ProjectStateError(
            "Change requirements are not confirmed: " + ", ".join(requirement_issues)
        )
    audit = _calculate_scope_audit(root, state, active)
    write_state(root, state)
    if audit["status"] != "clean":
        paths = [*audit["unexpected"], *audit["excluded_changes"]]
        detail = ", ".join(paths) if paths else "baseline scan incomplete"
        raise ProjectStateError(f"Change scope audit is not clean: {detail}")
    quality = validation_summary(active["validation_matrix"])
    if require_validation and quality["status"] != "passed":
        blockers = [*quality["failed"], *quality["blocked"], *quality["pending"]]
        raise ProjectStateError(
            f"Change validation is {quality['status']}: " + ", ".join(blockers)
        )


def setup_stage(root: Path, stage: str) -> dict[str, Any]:
    if stage not in STAGES:
        raise ProjectStateError(f"unsupported Change stage: {stage}")
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    _sync_change_governance(root, state, active)
    _require_capabilities(root, active["skills"])
    stages = active.get("stages")
    if not isinstance(stages, dict) or not stages:
        stages = {
            "design": "not_started",
            "build": "not_started",
            "review": "not_started",
        }
        active["stages"] = stages
        active["workflow"] = "tracked"
    if stage == "build":
        if stages.get("design") != "complete":
            raise ProjectStateError("Design must be complete before Build")
        requirement_issues = requirement_blockers(
            root,
            active["requirements"],
            allowed_drift_locations=_allowed_requirement_drift_locations(state, active),
        )
        if requirement_issues:
            raise ProjectStateError(
                "Requirements must be confirmed before Build: "
                + ", ".join(requirement_issues)
            )
        ensure_artifacts(root, {"tasks"})
        state = load_state(root)
        active = state["active_change"]
        stages = active["stages"]
    elif stage == "review":
        if stages.get("build") != "complete":
            raise ProjectStateError("Build must be complete before Review")
        ensure_artifacts(root, {"review"})
        state = load_state(root)
        active = state["active_change"]
        stages = active["stages"]
    stages[stage] = "in_progress"
    active["stage"] = stage
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def complete_stage(
    root: Path, stage: str, *, result: str | None = None
) -> dict[str, Any]:
    if stage not in STAGES:
        raise ProjectStateError(f"unsupported Change stage: {stage}")
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict) or active.get("stage") != stage:
        raise ProjectStateError(f"{stage.title()} is not the active Change stage")
    _sync_change_governance(root, state, active)
    _require_capabilities(root, active["skills"])
    stages = active.get("stages")
    if not isinstance(stages, dict):
        raise ProjectStateError("invalid Change stages")
    if stage == "review":
        normalized = (result or "awaiting_human").lower()
        if normalized not in REVIEW_RESULTS:
            raise ProjectStateError(f"unsupported Review result: {normalized}")
        if normalized in {"awaiting_human", "approved"}:
            _assert_change_controls(root, state, active)
        stages[stage] = normalized
    else:
        if stage == "design":
            requirement_issues = requirement_blockers(
                root,
                active["requirements"],
                allowed_drift_locations=_allowed_requirement_drift_locations(
                    state, active
                ),
            )
            if requirement_issues:
                raise ProjectStateError(
                    "Requirements must be confirmed before completing Design: "
                    + ", ".join(requirement_issues)
                )
        if stage == "build":
            # Build completion means the planned work or validation execution is
            # finished. Quality failures remain release blockers and become
            # formal Review input instead of deadlocking the workflow.
            _assert_change_controls(root, state, active, require_validation=False)
        stages[stage] = "complete"
    active["updated_at"] = now()
    write_state(root, state)
    return payload(root, state)


def _history_destination(history_dir: Path, date: str, name: str) -> tuple[Path, Path]:
    stem = f"{date}-{name}"
    suffix = 1
    while True:
        candidate = stem if suffix == 1 else f"{stem}-{suffix}"
        record = history_dir / f"{candidate}.md"
        details = history_dir / candidate
        if not record.exists() and not details.exists():
            return record, details
        suffix += 1


def _assert_no_symlinks(directory: Path) -> None:
    for item in (directory, *directory.rglob("*")):
        if item.is_symlink():
            raise ProjectStateError(
                f"refusing to archive symlinked Change content: {item}"
            )


def close_change(root: Path, result: str) -> dict[str, Any]:
    normalized = result.lower()
    if normalized not in CLOSE_RESULTS:
        raise ProjectStateError(f"unsupported Change close result: {result}")
    root = root.expanduser().resolve()
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    _sync_change_governance(root, state, active)
    stages = active.get("stages")
    if normalized == "approved" and (
        not isinstance(stages, dict) or stages.get("review") != "approved"
    ):
        raise ProjectStateError(
            "Change cannot close as approved before explicit Review approval"
        )
    if isinstance(stages, dict) and stages and normalized == "completed":
        raise ProjectStateError(
            "a tracked Change must close as approved, closed, or abandoned"
        )
    if normalized in {"completed", "approved"}:
        _assert_change_controls(root, state, active)
        gate_payload = release_readiness(root)
        if gate_payload["release_gate"]["decision"] != "ready":
            raise ProjectStateError(
                "Change is not release ready: "
                + ", ".join(gate_payload["release_gate"]["blockers"])
            )
        state = load_state(root)
        active = state["active_change"]

    directory = active_change_dir(root, state)
    _assert_no_symlinks(directory)
    change_file = directory / "change.md"
    if not change_file.is_file():
        raise ProjectStateError(f"missing active Change record: {change_file}")

    module = active.get("module")
    history_dir = root / ".devora" / "changes" / "history"
    if isinstance(module, str):
        history_dir = history_dir / module
    _ensure_safe_project_path(root, history_dir, label="Change history")
    history_dir.mkdir(parents=True, exist_ok=True)
    closed_at = now()
    date = closed_at[:10]
    name = str(active.get("name"))
    history_file, details_dir = _history_destination(history_dir, date, name)

    sections = [
        "---",
        f"change: {json.dumps(name, ensure_ascii=False)}",
        f"module: {json.dumps(module, ensure_ascii=False)}",
        f"result: {json.dumps(normalized)}",
        f"profile: {json.dumps(active.get('profile'))}",
        f"risk_level: {json.dumps(active.get('risk_level'))}",
        f"change_types: {json.dumps(active.get('change_types', []))}",
        f"quality_baseline_snapshot: {json.dumps(active.get('quality_baseline_snapshot'))}",
        f"quality_baseline_status: {json.dumps(active.get('quality_baseline_status'))}",
        f"organization_policies: {json.dumps(active.get('organization_policies', {}), ensure_ascii=False)}",
        f"policy_exceptions: {json.dumps(active.get('policy_exceptions', []), ensure_ascii=False)}",
        f"contracts: {json.dumps(active.get('contracts', []), ensure_ascii=False)}",
        f"requirements: {json.dumps(active.get('requirements', {}), ensure_ascii=False)}",
        f"parent: {json.dumps(active.get('parent'), ensure_ascii=False)}",
        f"skills: {json.dumps(active.get('skills', []), ensure_ascii=False)}",
        f"expansions: {json.dumps(active.get('expansions', []), ensure_ascii=False)}",
        f"scope_audit: {json.dumps((active.get('scope_audit') or {}).get('status'))}",
        f"validation: {json.dumps(validation_summary(active.get('validation_matrix')).get('status'))}",
        f"release_decision: {json.dumps(_release_gate_summary(root, state, active).get('decision'))}",
        f"created_at: {json.dumps(active.get('created_at'))}",
        f"closed_at: {json.dumps(closed_at)}",
        "---",
        "",
        change_file.read_text(encoding="utf-8").rstrip(),
    ]
    for filename, heading in (
        ("tasks.md", "Task Record"),
        ("review.md", "Review Record"),
    ):
        source = directory / filename
        if source.is_file():
            sections.extend(
                ("", f"## {heading}", "", source.read_text(encoding="utf-8").rstrip())
            )
    _atomic_write(history_file, ("\n".join(sections).rstrip() + "\n").encode("utf-8"))

    details = [
        item
        for item in directory.iterdir()
        if item.name not in {"change.md", "tasks.md", "review.md"}
    ]
    if details:
        details_dir.mkdir(parents=True)
        for item in details:
            shutil.move(str(item), details_dir / item.name)

    entry = {
        "name": name,
        "module": module,
        "result": normalized,
        "profile": active.get("profile"),
        "risk_level": active.get("risk_level"),
        "change_types": active.get("change_types", []),
        "quality_baseline_snapshot": active.get("quality_baseline_snapshot"),
        "quality_baseline_status": active.get("quality_baseline_status"),
        "organization_policies": active.get("organization_policies", {}),
        "policy_exceptions": active.get("policy_exceptions", []),
        "contracts": active.get("contracts", []),
        "requirements": active.get("requirements", new_requirement_state()),
        "parent": active.get("parent"),
        "skills": active.get("skills", []),
        "expansions": active.get("expansions", []),
        "validation": validation_summary(active.get("validation_matrix"))["status"],
        "release_decision": _release_gate_summary(root, state, active)["decision"],
        "record": history_file.relative_to(root).as_posix(),
        "details": details_dir.relative_to(root).as_posix() if details else None,
        "closed_at": closed_at,
    }
    history = state.setdefault("history", [])
    if not isinstance(history, list):
        raise ProjectStateError("invalid Change history state")
    history.append(entry)
    state["active_change"] = None
    write_state(root, state)
    shutil.rmtree(directory)
    if isinstance(module, str):
        module_dir = root / ".devora" / "changes" / module
        try:
            module_dir.rmdir()
        except OSError:
            pass
    return {**payload(root, state), "closed_change": entry}
