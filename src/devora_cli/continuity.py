"""Continuous governance, organization policy, and repository-contract state."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .change_control import normalize_scope_path

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RISK_LEVELS = {"L1", "L2", "L3", "L4"}
POLICY_ENFORCEMENT = {"mandatory", "default"}
POLICY_STATUSES = {"active", "retired"}
EXCEPTION_STATUSES = {"approved", "revoked"}
REPOSITORY_ROLES = {"producer", "consumer", "both"}
CONTRACT_STATUSES = {"proposed", "confirmed", "implemented", "retired"}
FEEDBACK_KINDS = {"incident", "review"}
FEEDBACK_STATUSES = {"open", "addressed", "dismissed"}
POLICY_CHANGE_TYPES = {
    "general",
    "backend",
    "frontend",
    "api",
    "database",
    "authorization",
    "security",
    "dependency",
    "infrastructure",
    "cross-repository",
}

RULES_START = "<!-- devora:organization-policies:start -->"
RULES_END = "<!-- devora:organization-policies:end -->"


class ContinuityError(ValueError):
    """Invalid continuous-governance operation."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def new_continuity_state() -> dict[str, Any]:
    return {
        "drift": {"last_scan": None, "issues": []},
        "policies": {},
        "policy_sources": {},
        "exceptions": {},
        "repositories": {},
        "contracts": {},
        "feedback": [],
        "decisions": [],
        "question_memory": {},
    }


def continuity(state: dict[str, Any]) -> dict[str, Any]:
    value = state.get("continuity")
    if not isinstance(value, dict):
        raise ContinuityError("invalid continuity state in .devora/state.json")
    expected = set(new_continuity_state())
    if set(value) != expected:
        raise ContinuityError("invalid continuity state in .devora/state.json")
    if not all(
        isinstance(value[key], dict)
        for key in (
            "drift",
            "policies",
            "policy_sources",
            "exceptions",
            "repositories",
            "contracts",
            "question_memory",
        )
    ) or not all(isinstance(value[key], list) for key in ("feedback", "decisions")):
        raise ContinuityError("invalid continuity state in .devora/state.json")
    return value


def _slug(value: str, *, label: str) -> str:
    if not SLUG_RE.fullmatch(value):
        raise ContinuityError(f"{label} must be lowercase kebab-case")
    return value


def _line(value: str, *, label: str) -> str:
    normalized = " ".join(value.split())
    if not normalized:
        raise ContinuityError(f"{label} cannot be empty")
    return normalized


def _parse_time(value: str | None, *, label: str) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ContinuityError(f"{label} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ContinuityError(f"{label} must include a timezone")
    return parsed.astimezone(UTC)


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _evidence_path(root: Path, evidence: str) -> Path | None:
    if "://" in evidence or evidence.startswith("human:"):
        return None
    raw = evidence.split("#", 1)[0]
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    path = (root / candidate).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


def capture_scope_evidence(root: Path, state: dict[str, Any], scope_name: str) -> None:
    """Seal local Finding evidence when a Governance scope is completed."""
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    scope = scopes.get(scope_name) if isinstance(scopes, dict) else None
    if not isinstance(scope, dict):
        raise ContinuityError(f"unknown Governance scope: {scope_name}")
    for finding in scope.get("findings", []):
        if not isinstance(finding, dict):
            continue
        fingerprints: dict[str, str | None] = {}
        for evidence in finding.get("evidence", []):
            path = _evidence_path(root, evidence)
            fingerprints[evidence] = _file_digest(path) if path is not None else None
        finding["evidence_fingerprints"] = fingerprints
    scope["drift_status"] = "clean"


def _drift_kind(path: str) -> str:
    suffix = Path(path).suffix.lower()
    name = Path(path).name.lower()
    if suffix in {".md", ".rst", ".txt", ".adoc"}:
        return "document"
    if suffix in {".json", ".toml", ".yaml", ".yml", ".ini", ".cfg"} or name in {
        "dockerfile",
        "makefile",
    }:
        return "configuration"
    return "code"


def inspect_drift(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Inspect current drift without changing persisted Governance state."""
    from .quality import inspect_quality_baseline

    root = root.expanduser().resolve()
    issues: list[dict[str, Any]] = []
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    if isinstance(scopes, dict):
        for scope_name, scope in sorted(scopes.items()):
            if not isinstance(scope, dict) or scope.get("status") != "complete":
                continue
            for finding in scope.get("findings", []):
                if not isinstance(finding, dict) or finding.get("outcome") is None:
                    continue
                fingerprints = finding.get("evidence_fingerprints", {})
                if not isinstance(fingerprints, dict):
                    continue
                for evidence, expected in fingerprints.items():
                    if expected is None:
                        continue
                    path = _evidence_path(root, evidence)
                    current = _file_digest(path) if path is not None else None
                    if current == expected:
                        continue
                    issues.append(
                        {
                            "id": f"{scope_name}/{finding.get('id')}/{evidence}",
                            "kind": _drift_kind(evidence),
                            "scope": scope_name,
                            "finding": finding.get("id"),
                            "evidence": evidence,
                            "status": "missing" if current is None else "changed",
                            "expected": expected,
                            "current": current,
                        }
                    )
    baseline = state.get("quality", {}).get("baseline")
    if isinstance(baseline, dict):
        current_quality = inspect_quality_baseline(root)
        if current_quality.get("capability_digest") != baseline.get(
            "capability_digest"
        ):
            issues.append(
                {
                    "id": "quality/capabilities",
                    "kind": "quality-capability",
                    "scope": None,
                    "finding": None,
                    "evidence": None,
                    "status": "changed",
                    "expected": baseline.get("capability_digest"),
                    "current": current_quality.get("capability_digest"),
                }
            )
    return {
        "status": "changed" if issues else "clean",
        "scanned_at": _now(),
        "issues": issues,
    }


def scan_drift(root: Path) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    state = load_state(root)
    result = inspect_drift(root, state)
    affected = {
        issue["scope"]
        for issue in result["issues"]
        if isinstance(issue.get("scope"), str)
    }
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    if isinstance(scopes, dict):
        for scope_name, scope in scopes.items():
            if isinstance(scope, dict) and scope.get("status") == "complete":
                scope["drift_status"] = "changed" if scope_name in affected else "clean"
    value = continuity(state)
    value["drift"] = {
        "last_scan": result["scanned_at"],
        "issues": result["issues"],
    }
    write_state(root, state)
    return result


def _policy_value(
    policy_id: str,
    *,
    statement: str,
    enforcement: str,
    scopes: list[str],
    validations: list[str],
    risk_level: str | None,
    exceptions_allowed: bool,
    source: str,
    revision: str | None,
    effective_at: str | None,
    expires_at: str | None,
    status: str,
    created_at: str,
) -> dict[str, Any]:
    _slug(policy_id, label="Policy ID")
    if enforcement not in POLICY_ENFORCEMENT:
        raise ContinuityError("Policy enforcement must be mandatory or default")
    if status not in POLICY_STATUSES:
        raise ContinuityError("Policy status must be active or retired")
    if risk_level is not None and risk_level not in RISK_LEVELS:
        raise ContinuityError("Policy risk level must be L1-L4")
    normalized_scopes: list[str] = []
    for raw_scope in scopes or ["global"]:
        scope = _line(raw_scope, label="Policy scope")
        if scope == "global":
            normalized_scopes.append(scope)
            continue
        kind, separator, scoped_value = scope.partition(":")
        if not separator or not scoped_value or kind not in {"module", "path", "type"}:
            raise ContinuityError(
                "Policy scope must be global, module:<name>, path:<path>, or type:<change-type>"
            )
        if kind == "module":
            _slug(scoped_value, label="Policy module")
        elif kind == "path":
            scoped_value = normalize_scope_path(scoped_value, label="Policy path")
        elif scoped_value not in POLICY_CHANGE_TYPES:
            raise ContinuityError("Unknown policy Change type")
        normalized_scopes.append(f"{kind}:{scoped_value}")
    normalized_scopes = sorted(set(normalized_scopes))
    normalized_validations = sorted(
        {_slug(item, label="Policy validation") for item in validations}
    )
    _parse_time(effective_at, label="Policy effective time")
    _parse_time(expires_at, label="Policy expiry")
    timestamp = _now()
    return {
        "id": policy_id,
        "statement": _line(statement, label="Policy statement"),
        "enforcement": enforcement,
        "scopes": normalized_scopes,
        "validations": normalized_validations,
        "risk_level": risk_level,
        "exceptions_allowed": exceptions_allowed,
        "source": _line(source, label="Policy source"),
        "revision": revision,
        "effective_at": effective_at,
        "expires_at": expires_at,
        "status": status,
        "created_at": created_at,
        "updated_at": timestamp,
    }


def policy_digest(policy: dict[str, Any]) -> str:
    return _digest(
        {
            key: policy.get(key)
            for key in (
                "statement",
                "enforcement",
                "scopes",
                "validations",
                "risk_level",
                "exceptions_allowed",
                "source",
                "revision",
                "effective_at",
                "expires_at",
                "status",
            )
        }
    )


def _active_by_time(item: dict[str, Any], *, now_value: datetime | None = None) -> bool:
    current = now_value or datetime.now(UTC)
    effective = _parse_time(item.get("effective_at"), label="Effective time")
    expires = _parse_time(item.get("expires_at"), label="Expiry")
    return (effective is None or effective <= current) and (
        expires is None or expires > current
    )


def _policy_matches(
    policy: dict[str, Any],
    *,
    module: str | None,
    paths: list[str],
    change_types: list[str],
) -> bool:
    for scope in policy.get("scopes", []):
        if scope == "global":
            return True
        kind, separator, value = scope.partition(":")
        if not separator:
            continue
        if kind == "module" and module == value:
            return True
        if kind == "type" and value in change_types:
            return True
        if kind == "path" and any(
            path == value or path.startswith(value + "/") for path in paths
        ):
            return True
    return False


def active_policies(
    state: dict[str, Any],
    *,
    module: str | None,
    paths: list[str],
    change_types: list[str],
) -> dict[str, dict[str, Any]]:
    policies = continuity(state)["policies"]
    return {
        policy_id: policy
        for policy_id, policy in sorted(policies.items())
        if isinstance(policy, dict)
        and policy.get("status") == "active"
        and _active_by_time(policy)
        and _policy_matches(
            policy, module=module, paths=paths, change_types=change_types
        )
    }


def _matching_exception(
    state: dict[str, Any], policy_id: str, *, module: str | None, paths: list[str]
) -> dict[str, Any] | None:
    for exception in continuity(state)["exceptions"].values():
        if not isinstance(exception, dict) or exception.get("policy_id") != policy_id:
            continue
        if exception.get("status") != "approved" or not _active_by_time(exception):
            continue
        scope = exception.get("scope")
        if scope == "global":
            return exception
        kind, separator, value = str(scope).partition(":")
        if separator and kind == "module" and module == value:
            return exception
        if (
            separator
            and kind == "path"
            and any(path == value or path.startswith(value + "/") for path in paths)
        ):
            return exception
    return None


def policies_for_change(
    state: dict[str, Any],
    *,
    module: str | None,
    paths: list[str],
    change_types: list[str],
) -> tuple[dict[str, str], list[str], dict[str, dict[str, Any]], str | None]:
    selected = active_policies(
        state, module=module, paths=paths, change_types=change_types
    )
    captured: dict[str, str] = {}
    exception_ids: list[str] = []
    matrix: dict[str, dict[str, Any]] = {}
    risks: list[str] = []
    for policy_id, policy in selected.items():
        exception = _matching_exception(state, policy_id, module=module, paths=paths)
        if exception is not None:
            exception_ids.append(exception["id"])
            continue
        captured[policy_id] = policy_digest(policy)
        if policy.get("risk_level") in RISK_LEVELS:
            risks.append(policy["risk_level"])
        for check_id in policy.get("validations", []):
            matrix[check_id] = {
                "kind": "manual",
                "check_type": "organization-policy",
                "execution": "manual",
                "providers": [],
                "available": True,
                "required": True,
                "sources": [f"organization-policy:{policy_id}"],
                "risk_links": [],
                "control_links": [],
                "target_paths": [],
                "result": None,
                "command": None,
                "environment": None,
                "provider": None,
                "evidence": [],
                "artifact_refs": [],
                "updated_at": None,
            }
    max_risk = max(risks, key=lambda value: int(value[1])) if risks else None
    return captured, sorted(exception_ids), matrix, max_risk


def policy_blockers(state: dict[str, Any], active: dict[str, Any]) -> list[str]:
    expected = active.get("organization_policies", {})
    if not isinstance(expected, dict):
        return ["invalid-captured-policies"]
    current, exceptions, _, _ = policies_for_change(
        state,
        module=active.get("module"),
        paths=active.get("allowed_paths", []),
        change_types=active.get("change_types", []),
    )
    blockers = [
        policy_id
        for policy_id in sorted(set(expected) | set(current))
        if expected.get(policy_id) != current.get(policy_id)
    ]
    if sorted(active.get("policy_exceptions", [])) != exceptions:
        blockers.append("exception-set-changed")
    return blockers


def _atomic_write(path: Path, content: str) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _render_policies(root: Path, state: dict[str, Any]) -> None:
    path = root / ".devora" / "context" / "rules.md"
    if not path.is_file() or path.is_symlink():
        raise ContinuityError(f"missing or unsafe rules context: {path}")
    content = path.read_text(encoding="utf-8")
    if (
        content.count(RULES_START) != content.count(RULES_END)
        or content.count(RULES_START) > 1
    ):
        raise ContinuityError(f"incomplete organization policy block in {path}")
    lines = ["## Organization Policies", ""]
    policies = continuity(state)["policies"]
    active = [
        item
        for item in policies.values()
        if isinstance(item, dict) and item.get("status") == "active"
    ]
    if not active:
        lines.append("No active organization policies.")
    for policy in sorted(active, key=lambda item: item["id"]):
        lines.extend(
            (
                f"- `{policy['id']}` **{policy['enforcement'].upper()}** — {policy['statement']}",
                f"  - Scope: {', '.join(policy['scopes'])}",
                f"  - Source: {policy['source']} ({policy.get('revision') or 'unversioned'})",
                f"  - Validations: {', '.join(policy['validations']) or 'none'}",
                f"  - Effective: {policy.get('effective_at') or 'immediate'}; expires: {policy.get('expires_at') or 'never'}",
                f"  - Exceptions: {'allowed with approval' if policy['exceptions_allowed'] else 'not allowed'}",
            )
        )
    rendered = "\n".join(lines)
    block = f"{RULES_START}\n{rendered}\n{RULES_END}"
    if RULES_START in content:
        prefix, rest = content.split(RULES_START, 1)
        _, suffix = rest.split(RULES_END, 1)
        updated = prefix.rstrip() + "\n\n" + block + suffix
    else:
        updated = content.rstrip() + "\n\n" + block + "\n"
    _atomic_write(path, updated)


def record_policy(
    root: Path,
    policy_id: str,
    *,
    statement: str,
    enforcement: str = "default",
    scopes: list[str] | None = None,
    validations: list[str] | None = None,
    risk_level: str | None = None,
    exceptions_allowed: bool = True,
    source: str = "local",
    revision: str | None = None,
    effective_at: str | None = None,
    expires_at: str | None = None,
    status: str = "active",
) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    state = load_state(root)
    value = continuity(state)
    existing = value["policies"].get(policy_id)
    if source != "local":
        raise ContinuityError("Source-owned Policies must be created by policy-sync")
    if isinstance(existing, dict) and existing.get("status") != status:
        raise ContinuityError("Policy status changes require the policy-status command")
    created_at = (
        existing.get("created_at", _now()) if isinstance(existing, dict) else _now()
    )
    policy = _policy_value(
        policy_id,
        statement=statement,
        enforcement=enforcement,
        scopes=scopes or ["global"],
        validations=validations or [],
        risk_level=risk_level,
        exceptions_allowed=exceptions_allowed,
        source=source,
        revision=revision,
        effective_at=effective_at,
        expires_at=expires_at,
        status=status,
        created_at=created_at,
    )
    value["policies"][policy_id] = policy
    value["decisions"].append(
        {
            "kind": "policy-upserted",
            "subject": policy_id,
            "source": source,
            "at": _now(),
        }
    )
    _render_policies(root, state)
    write_state(root, state)
    return {**policy, "digest": policy_digest(policy)}


def set_policy_status(
    root: Path,
    policy_id: str,
    *,
    status: str,
    reason: str,
    actor: str,
) -> dict[str, Any]:
    """Activate or retire a local policy with an auditable decision."""
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(policy_id, label="Policy ID")
    if status not in POLICY_STATUSES:
        raise ContinuityError("Policy status must be active or retired")
    state = load_state(root)
    value = continuity(state)
    policy = value["policies"].get(policy_id)
    if not isinstance(policy, dict):
        raise ContinuityError(f"unknown Policy: {policy_id}")
    if policy.get("source") != "local":
        raise ContinuityError(
            f"Source-owned Policy must be changed through policy-sync: {policy_id}"
        )
    if policy.get("status") == status:
        return {**policy, "digest": policy_digest(policy)}
    timestamp = _now()
    policy["status"] = status
    policy["updated_at"] = timestamp
    value["decisions"].append(
        {
            "kind": f"policy-{status}",
            "subject": policy_id,
            "source": _line(actor, label="Policy status actor"),
            "reason": _line(reason, label="Policy status reason"),
            "at": timestamp,
        }
    )
    _render_policies(root, state)
    write_state(root, state)
    return {**policy, "digest": policy_digest(policy)}


def sync_policy_source(root: Path, source_id: str, path: Path) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(source_id, label="Policy source ID")
    source_path = path.expanduser().resolve()
    try:
        source_path.relative_to(root)
    except ValueError as exc:
        raise ContinuityError("Policy source must be inside the project") from exc
    if not source_path.is_file() or source_path.is_symlink():
        raise ContinuityError(f"Policy source is missing or unsafe: {source_path}")
    try:
        document = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContinuityError(f"invalid policy source: {exc}") from exc
    if not isinstance(document, dict) or not isinstance(document.get("policies"), list):
        raise ContinuityError("Policy source must contain a policies array")
    revision = str(document.get("revision") or _file_digest(source_path))
    state = load_state(root)
    value = continuity(state)
    seen: set[str] = set()
    for raw in document["policies"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            raise ContinuityError("Each source policy must be an object with an ID")
        policy_id = raw["id"]
        if policy_id in seen:
            raise ContinuityError(f"Policy source repeats ID: {policy_id}")
        if not isinstance(raw.get("scopes", ["global"]), list) or not isinstance(
            raw.get("validations", []), list
        ):
            raise ContinuityError("Source policy scopes and validations must be arrays")
        seen.add(policy_id)
        existing = value["policies"].get(policy_id)
        value["policies"][policy_id] = _policy_value(
            policy_id,
            statement=str(raw.get("statement", "")),
            enforcement=str(raw.get("enforcement", "default")),
            scopes=list(raw.get("scopes", ["global"])),
            validations=list(raw.get("validations", [])),
            risk_level=raw.get("risk_level"),
            exceptions_allowed=bool(raw.get("exceptions_allowed", True)),
            source=source_id,
            revision=revision,
            effective_at=raw.get("effective_at"),
            expires_at=raw.get("expires_at"),
            status=str(raw.get("status", "active")),
            created_at=existing.get("created_at", _now())
            if isinstance(existing, dict)
            else _now(),
        )
    retired: list[str] = []
    for policy_id, policy in value["policies"].items():
        if (
            isinstance(policy, dict)
            and policy.get("source") == source_id
            and policy_id not in seen
        ):
            policy["status"] = "retired"
            policy["updated_at"] = _now()
            retired.append(policy_id)
    relative = source_path.relative_to(root).as_posix()
    value["policy_sources"][source_id] = {
        "id": source_id,
        "path": relative,
        "revision": revision,
        "digest": _file_digest(source_path),
        "synced_at": _now(),
    }
    value["decisions"].append(
        {
            "kind": "policy-source-synced",
            "subject": source_id,
            "source": relative,
            "at": _now(),
        }
    )
    _render_policies(root, state)
    write_state(root, state)
    return {
        "source": source_id,
        "revision": revision,
        "policies": sorted(seen),
        "retired": sorted(retired),
    }


def approve_exception(
    root: Path,
    exception_id: str,
    *,
    policy_id: str,
    scope: str,
    reason: str,
    approver: str,
    expires_at: str,
) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(exception_id, label="Exception ID")
    state = load_state(root)
    value = continuity(state)
    if exception_id in value["exceptions"]:
        raise ContinuityError(f"Exception ID already exists: {exception_id}")
    policy = value["policies"].get(policy_id)
    if not isinstance(policy, dict) or policy.get("status") != "active":
        raise ContinuityError(f"unknown active Policy: {policy_id}")
    if policy.get("enforcement") == "mandatory" and not policy.get(
        "exceptions_allowed"
    ):
        raise ContinuityError(f"Policy does not allow exceptions: {policy_id}")
    expiry = _parse_time(expires_at, label="Exception expiry")
    if expiry is None or expiry <= datetime.now(UTC):
        raise ContinuityError("Exception expiry must be in the future")
    if scope != "global":
        kind, separator, value_part = scope.partition(":")
        if not separator or kind not in {"module", "path"} or not value_part:
            raise ContinuityError(
                "Exception scope must be global, module:<name>, or path:<path>"
            )
        if kind == "path":
            normalize_scope_path(value_part, label="Exception path")
        else:
            _slug(value_part, label="Exception module")
    timestamp = _now()
    item = {
        "id": exception_id,
        "policy_id": policy_id,
        "scope": scope,
        "reason": _line(reason, label="Exception reason"),
        "approver": _line(approver, label="Exception approver"),
        "effective_at": timestamp,
        "expires_at": expires_at,
        "status": "approved",
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    value["exceptions"][exception_id] = item
    value["decisions"].append(
        {
            "kind": "exception-approved",
            "subject": exception_id,
            "source": approver,
            "at": timestamp,
        }
    )
    write_state(root, state)
    return item


def revoke_exception(
    root: Path,
    exception_id: str,
    *,
    reason: str,
    actor: str,
) -> dict[str, Any]:
    """Revoke an approved exception without deleting its audit history."""
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(exception_id, label="Exception ID")
    state = load_state(root)
    value = continuity(state)
    item = value["exceptions"].get(exception_id)
    if not isinstance(item, dict):
        raise ContinuityError(f"unknown Exception: {exception_id}")
    if item.get("status") == "revoked":
        return item
    if item.get("status") != "approved":
        raise ContinuityError(f"Exception is not approved: {exception_id}")
    timestamp = _now()
    normalized_actor = _line(actor, label="Exception revocation actor")
    normalized_reason = _line(reason, label="Exception revocation reason")
    item.update(
        {
            "status": "revoked",
            "revoked_at": timestamp,
            "revoked_by": normalized_actor,
            "revocation_reason": normalized_reason,
            "updated_at": timestamp,
        }
    )
    value["decisions"].append(
        {
            "kind": "exception-revoked",
            "subject": exception_id,
            "source": normalized_actor,
            "reason": normalized_reason,
            "at": timestamp,
        }
    )
    write_state(root, state)
    return item


def register_repository(
    root: Path, repository_id: str, *, location: str, role: str
) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(repository_id, label="Repository ID")
    if role not in REPOSITORY_ROLES:
        raise ContinuityError("Repository role must be producer, consumer, or both")
    state = load_state(root)
    value = continuity(state)
    timestamp = _now()
    existing = value["repositories"].get(repository_id)
    item = {
        "id": repository_id,
        "location": _line(location, label="Repository location"),
        "role": role,
        "created_at": existing.get("created_at", timestamp)
        if isinstance(existing, dict)
        else timestamp,
        "updated_at": timestamp,
    }
    value["repositories"][repository_id] = item
    write_state(root, state)
    return item


def record_contract(
    root: Path,
    contract_id: str,
    *,
    producer: str,
    consumers: list[str],
    kind: str,
    version: str,
    source: str,
    status: str = "proposed",
) -> dict[str, Any]:
    from .project import ensure_artifacts, load_state, write_state

    root = root.expanduser().resolve()
    _slug(contract_id, label="Contract ID")
    if status != "proposed":
        raise ContinuityError(
            "New or version-updated Contracts must start proposed; use contract-status"
        )
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ContinuityError("Contracts require an active Change")
    value = continuity(state)
    repositories = value["repositories"]
    participants = [producer, *consumers]
    unknown = sorted({item for item in participants if item not in repositories})
    if unknown:
        raise ContinuityError("Unknown repositories: " + ", ".join(unknown))
    if not consumers:
        raise ContinuityError("Contract requires at least one consumer")
    ensure_artifacts(root, {"handoff"})
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ContinuityError("Contracts require an active Change")
    value = continuity(state)
    timestamp = _now()
    existing = value["contracts"].get(contract_id)
    if (
        isinstance(existing, dict)
        and existing.get("version") == version
        and existing.get("status") != "proposed"
    ):
        raise ContinuityError(
            "Accepted Contract status cannot be reset; use contract-status or a new version"
        )
    item = {
        "id": contract_id,
        "producer": producer,
        "consumers": sorted(set(consumers)),
        "kind": _line(kind, label="Contract kind"),
        "version": _line(version, label="Contract version"),
        "source": _line(source, label="Contract source"),
        "status": status,
        "previous_version": existing.get("version")
        if isinstance(existing, dict) and existing.get("version") != version
        else existing.get("previous_version")
        if isinstance(existing, dict)
        else None,
        "change": active["name"],
        "created_at": existing.get("created_at", timestamp)
        if isinstance(existing, dict)
        else timestamp,
        "updated_at": timestamp,
    }
    value["contracts"][contract_id] = item
    value["decisions"].append(
        {
            "kind": "contract-proposed",
            "subject": contract_id,
            "source": producer,
            "reason": f"version:{item['version']}",
            "at": timestamp,
        }
    )
    refs = active.setdefault("contracts", [])
    if contract_id not in refs:
        refs.append(contract_id)
        refs.sort()
    _write_contract_handoff(root, state, active, updated_at=timestamp)
    if "handoff/contracts.json" not in active["artifacts"]:
        active["artifacts"].append("handoff/contracts.json")
        active["artifacts"].sort()
    active["updated_at"] = timestamp
    write_state(root, state)
    return item


def _write_contract_handoff(
    root: Path,
    state: dict[str, Any],
    active: dict[str, Any],
    *,
    updated_at: str,
) -> None:
    from .project import active_change_dir

    value = continuity(state)
    refs = active.get("contracts", [])
    directory = active_change_dir(root, state) / "handoff"
    document = {
        "change": active["name"],
        "contracts": [value["contracts"][item_id] for item_id in refs],
        "updated_at": updated_at,
    }
    _atomic_write(
        directory / "contracts.json",
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
    )


def set_contract_status(
    root: Path,
    contract_id: str,
    *,
    status: str,
    evidence: str,
    actor: str,
) -> dict[str, Any]:
    """Advance a Change contract through reviewed lifecycle states."""
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(contract_id, label="Contract ID")
    if status not in CONTRACT_STATUSES:
        raise ContinuityError(
            "Contract status must be proposed, confirmed, implemented, or retired"
        )
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict) or contract_id not in active.get("contracts", []):
        raise ContinuityError("Contract status requires its active Change")
    value = continuity(state)
    item = value["contracts"].get(contract_id)
    if not isinstance(item, dict):
        raise ContinuityError(f"unknown Contract: {contract_id}")
    current = item.get("status")
    transitions = {
        "proposed": {"confirmed", "retired"},
        "confirmed": {"implemented", "retired"},
        "implemented": {"retired"},
        "retired": set(),
    }
    if status == current:
        return item
    if status not in transitions.get(str(current), set()):
        raise ContinuityError(f"Contract cannot transition from {current} to {status}")
    timestamp = _now()
    normalized_actor = _line(actor, label="Contract status actor")
    normalized_evidence = _line(evidence, label="Contract status evidence")
    item["status"] = status
    item["status_actor"] = normalized_actor
    item["status_evidence"] = normalized_evidence
    item["updated_at"] = timestamp
    value["decisions"].append(
        {
            "kind": f"contract-{status}",
            "subject": contract_id,
            "source": normalized_actor,
            "reason": normalized_evidence,
            "at": timestamp,
        }
    )
    _write_contract_handoff(root, state, active, updated_at=timestamp)
    active["updated_at"] = timestamp
    write_state(root, state)
    return item


def contract_blockers(state: dict[str, Any], active: dict[str, Any]) -> list[str]:
    if "cross-repository" not in active.get("change_types", []):
        return []
    refs = active.get("contracts", [])
    contracts = continuity(state)["contracts"]
    if not refs:
        return ["missing"]
    return sorted(
        item_id
        for item_id in refs
        if not isinstance(contracts.get(item_id), dict)
        or contracts[item_id].get("status") not in {"confirmed", "implemented"}
    )


def record_feedback(
    root: Path,
    feedback_id: str,
    *,
    kind: str,
    summary: str,
    severity: str,
    evidence: list[str],
    scopes: list[str] | None = None,
    skills: list[str] | None = None,
    action: str,
    status: str = "open",
) -> dict[str, Any]:
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(feedback_id, label="Feedback ID")
    if kind not in FEEDBACK_KINDS:
        raise ContinuityError("Feedback kind must be incident or review")
    if status != "open":
        raise ContinuityError("New Feedback must start open; use feedback-status")
    if severity not in RISK_LEVELS:
        raise ContinuityError("Feedback severity must be L1-L4")
    if not evidence:
        raise ContinuityError("Feedback requires evidence")
    state = load_state(root)
    value = continuity(state)
    existing = next(
        (
            item
            for item in value["feedback"]
            if isinstance(item, dict) and item.get("id") == feedback_id
        ),
        None,
    )
    if isinstance(existing, dict) and existing.get("kind") != kind:
        raise ContinuityError("Feedback kind cannot change")
    if isinstance(existing, dict) and existing.get("status") != "open":
        raise ContinuityError("Resolved Feedback cannot be overwritten")
    governance = state.get("governance", {})
    governance_scopes = (
        governance.get("scopes", {}) if isinstance(governance, dict) else {}
    )
    unknown_scopes = sorted(
        set(scopes or [])
        - set(governance_scopes if isinstance(governance_scopes, dict) else {})
    )
    capabilities = state.get("capabilities", {})
    unknown_skills = sorted(
        set(skills or []) - set(capabilities if isinstance(capabilities, dict) else {})
    )
    if unknown_scopes:
        raise ContinuityError("Unknown Governance scopes: " + ", ".join(unknown_scopes))
    if unknown_skills:
        raise ContinuityError("Unknown Skills: " + ", ".join(unknown_skills))
    timestamp = _now()
    item = {
        "id": feedback_id,
        "kind": kind,
        "summary": _line(summary, label="Feedback summary"),
        "severity": severity,
        "evidence": sorted(
            {_line(item, label="Feedback evidence") for item in evidence}
        ),
        "scopes": sorted(set(scopes or [])),
        "skills": sorted(set(skills or [])),
        "action": _line(action, label="Feedback action"),
        "status": status,
        "created_at": existing.get("created_at", timestamp)
        if isinstance(existing, dict)
        else timestamp,
        "updated_at": timestamp,
    }
    if isinstance(existing, dict):
        existing.clear()
        existing.update(item)
    else:
        value["feedback"].append(item)
    if status == "open":
        for scope_name in item["scopes"]:
            scope = governance_scopes[scope_name]
            scope["status"] = "in_progress"
            scope["readiness"] = None
            scope["drift_status"] = "changed"
            scope["updated_at"] = timestamp
    write_state(root, state)
    return item


def set_feedback_status(
    root: Path,
    feedback_id: str,
    *,
    status: str,
    evidence: str,
    actor: str,
) -> dict[str, Any]:
    """Resolve or dismiss feedback while preserving the original observation."""
    from .project import load_state, write_state

    root = root.expanduser().resolve()
    _slug(feedback_id, label="Feedback ID")
    if status not in {"addressed", "dismissed"}:
        raise ContinuityError("Feedback resolution must be addressed or dismissed")
    state = load_state(root)
    value = continuity(state)
    item = next(
        (
            candidate
            for candidate in value["feedback"]
            if isinstance(candidate, dict) and candidate.get("id") == feedback_id
        ),
        None,
    )
    if not isinstance(item, dict):
        raise ContinuityError(f"unknown Feedback: {feedback_id}")
    if item.get("status") in {"addressed", "dismissed"}:
        if item.get("status") == status:
            return item
        raise ContinuityError("Resolved Feedback status cannot change")
    timestamp = _now()
    normalized_actor = _line(actor, label="Feedback resolution actor")
    normalized_evidence = _line(evidence, label="Feedback resolution evidence")
    item["status"] = status
    item["resolution_actor"] = normalized_actor
    item["resolution_evidence"] = normalized_evidence
    item["resolved_at"] = timestamp
    item["updated_at"] = timestamp
    value["decisions"].append(
        {
            "kind": f"feedback-{status}",
            "subject": feedback_id,
            "source": normalized_actor,
            "reason": normalized_evidence,
            "at": timestamp,
        }
    )
    write_state(root, state)
    return item


def feedback_digest_for_skill(state: dict[str, Any], skill_name: str) -> str:
    records = [
        {
            key: item.get(key)
            for key in ("id", "severity", "action", "status", "updated_at")
        }
        for item in continuity(state)["feedback"]
        if isinstance(item, dict) and skill_name in item.get("skills", [])
    ]
    return _digest(records)


def organization_policy_dependencies(state: dict[str, Any]) -> dict[str, str]:
    return {
        policy_id: policy_digest(policy)
        for policy_id, policy in sorted(continuity(state)["policies"].items())
        if isinstance(policy, dict)
        and policy.get("status") == "active"
        and policy.get("enforcement") == "mandatory"
        and _active_by_time(policy)
    }


def coverage(root: Path) -> dict[str, Any]:
    from .project import load_state
    from .skills import list_skills

    root = root.expanduser().resolve()
    state = load_state(root)
    value = continuity(state)
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    skills = list_skills(root)
    now_value = datetime.now(UTC)
    active_policy_values = [
        item
        for item in value["policies"].values()
        if isinstance(item, dict)
        and item.get("status") == "active"
        and _active_by_time(item, now_value=now_value)
    ]
    expiring_exceptions = [
        item["id"]
        for item in value["exceptions"].values()
        if isinstance(item, dict)
        and item.get("status") == "approved"
        and not _active_by_time(item, now_value=now_value)
    ]
    blockers: list[str] = []
    for name, scope in scopes.items() if isinstance(scopes, dict) else []:
        if (
            not isinstance(scope, dict)
            or scope.get("status") != "complete"
            or scope.get("drift_status", "clean") != "clean"
        ):
            blockers.append(f"governance:{name}")
    blockers.extend(
        f"skill:{item['name']}" for item in skills if item.get("status") != "active"
    )
    blockers.extend(
        f"feedback:{item['id']}"
        for item in value["feedback"]
        if isinstance(item, dict) and item.get("status") == "open"
    )
    return {
        "status": "ready" if not blockers else "attention",
        "governance": {
            "total": len(scopes) if isinstance(scopes, dict) else 0,
            "ready": sum(
                1
                for item in scopes.values()
                if isinstance(item, dict)
                and item.get("status") == "complete"
                and item.get("drift_status", "clean") == "clean"
            )
            if isinstance(scopes, dict)
            else 0,
            "drift_issues": len(value["drift"].get("issues", [])),
        },
        "skills": {
            "total": len(skills),
            "active": sum(1 for item in skills if item.get("status") == "active"),
            "items": skills,
        },
        "quality": state.get("quality", {}).get("baseline"),
        "policies": {
            "active": len(active_policy_values),
            "mandatory": sum(
                1
                for item in active_policy_values
                if item.get("enforcement") == "mandatory"
            ),
        },
        "expired_exceptions": sorted(expiring_exceptions),
        "repositories": len(value["repositories"]),
        "contracts": len(value["contracts"]),
        "open_feedback": sum(
            1
            for item in value["feedback"]
            if isinstance(item, dict) and item.get("status") == "open"
        ),
        "blockers": sorted(blockers),
    }
