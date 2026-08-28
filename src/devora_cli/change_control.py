"""Deterministic file-scope and validation evidence controls for Changes."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .scanner import EXCLUDED_DIRECTORIES

MAX_BASELINE_FILES = 50_000
VALIDATION_RESULTS = {
    "passed",
    "failed",
    "blocked",
    "not_run",
    "not_applicable",
}
VALIDATION_KINDS = {
    "unit",
    "integration",
    "contract",
    "security",
    "business",
    "recovery",
    "manual",
}


def normalize_scope_path(value: str, *, label: str) -> str:
    normalized = value.strip().replace("\\", "/").strip("/")
    path = Path(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{label} must be a safe project-relative path: {value}")
    return path.as_posix()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def capture_project_files(
    root: Path,
    *,
    max_files: int = MAX_BASELINE_FILES,
    ignored_paths: set[str] | None = None,
) -> dict[str, Any]:
    """Capture exact business-file hashes without following symlinks."""
    root = root.expanduser().resolve()
    files: dict[str, str] = {}
    symlinks: list[str] = []
    internal_symlinks: dict[str, str] = {}
    errors: list[str] = []
    truncated = False
    ignored = ignored_paths or set()

    def on_error(error: OSError) -> None:
        if len(errors) < 20:
            errors.append(str(error))

    for current_raw, directory_names, file_names in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        current = Path(current_raw)
        retained: list[str] = []
        for name in sorted(directory_names):
            path = current / name
            if name in EXCLUDED_DIRECTORIES:
                continue
            if path.is_symlink():
                if len(symlinks) < 100:
                    symlinks.append(path.relative_to(root).as_posix())
                continue
            retained.append(name)
        directory_names[:] = retained
        for name in sorted(file_names):
            if len(files) >= max_files:
                truncated = True
                directory_names[:] = []
                break
            path = current / name
            relative = path.relative_to(root).as_posix()
            if relative in ignored:
                continue
            if path.is_symlink():
                try:
                    target = path.resolve(strict=True)
                    target_relative = target.relative_to(root).as_posix()
                except (OSError, ValueError):
                    target_relative = ""
                if target_relative and target.is_file():
                    internal_symlinks[relative] = target_relative
                elif len(symlinks) < 100:
                    symlinks.append(relative)
                continue
            try:
                if path.is_file():
                    files[relative] = _file_digest(path)
            except OSError as exc:
                if len(errors) < 20:
                    errors.append(f"{relative}: {exc}")
        if truncated:
            break

    # An in-repository file link is auditable only when its resolved target is
    # part of the same file snapshot. Links into excluded directories remain
    # unsafe because their target content would otherwise be invisible.
    for link, target in list(internal_symlinks.items()):
        if target not in files:
            del internal_symlinks[link]
            if len(symlinks) < 100:
                symlinks.append(link)

    snapshot = hashlib.sha256(
        json.dumps(
            {"files": files, "internal_symlinks": internal_symlinks},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return {
        "snapshot": snapshot,
        "files": files,
        "symlinks": sorted(symlinks),
        "internal_symlinks": dict(sorted(internal_symlinks.items())),
        "errors": errors,
        "truncated": truncated,
        "max_files": max_files,
    }


def _matches(path: str, roots: list[str]) -> bool:
    return any(path == root or path.startswith(f"{root}/") for root in roots)


def compare_project_files(
    baseline: dict[str, Any],
    current: dict[str, Any],
    *,
    allowed_paths: list[str],
    excluded_paths: list[str],
) -> dict[str, Any]:
    before = baseline.get("files", {})
    after = current.get("files", {})
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise TypeError("invalid Change file baseline")
    added = sorted(set(after) - set(before))
    deleted = sorted(set(before) - set(after))
    modified = sorted(
        path for path in set(before) & set(after) if before[path] != after[path]
    )
    unsafe_symlink_changes = set(baseline.get("symlinks", [])) ^ set(
        current.get("symlinks", [])
    )
    before_internal = baseline.get("internal_symlinks", {})
    after_internal = current.get("internal_symlinks", {})
    if not isinstance(before_internal, dict) or not isinstance(after_internal, dict):
        raise TypeError("invalid Change symlink baseline")
    internal_symlink_changes = {
        path
        for path in set(before_internal) | set(after_internal)
        if before_internal.get(path) != after_internal.get(path)
    }
    symlink_changes = sorted(unsafe_symlink_changes | internal_symlink_changes)
    changed = sorted({*added, *deleted, *modified, *symlink_changes})
    excluded_changes = [path for path in changed if _matches(path, excluded_paths)]
    unexpected = [
        path
        for path in changed
        if path not in excluded_changes
        and allowed_paths
        and not _matches(path, allowed_paths)
    ]
    scope_status = "clean" if not unexpected and not excluded_changes else "violated"
    return {
        "status": scope_status,
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "symlink_changes": symlink_changes,
        "changed": changed,
        "unexpected": unexpected,
        "excluded_changes": excluded_changes,
        "current_snapshot": current["snapshot"],
        "baseline_truncated": bool(baseline.get("truncated")),
        "current_truncated": bool(current.get("truncated")),
        "symlinks": current.get("symlinks", []),
        "internal_symlinks": current.get("internal_symlinks", {}),
        "errors": current.get("errors", []),
    }


def infer_validation_kind(validation_id: str) -> str:
    if any(token in validation_id for token in ("auth", "permission", "security")):
        return "security"
    if any(
        token in validation_id for token in ("rollback", "recovery", "compensation")
    ):
        return "recovery"
    if any(token in validation_id for token in ("contract", "api")):
        return "contract"
    if any(token in validation_id for token in ("boundary", "business", "threshold")):
        return "business"
    if any(token in validation_id for token in ("integration", "environment")):
        return "integration"
    return "unit"


def validation_summary(matrix: object) -> dict[str, Any]:
    if not isinstance(matrix, dict):
        return {
            "status": "invalid",
            "pending": [],
            "failed": [],
            "blocked": [],
            "not_applicable": [],
            "unavailable": [],
            "by_execution": {},
        }
    required = {
        check_id: check
        for check_id, check in matrix.items()
        if isinstance(check, dict) and check.get("required") is True
    }
    pending = sorted(
        check_id
        for check_id, check in required.items()
        if check.get("result") in {None, "not_run"}
    )
    failed = sorted(
        check_id
        for check_id, check in required.items()
        if check.get("result") == "failed"
    )
    blocked = sorted(
        check_id
        for check_id, check in required.items()
        if check.get("result") == "blocked"
    )
    not_applicable = sorted(
        check_id
        for check_id, check in required.items()
        if check.get("result") == "not_applicable"
    )
    unavailable = sorted(
        check_id
        for check_id, check in required.items()
        if check.get("available") is False
        and check.get("result") in {None, "not_run", "blocked"}
    )
    if failed:
        status = "failed"
    elif blocked:
        status = "blocked"
    elif pending:
        status = "pending"
    else:
        status = "passed"
    return {
        "status": status,
        "pending": pending,
        "failed": failed,
        "blocked": blocked,
        "not_applicable": not_applicable,
        "unavailable": unavailable,
        "required": sorted(required),
        "by_execution": {
            mode: sorted(
                check_id
                for check_id, check in required.items()
                if check.get("execution") == mode
            )
            for mode in ("automatic", "external", "manual")
        },
    }
