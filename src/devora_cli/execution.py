"""Bounded command execution for active Change validation evidence."""

from __future__ import annotations

import shlex
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .change_control import normalize_scope_path
from .project import (
    SLUG_RE,
    ProjectStateError,
    _ensure_safe_project_path,
    _is_executable_evidence_path,
    _validate_governance_links,
    _validate_validation_targets,
    active_change_dir,
    load_state,
    record_validation,
)

NONZERO_RESULTS = {"failed", "blocked"}
MAX_TIMEOUT_SECONDS = 86_400


def _evidence_pollution(root: Path, evidence_dir: Path) -> list[str]:
    if not evidence_dir.is_dir():
        return []
    return sorted(
        path.relative_to(root).as_posix()
        for path in evidence_dir.rglob("*")
        if path.is_file()
        and _is_executable_evidence_path(path.relative_to(root).as_posix())
    )


def _command_arguments(command: str) -> list[str]:
    try:
        arguments = shlex.split(command)
    except ValueError as exc:
        raise ProjectStateError(f"Invalid validation command: {exc}") from exc
    if not arguments:
        raise ProjectStateError("Validation command cannot be empty")
    return arguments


def run_validation_command(
    root: Path,
    validation_id: str,
    *,
    command: str,
    timeout_seconds: int = 600,
    nonzero_result: str = "failed",
    evidence: list[str] | None = None,
    environment: str = "local",
    provider: str = "devora-command-runner",
    required: bool | None = None,
    target_paths: list[str] | None = None,
    risk_links: list[str] | None = None,
    control_links: list[str] | None = None,
) -> dict[str, Any]:
    """Execute one command without a shell and retain its complete output."""
    root = root.expanduser().resolve()
    if not SLUG_RE.fullmatch(validation_id):
        raise ProjectStateError("Validation ID must be lowercase kebab-case")
    if timeout_seconds < 1 or timeout_seconds > MAX_TIMEOUT_SECONDS:
        raise ProjectStateError(
            f"Validation timeout must be between 1 and {MAX_TIMEOUT_SECONDS} seconds"
        )
    if nonzero_result not in NONZERO_RESULTS:
        raise ProjectStateError("Non-zero result must be failed or blocked")
    normalized_environment = " ".join(environment.split())
    normalized_provider = " ".join(provider.split())
    if not normalized_environment:
        raise ProjectStateError("Validation environment cannot be empty")
    if not normalized_provider:
        raise ProjectStateError("Validation provider cannot be empty")
    normalized_evidence = [" ".join(value.split()) for value in evidence or []]
    if not all(normalized_evidence):
        raise ProjectStateError("Validation evidence cannot be empty")

    arguments = _command_arguments(command)
    normalized_command = shlex.join(arguments)
    state = load_state(root)
    active = state.get("active_change")
    if not isinstance(active, dict):
        raise ProjectStateError("no active Change")
    existing = active["validation_matrix"].get(validation_id)
    selected_required = (
        existing.get("required") is True
        if isinstance(existing, dict) and required is None
        else True
        if required is None
        else required
    )
    if (
        isinstance(existing, dict)
        and existing.get("required") is True
        and existing.get("sources")
        and not selected_required
    ):
        raise ProjectStateError(
            f"Risk-required Validation cannot be made optional: {validation_id}"
        )
    normalized_targets = sorted(
        {
            normalize_scope_path(value, label="Validation target path")
            for value in target_paths or []
        }
    )
    _validate_validation_targets(active, normalized_targets)
    inherited_risks = (
        existing.get("risk_links", []) if isinstance(existing, dict) else []
    )
    inherited_controls = (
        existing.get("control_links", []) if isinstance(existing, dict) else []
    )
    _validate_governance_links(
        state,
        active,
        risk_links=sorted({*inherited_risks, *(risk_links or [])}),
        control_links=sorted({*inherited_controls, *(control_links or [])}),
    )
    execution_dir = active_change_dir(root, state) / "evidence" / "executions"
    _ensure_safe_project_path(root, execution_dir, label="Validation execution path")
    execution_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir = execution_dir.parent
    polluted_before = _evidence_pollution(root, evidence_dir)
    if polluted_before:
        raise ProjectStateError(
            "Validation evidence contains source-like files that can pollute host "
            "tool discovery; rename them to .snapshot, .json, .log, or .txt: "
            + ", ".join(polluted_before)
        )
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    log_path = execution_dir / f"{validation_id}-{stamp}.log"
    relative_log = log_path.relative_to(root).as_posix()

    started = time.monotonic()
    exit_code: int | None = None
    failure: str | None = None
    with log_path.open("wb") as log:
        header = (
            f"Devora validation: {validation_id}\n"
            f"Command: {normalized_command}\n"
            f"Environment: {normalized_environment}\n"
            f"Timeout: {timeout_seconds}s\n\n"
        )
        log.write(header.encode("utf-8"))
        log.flush()
        try:
            process = subprocess.Popen(
                arguments,
                cwd=root,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        except OSError as exc:
            failure = f"Command could not start: {exc}"
            log.write(f"\n{failure}\n".encode("utf-8", errors="replace"))
        else:
            try:
                exit_code = process.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                failure = f"Command exceeded the {timeout_seconds}s timeout."
                log.write(f"\n{failure}\n".encode())

    duration_seconds = round(time.monotonic() - started, 3)
    polluted_after = _evidence_pollution(root, evidence_dir)
    if polluted_after:
        result = "blocked"
        observation = (
            "Validation created source-like evidence that can pollute later host "
            "checks: " + ", ".join(polluted_after)
        )
    elif failure is not None:
        result = "blocked"
        observation = failure
    elif exit_code == 0:
        result = "passed"
        observation = f"Command completed with exit code 0 in {duration_seconds}s."
    else:
        result = nonzero_result
        observation = (
            f"Command completed with exit code {exit_code} in {duration_seconds}s."
        )
    observations = [observation, *normalized_evidence]
    value = record_validation(
        root,
        validation_id,
        result=result,
        evidence=observations,
        command=normalized_command,
        environment=normalized_environment,
        required=selected_required,
        execution="automatic",
        provider=normalized_provider,
        target_paths=normalized_targets,
        risk_links=risk_links,
        control_links=control_links,
        artifact_refs=[relative_log],
    )
    value["execution_run"] = {
        "validation_id": validation_id,
        "result": result,
        "command": normalized_command,
        "exit_code": exit_code,
        "duration_seconds": duration_seconds,
        "environment": normalized_environment,
        "provider": normalized_provider,
        "artifact": relative_log,
    }
    return value
