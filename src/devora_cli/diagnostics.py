"""Read-only project diagnostics and pilot-readiness reporting."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .continuity import continuity, inspect_drift
from .project import load_state, payload
from .skills import list_skills
from .version import __version__

CONTEXT_FILES = {
    "product.md",
    "engineering.md",
    "architecture.md",
    "rules.md",
    "risks.md",
    "decisions.md",
}
DIAGNOSTIC_PROFILES = {"standard", "pilot"}


class DiagnosticError(ValueError):
    """Invalid diagnostic request or report destination."""


def _digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _check(
    check_id: str,
    *,
    status: str,
    summary: str,
    details: list[str] | None = None,
    action: str | None = None,
    pilot_required: bool = False,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "status": status,
        "summary": summary,
        "details": details or [],
        "action": action,
        "pilot_required": pilot_required,
    }


def _project_file_check(root: Path) -> dict[str, Any]:
    required = [root / ".devora" / "project.md"] + [
        root / ".devora" / "context" / name for name in sorted(CONTEXT_FILES)
    ]
    missing = [
        path.relative_to(root).as_posix() for path in required if not path.is_file()
    ]
    unsafe = [
        path.relative_to(root).as_posix() for path in required if path.is_symlink()
    ]
    details = [
        *(f"missing:{path}" for path in missing),
        *(f"symlink:{path}" for path in unsafe),
    ]
    return _check(
        "project-files",
        status="fail" if details else "pass",
        summary="Required project and context files are intact."
        if not details
        else "Required Devora project files are missing or unsafe.",
        details=details,
        action="Run `devora integration upgrade` after restoring project-owned context files."
        if details
        else None,
        pilot_required=True,
    )


def _version_check(state: dict[str, Any]) -> dict[str, Any]:
    recorded = state.get("devora_version")
    current = recorded == __version__
    return _check(
        "devora-version",
        status="pass" if current else "warn",
        summary=f"Project state matches Devora {__version__}."
        if current
        else f"Project state records {recorded}; installed CLI is {__version__}.",
        action="Run `devora integration upgrade` with the selected integration."
        if not current
        else None,
        pilot_required=True,
    )


def _adapter_check(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    integration = state.get("integration")
    install = state.get("install", {})
    owners = [integration] if isinstance(integration, str) else []
    missing: list[str] = []
    modified: list[str] = []
    unsafe: list[str] = []
    tracked = 0
    for owner in owners:
        record = install.get(owner) if isinstance(install, dict) else None
        files = record.get("files", {}) if isinstance(record, dict) else {}
        if not isinstance(files, dict):
            continue
        for relative, expected in files.items():
            if not isinstance(relative, str) or not isinstance(expected, str):
                continue
            tracked += 1
            relative_path = Path(relative)
            if relative_path.is_absolute() or ".." in relative_path.parts:
                unsafe.append(relative)
                continue
            path = root / relative_path
            try:
                path.resolve().relative_to(root.resolve())
            except ValueError:
                unsafe.append(relative)
                continue
            current = root
            path_is_unsafe = False
            for part in relative_path.parts:
                current = current / part
                if current.is_symlink():
                    path_is_unsafe = True
                    break
            if path_is_unsafe:
                unsafe.append(relative)
            elif not path.is_file():
                missing.append(relative)
            elif _digest_file(path) != expected:
                modified.append(relative)
    if not isinstance(integration, str) or tracked == 0:
        return _check(
            "agent-adapter",
            status="fail",
            summary="No active tracked coding-agent adapter is installed.",
            action="Run `devora integration use <integration>`.",
            pilot_required=True,
        )
    details = [
        *(f"missing:{path}" for path in sorted(missing)),
        *(f"modified:{path}" for path in sorted(modified)),
        *(f"unsafe:{path}" for path in sorted(unsafe)),
    ]
    status = "fail" if missing or unsafe else "warn" if modified else "pass"
    return _check(
        "agent-adapter",
        status=status,
        summary=f"Tracked {tracked} files for the {integration} adapter."
        if not details
        else "The coding-agent adapter differs from its installed ownership record.",
        details=details,
        action="Review project-owned modifications, then run `devora integration upgrade`."
        if details
        else None,
        pilot_required=True,
    )


def _governance_check(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    governance = state.get("governance", {})
    scopes = governance.get("scopes", {}) if isinstance(governance, dict) else {}
    complete = (
        [
            name
            for name, scope in scopes.items()
            if isinstance(scope, dict)
            and scope.get("status") == "complete"
            and scope.get("readiness") in {"ready", "limited"}
        ]
        if isinstance(scopes, dict)
        else []
    )
    incomplete = (
        [
            name
            for name, scope in scopes.items()
            if not isinstance(scope, dict) or scope.get("status") != "complete"
        ]
        if isinstance(scopes, dict)
        else []
    )
    drift = inspect_drift(root, state)
    details = [
        *(f"incomplete:{name}" for name in sorted(incomplete)),
        *(f"drift:{issue['id']}" for issue in drift["issues"]),
    ]
    if not scopes:
        status = "warn"
        summary = "No Governance scope has been recorded."
    elif details:
        status = "fail" if drift["issues"] else "warn"
        summary = "Governance contains incomplete or drifted scopes."
    else:
        status = "pass"
        summary = f"{len(complete)} Governance scopes are current."
    return _check(
        "governance",
        status=status,
        summary=summary,
        details=details,
        action="Run `devora govern drift`, then re-govern only affected scopes."
        if status != "pass"
        else None,
        pilot_required=True,
    )


def _quality_check(state: dict[str, Any]) -> dict[str, Any]:
    quality = state.get("quality", {})
    baseline = quality.get("baseline") if isinstance(quality, dict) else None
    if not isinstance(baseline, dict):
        return _check(
            "quality-baseline",
            status="warn",
            summary="No project quality capability baseline exists.",
            action="Run `devora quality scan`.",
            pilot_required=True,
        )
    status = "pass" if baseline.get("status") == "complete" else "warn"
    limitations: list[str] = []
    if baseline.get("truncated"):
        limitations.append("file limit reached")
    if baseline.get("errors"):
        limitations.append("scan errors")
    if baseline.get("skipped_symlinks"):
        limitations.append("unsafe or unresolved symlinks")
    return _check(
        "quality-baseline",
        status=status,
        summary=(
            f"Quality baseline is {baseline.get('status')} with "
            f"{len(baseline.get('capabilities', {}))} declared capabilities."
        ),
        details=[f"gap:{value}" for value in baseline.get("gaps", [])],
        action=(
            "Resolve "
            + (", ".join(limitations) if limitations else "quality scan limitations")
            + " and rerun `devora quality scan`."
        )
        if status != "pass"
        else None,
        pilot_required=True,
    )


def _skill_check(root: Path) -> dict[str, Any]:
    skills = list_skills(root)
    active = [item for item in skills if item.get("status") == "active"]
    inactive = [
        f"{item.get('name')}:{item.get('status')}"
        for item in skills
        if item.get("status") != "active"
    ]
    if not skills:
        status = "warn"
        summary = "No project Skill has been installed or created."
    elif inactive:
        status = "warn"
        summary = "Some project Skills are not active."
    else:
        status = "pass"
        summary = f"All {len(active)} project Skills are active."
    return _check(
        "project-skills",
        status=status,
        summary=summary,
        details=inactive,
        action="Review and revalidate only the listed Skills."
        if status != "pass"
        else None,
        pilot_required=True,
    )


def _source_status(root: Path, source: dict[str, Any]) -> tuple[str, str]:
    raw_path = source.get("path")
    if not isinstance(raw_path, str):
        return "invalid", str(raw_path)
    relative = Path(raw_path)
    if relative.is_absolute() or ".." in relative.parts:
        return "unsafe", raw_path
    path = root / relative
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return "unsafe", raw_path
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return "unsafe", raw_path
    if not path.is_file():
        return "missing", raw_path
    expected = source.get("digest")
    return ("current" if _digest_file(path) == expected else "changed"), raw_path


def _continuity_check(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    value = continuity(state)
    current = datetime.now(UTC)
    horizon = current + timedelta(days=30)
    details: list[str] = []
    hard_fail = False
    for source_id, source in sorted(value["policy_sources"].items()):
        if not isinstance(source, dict):
            details.append(f"policy-source-invalid:{source_id}")
            hard_fail = True
            continue
        status, path = _source_status(root, source)
        if status != "current":
            details.append(f"policy-source-{status}:{source_id}:{path}")
            hard_fail = True
    for policy_id, policy in sorted(value["policies"].items()):
        if not isinstance(policy, dict) or policy.get("status") != "active":
            continue
        expires_at = policy.get("expires_at")
        if isinstance(expires_at, str):
            try:
                expiry = datetime.fromisoformat(expires_at)
            except ValueError:
                details.append(f"policy-expiry-invalid:{policy_id}")
                hard_fail = True
                continue
            if expiry.tzinfo is None:
                details.append(f"policy-expiry-invalid:{policy_id}")
                hard_fail = True
                continue
            if expiry <= current:
                details.append(f"policy-expired:{policy_id}")
            elif expiry <= horizon:
                details.append(f"policy-expiring:{policy_id}:{expires_at}")
    for exception_id, exception in sorted(value["exceptions"].items()):
        if not isinstance(exception, dict) or exception.get("status") != "approved":
            continue
        expires_at = exception.get("expires_at")
        if not isinstance(expires_at, str):
            details.append(f"exception-expiry-invalid:{exception_id}")
            hard_fail = True
            continue
        try:
            expiry = datetime.fromisoformat(expires_at)
        except ValueError:
            details.append(f"exception-expiry-invalid:{exception_id}")
            hard_fail = True
            continue
        if expiry.tzinfo is None:
            details.append(f"exception-expiry-invalid:{exception_id}")
            hard_fail = True
            continue
        if expiry <= current:
            details.append(f"exception-expired:{exception_id}")
            hard_fail = True
        elif expiry <= horizon:
            details.append(
                f"exception-expiring:{exception_id}:{exception['expires_at']}"
            )
    open_feedback = [
        item
        for item in value["feedback"]
        if isinstance(item, dict) and item.get("status") == "open"
    ]
    details.extend(
        f"feedback-open:{item['id']}:{item['severity']}" for item in open_feedback
    )
    if any(item.get("severity") in {"L3", "L4"} for item in open_feedback):
        hard_fail = True
    status = "fail" if hard_fail else "warn" if details else "pass"
    return _check(
        "continuity",
        status=status,
        summary="Continuous-governance lifecycle state is current."
        if not details
        else "Continuous-governance items need review.",
        details=details,
        action="Sync changed policy sources, retire expired rules, revoke expired exceptions, and resolve named feedback."
        if details
        else None,
        pilot_required=True,
    )


def _change_check(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    active = state.get("active_change")
    if not isinstance(active, dict):
        return _check(
            "active-change",
            status="pass",
            summary="No unfinished Change is active.",
            pilot_required=True,
        )
    gate = payload(root, state)["release_gate"]
    return _check(
        "active-change",
        status="warn",
        summary=f"Change {active['name']} is still active ({gate['decision']}).",
        details=gate["blockers"],
        action="Complete, close, or explicitly abandon the active Change before pilot acceptance.",
        pilot_required=True,
    )


def _history_check(state: dict[str, Any]) -> dict[str, Any]:
    history = state.get("history", [])
    successful = [
        item
        for item in history
        if isinstance(item, dict) and item.get("result") in {"completed", "approved"}
    ]
    return _check(
        "completed-cycle",
        status="pass" if successful else "warn",
        summary=f"{len(successful)} completed or approved Changes are recorded."
        if successful
        else "No completed controlled development cycle is recorded.",
        action="Complete one representative Change before accepting the pilot."
        if not successful
        else None,
        pilot_required=True,
    )


def diagnose(root: Path, *, profile: str = "standard") -> dict[str, Any]:
    """Run bounded, read-only health checks for an initialized project."""
    if profile not in DIAGNOSTIC_PROFILES:
        raise DiagnosticError("Diagnostic profile must be standard or pilot")
    root = root.expanduser().resolve()
    state = load_state(root)
    checks = [
        _version_check(state),
        _project_file_check(root),
        _adapter_check(root, state),
        _governance_check(root, state),
        _quality_check(state),
        _skill_check(root),
        _continuity_check(root, state),
        _change_check(root, state),
        _history_check(state),
    ]
    effective: list[dict[str, Any]] = []
    for check in checks:
        item = dict(check)
        if profile == "pilot" and item["pilot_required"] and item["status"] == "warn":
            item["status"] = "fail"
        effective.append(item)
    failures = [item["id"] for item in effective if item["status"] == "fail"]
    warnings = [item["id"] for item in effective if item["status"] == "warn"]
    status = "blocked" if failures else "attention" if warnings else "ready"
    return {
        "profile": profile,
        "status": status,
        "pilot_ready": profile == "pilot" and status == "ready",
        "project_root": str(root),
        "schema_version": state["schema_version"],
        "devora_version": state["devora_version"],
        "checked_at": datetime.now(UTC).isoformat(),
        "failures": failures,
        "warnings": warnings,
        "checks": effective,
    }


def render_diagnostic_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Devora Project Diagnostic",
        "",
        f"- **Profile**: {report['profile']}",
        f"- **Status**: {report['status']}",
        f"- **Pilot ready**: {'yes' if report['pilot_ready'] else 'no'}",
        f"- **Checked at**: {report['checked_at']}",
        "",
        "## Checks",
        "",
    ]
    for check in report["checks"]:
        lines.append(
            f"- **{check['id']}** — {check['status'].upper()}: {check['summary']}"
        )
        for detail in check["details"]:
            lines.append(f"  - {detail}")
        if check["action"]:
            lines.append(f"  - Next: {check['action']}")
    return "\n".join(lines) + "\n"


def write_diagnostic_report(
    root: Path, destination: Path, report: dict[str, Any]
) -> Path:
    root = root.expanduser().resolve()
    path = destination if destination.is_absolute() else root / destination
    path = path.expanduser().resolve()
    if path.suffix.lower() not in {".md", ".json"}:
        raise DiagnosticError("Diagnostic report must use .md or .json")
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise DiagnosticError("Diagnostic report must stay inside the project") from exc
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise DiagnosticError(
                f"refusing symlinked diagnostic report path: {current}"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if path.suffix.lower() == ".json"
        else render_diagnostic_markdown(report)
    )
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
    return path
