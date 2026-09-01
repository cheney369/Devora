"""Requirement-source provenance and baseline controls for an active Change."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

SOURCE_KINDS = {
    "text",
    "file",
    "directory",
    "url",
    "image",
    "design",
    "ticket",
    "api",
}
SOURCE_STATUSES = {"pending", "read", "unavailable"}
CLARIFICATION_KINDS = {"conflict", "gap", "ambiguity"}
BASELINE_STATUSES = {
    "not_required",
    "collecting",
    "clarification_required",
    "confirmed",
}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
HEX_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_SOURCE_FILES = 10_000
IGNORED_DIRECTORIES = {
    ".devora",
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "target",
    "vendor",
}


class RequirementError(ValueError):
    """Invalid or unsafe requirement state."""


def new_requirement_state() -> dict[str, Any]:
    return {
        "sources": {},
        "clarifications": {},
        "baseline": {
            "status": "not_required",
            "summary": None,
            "acceptance_criteria": [],
            "source_signatures": {},
            "confirmed_by": None,
            "confirmed_at": None,
        },
        "updated_at": None,
    }


def _line(value: str, *, label: str) -> str:
    normalized = " ".join(value.split())
    if not normalized:
        raise RequirementError(f"{label} cannot be empty")
    return normalized


def _slug(value: str, *, label: str) -> str:
    if not SLUG_RE.fullmatch(value):
        raise RequirementError(f"{label} must be lowercase kebab-case")
    return value


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _directory_digest(path: Path) -> str:
    files: dict[str, str] = {}
    for current_raw, directory_names, file_names in os.walk(
        path, topdown=True, followlinks=False
    ):
        current = Path(current_raw)
        retained: list[str] = []
        for name in sorted(directory_names):
            child = current / name
            if name in IGNORED_DIRECTORIES:
                continue
            if child.is_symlink():
                raise RequirementError(
                    f"Requirement source contains a symlink: {child}"
                )
            retained.append(name)
        directory_names[:] = retained
        for name in sorted(file_names):
            child = current / name
            if child.is_symlink():
                raise RequirementError(
                    f"Requirement source contains a symlink: {child}"
                )
            if not child.is_file():
                continue
            if len(files) >= MAX_SOURCE_FILES:
                raise RequirementError(
                    f"Requirement source exceeds {MAX_SOURCE_FILES} files: {path}"
                )
            files[child.relative_to(path).as_posix()] = _file_digest(child)
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _external_location(value: str) -> bool:
    return "://" in value or value.startswith(("human:", "ticket:", "design:"))


def normalize_location(root: Path, location: str) -> tuple[str, Path | None]:
    normalized = location.strip()
    if not normalized:
        raise RequirementError("Requirement source location cannot be empty")
    if _external_location(normalized):
        return normalized, None
    relative = Path(normalized.replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise RequirementError(
            "Requirement source must be a project-relative path or external reference"
        )
    relative_value = relative.as_posix().strip("/")
    if not relative_value:
        raise RequirementError("Requirement source location cannot be the project root")
    path = root / relative_value
    root_resolved = root.resolve()
    try:
        path.resolve().relative_to(root_resolved)
    except ValueError as exc:
        raise RequirementError("Requirement source escapes the project") from exc
    current = root_resolved
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RequirementError(
                f"Refusing symlinked requirement source: {relative_value}"
            )
    return relative_value, path


def local_source_digest(path: Path) -> str:
    if path.is_file():
        return _file_digest(path)
    if path.is_dir():
        return _directory_digest(path)
    raise RequirementError(f"Requirement source does not exist: {path}")


def source_signature(source: dict[str, Any]) -> str:
    payload = {
        key: source.get(key)
        for key in ("kind", "location", "status", "summary", "revision", "digest")
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _valid_source(value: object) -> bool:
    valid = bool(
        isinstance(value, dict)
        and SLUG_RE.fullmatch(str(value.get("id", "")))
        and value.get("kind") in SOURCE_KINDS
        and isinstance(value.get("location"), str)
        and value.get("location")
        and value.get("status") in SOURCE_STATUSES
        and (value.get("summary") is None or isinstance(value.get("summary"), str))
        and (value.get("revision") is None or isinstance(value.get("revision"), str))
        and (
            value.get("digest") is None
            or (
                isinstance(value.get("digest"), str)
                and HEX_RE.fullmatch(value["digest"])
            )
        )
        and isinstance(value.get("created_at"), str)
        and isinstance(value.get("updated_at"), str)
    )
    if not valid or not isinstance(value, dict):
        return False
    return value["status"] == "pending" or bool(value.get("summary"))


def _valid_clarification(value: object, source_ids: set[str]) -> bool:
    valid = bool(
        isinstance(value, dict)
        and SLUG_RE.fullmatch(str(value.get("id", "")))
        and value.get("kind") in CLARIFICATION_KINDS
        and isinstance(value.get("summary"), str)
        and value.get("summary")
        and isinstance(value.get("source_ids"), list)
        and all(item in source_ids for item in value["source_ids"])
        and isinstance(value.get("impact"), str)
        and value.get("impact")
        and isinstance(value.get("material"), bool)
        and value.get("status") in {"open", "resolved"}
        and (
            value.get("resolution") is None or isinstance(value.get("resolution"), str)
        )
        and (
            value.get("resolved_by") is None
            or isinstance(value.get("resolved_by"), str)
        )
        and isinstance(value.get("created_at"), str)
        and (
            value.get("resolved_at") is None
            or isinstance(value.get("resolved_at"), str)
        )
        and isinstance(value.get("updated_at"), str)
    )
    if not valid or not isinstance(value, dict):
        return False
    if value["status"] == "resolved":
        return bool(
            value.get("resolution")
            and value.get("resolved_by")
            and value.get("resolved_at")
        )
    return (
        value.get("resolution") is None
        and value.get("resolved_by") is None
        and value.get("resolved_at") is None
    )


def valid_requirement_state(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    sources = value.get("sources")
    clarifications = value.get("clarifications")
    baseline = value.get("baseline")
    if (
        not isinstance(sources, dict)
        or not all(
            key == item.get("id") and _valid_source(item)
            for key, item in sources.items()
        )
        or not isinstance(clarifications, dict)
        or not all(
            key == item.get("id") and _valid_clarification(item, set(sources))
            for key, item in clarifications.items()
        )
        or not isinstance(baseline, dict)
    ):
        return False
    signatures = baseline.get("source_signatures")
    valid = bool(
        baseline.get("status") in BASELINE_STATUSES
        and (
            baseline.get("summary") is None or isinstance(baseline.get("summary"), str)
        )
        and isinstance(baseline.get("acceptance_criteria"), list)
        and all(
            isinstance(item, str) and item for item in baseline["acceptance_criteria"]
        )
        and isinstance(signatures, dict)
        and all(
            source_id in sources
            and isinstance(signature, str)
            and HEX_RE.fullmatch(signature)
            for source_id, signature in signatures.items()
        )
        and (
            baseline.get("confirmed_by") is None
            or isinstance(baseline.get("confirmed_by"), str)
        )
        and (
            baseline.get("confirmed_at") is None
            or isinstance(baseline.get("confirmed_at"), str)
        )
        and (
            value.get("updated_at") is None or isinstance(value.get("updated_at"), str)
        )
    )
    if not valid:
        return False
    if baseline["status"] == "confirmed":
        return bool(
            baseline.get("summary")
            and baseline["acceptance_criteria"]
            and baseline["confirmed_by"]
            and baseline["confirmed_at"]
            and set(baseline["source_signatures"]) == set(sources)
        )
    return (
        baseline.get("confirmed_by") is None
        and baseline.get("confirmed_at") is None
        and not baseline["source_signatures"]
    )


def requirement_blockers(
    root: Path,
    requirements: dict[str, Any],
    *,
    allowed_drift_locations: set[str] | None = None,
) -> list[str]:
    sources = requirements["sources"]
    clarifications = requirements["clarifications"]
    baseline = requirements["baseline"]
    if not sources and not clarifications and baseline["status"] == "not_required":
        return []

    blockers: list[str] = []
    if baseline["status"] != "confirmed":
        blockers.append(f"baseline:{baseline['status']}")
    for source_id, source in sorted(sources.items()):
        if source["status"] == "pending":
            blockers.append(f"source-pending:{source_id}")
        if source["status"] == "unavailable":
            accepted = any(
                clarification["status"] == "resolved"
                and source_id in clarification["source_ids"]
                for clarification in clarifications.values()
            )
            if not accepted:
                blockers.append(f"source-unavailable:{source_id}")
        try:
            normalized, path = normalize_location(root, source["location"])
        except RequirementError:
            blockers.append(f"source-unsafe:{source_id}")
            continue
        if normalized != source["location"]:
            blockers.append(f"source-location:{source_id}")
        if path is not None and source["status"] == "read":
            try:
                current_digest = local_source_digest(path)
            except (OSError, RequirementError):
                blockers.append(f"source-unreadable:{source_id}")
            else:
                if source.get("digest") != current_digest and source[
                    "location"
                ] not in (allowed_drift_locations or set()):
                    blockers.append(f"source-drift:{source_id}")
    blockers.extend(
        f"clarification:{clarification_id}"
        for clarification_id, clarification in sorted(clarifications.items())
        if clarification["material"] and clarification["status"] == "open"
    )
    if baseline["status"] == "confirmed":
        current_signatures = {
            source_id: source_signature(source)
            for source_id, source in sorted(sources.items())
        }
        if baseline["source_signatures"] != current_signatures:
            blockers.append("baseline:source-set-changed")
    return sorted(set(blockers))


def record_source(
    root: Path,
    requirements: dict[str, Any],
    source_id: str,
    *,
    kind: str,
    location: str,
    status: str,
    summary: str | None,
    revision: str | None,
    digest: str | None,
    timestamp: str,
) -> bool:
    _slug(source_id, label="Requirement source ID")
    if kind not in SOURCE_KINDS:
        raise RequirementError(
            "Requirement source kind must be one of: " + ", ".join(sorted(SOURCE_KINDS))
        )
    if status not in SOURCE_STATUSES:
        raise RequirementError(
            "Requirement source status must be one of: "
            + ", ".join(sorted(SOURCE_STATUSES))
        )
    normalized_location, path = normalize_location(root, location)
    normalized_summary = (
        _line(summary, label="Requirement source summary") if summary else None
    )
    if status in {"read", "unavailable"} and normalized_summary is None:
        raise RequirementError(f"A {status} requirement source requires a summary")
    normalized_revision = (
        _line(revision, label="Requirement source revision") if revision else None
    )
    normalized_digest = digest.lower() if digest else None
    if normalized_digest is not None and not HEX_RE.fullmatch(normalized_digest):
        raise RequirementError("Requirement source digest must be a SHA-256 hex value")
    if path is not None and status == "read":
        computed = local_source_digest(path)
        if normalized_digest is not None and normalized_digest != computed:
            raise RequirementError(
                "Requirement source digest does not match the local content"
            )
        normalized_digest = computed

    existing = requirements["sources"].get(source_id)
    created_at = existing["created_at"] if isinstance(existing, dict) else timestamp
    source = {
        "id": source_id,
        "kind": kind,
        "location": normalized_location,
        "status": status,
        "summary": normalized_summary,
        "revision": normalized_revision,
        "digest": normalized_digest,
        "created_at": created_at,
        "updated_at": timestamp,
    }
    changed = not isinstance(existing, dict) or source_signature(
        existing
    ) != source_signature(source)
    requirements["sources"][source_id] = source
    if changed:
        requirements["baseline"] = {
            "status": "clarification_required"
            if any(
                item["material"] and item["status"] == "open"
                for item in requirements["clarifications"].values()
            )
            else "collecting",
            "summary": None,
            "acceptance_criteria": [],
            "source_signatures": {},
            "confirmed_by": None,
            "confirmed_at": None,
        }
    requirements["updated_at"] = timestamp
    return changed


def add_clarification(
    requirements: dict[str, Any],
    clarification_id: str,
    *,
    kind: str,
    summary: str,
    source_ids: list[str],
    impact: str,
    material: bool,
    timestamp: str,
) -> None:
    _slug(clarification_id, label="Requirement clarification ID")
    if clarification_id in requirements["clarifications"]:
        raise RequirementError(
            f"Requirement clarification already exists: {clarification_id}"
        )
    if kind not in CLARIFICATION_KINDS:
        raise RequirementError(
            "Requirement clarification kind must be one of: "
            + ", ".join(sorted(CLARIFICATION_KINDS))
        )
    normalized_sources = sorted(set(source_ids))
    unknown = set(normalized_sources) - set(requirements["sources"])
    if unknown:
        raise RequirementError(
            "Unknown requirement sources: " + ", ".join(sorted(unknown))
        )
    requirements["clarifications"][clarification_id] = {
        "id": clarification_id,
        "kind": kind,
        "summary": _line(summary, label="Requirement clarification summary"),
        "source_ids": normalized_sources,
        "impact": _line(impact, label="Requirement clarification impact"),
        "material": material,
        "status": "open",
        "resolution": None,
        "resolved_by": None,
        "created_at": timestamp,
        "resolved_at": None,
        "updated_at": timestamp,
    }
    if material:
        requirements["baseline"]["status"] = "clarification_required"
        requirements["baseline"]["summary"] = None
        requirements["baseline"]["acceptance_criteria"] = []
        requirements["baseline"]["source_signatures"] = {}
        requirements["baseline"]["confirmed_by"] = None
        requirements["baseline"]["confirmed_at"] = None
    requirements["updated_at"] = timestamp


def resolve_requirement_clarification(
    requirements: dict[str, Any],
    clarification_id: str,
    *,
    resolution: str,
    actor: str,
    timestamp: str,
) -> None:
    clarification = requirements["clarifications"].get(clarification_id)
    if not isinstance(clarification, dict):
        raise RequirementError(f"Unknown requirement clarification: {clarification_id}")
    if clarification["status"] != "open":
        raise RequirementError(
            f"Requirement clarification is already resolved: {clarification_id}"
        )
    clarification["status"] = "resolved"
    clarification["resolution"] = _line(resolution, label="Requirement resolution")
    clarification["resolved_by"] = _line(actor, label="Requirement resolution actor")
    clarification["resolved_at"] = timestamp
    clarification["updated_at"] = timestamp
    if requirements["baseline"]["status"] == "clarification_required" and not any(
        item["material"] and item["status"] == "open"
        for item in requirements["clarifications"].values()
    ):
        requirements["baseline"]["status"] = "collecting"
    requirements["updated_at"] = timestamp


def confirm_requirement_baseline(
    root: Path,
    requirements: dict[str, Any],
    *,
    summary: str,
    acceptance_criteria: list[str],
    actor: str,
    timestamp: str,
) -> None:
    if not requirements["sources"]:
        raise RequirementError(
            "Requirement baseline confirmation requires at least one source"
        )
    normalized_acceptance = [
        _line(item, label="Acceptance criterion") for item in acceptance_criteria
    ]
    if not normalized_acceptance:
        raise RequirementError("Requirement baseline requires acceptance criteria")
    baseline = requirements["baseline"]
    previous_status = baseline["status"]
    baseline["status"] = "confirmed"
    blockers = [
        blocker
        for blocker in requirement_blockers(root, requirements)
        if blocker not in {"baseline:source-set-changed"}
    ]
    if blockers:
        baseline["status"] = previous_status
        raise RequirementError(
            "Requirement baseline cannot be confirmed: " + ", ".join(blockers)
        )
    baseline.update(
        {
            "summary": _line(summary, label="Requirement baseline summary"),
            "acceptance_criteria": normalized_acceptance,
            "source_signatures": {
                source_id: source_signature(source)
                for source_id, source in sorted(requirements["sources"].items())
            },
            "confirmed_by": _line(actor, label="Requirement baseline actor"),
            "confirmed_at": timestamp,
        }
    )
    requirements["updated_at"] = timestamp


def requirement_overview(
    root: Path,
    requirements: dict[str, Any],
    *,
    allowed_drift_locations: set[str] | None = None,
) -> dict[str, Any]:
    blockers = requirement_blockers(
        root,
        requirements,
        allowed_drift_locations=allowed_drift_locations,
    )
    return {
        "status": requirements["baseline"]["status"],
        "source_count": len(requirements["sources"]),
        "sources": [
            requirements["sources"][source_id]
            for source_id in sorted(requirements["sources"])
        ],
        "open_clarifications": [
            requirements["clarifications"][clarification_id]
            for clarification_id in sorted(requirements["clarifications"])
            if requirements["clarifications"][clarification_id]["status"] == "open"
        ],
        "clarifications": [
            requirements["clarifications"][clarification_id]
            for clarification_id in sorted(requirements["clarifications"])
        ],
        "baseline": requirements["baseline"],
        "blockers": blockers,
        "ready": not blockers,
    }
