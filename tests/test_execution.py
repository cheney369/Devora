from __future__ import annotations

import json
import shlex
import sys
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from devora_cli.cli import app
from devora_cli.execution import run_validation_command
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import ProjectStateError, record_validation, start_change


def _project(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    start_change(tmp_path, "command-evidence", allowed_paths=["src"])


def _python_command(source: str) -> str:
    return shlex.join([sys.executable, "-c", source])


def test_validation_command_records_passed_result_and_complete_log(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    value = run_validation_command(
        tmp_path,
        "unit-regression",
        command=_python_command("print('focused suite passed')"),
        provider="pytest",
        environment="fixture",
        target_paths=["src"],
    )

    run = value["execution_run"]
    assert run["result"] == "passed"
    assert run["exit_code"] == 0
    log = tmp_path / run["artifact"]
    assert log.is_file()
    assert "focused suite passed" in log.read_text(encoding="utf-8")
    recorded = value["active_change"]["validation_matrix"]["unit-regression"]
    assert recorded["result"] == "passed"
    assert recorded["execution"] == "automatic"
    assert recorded["artifact_refs"] == [run["artifact"]]


@pytest.mark.parametrize(
    ("classification", "expected"),
    [("failed", "failed"), ("blocked", "blocked")],
)
def test_validation_command_classifies_nonzero_result(
    tmp_path: Path, classification: str, expected: str
) -> None:
    _project(tmp_path)
    value = run_validation_command(
        tmp_path,
        "focused-check",
        command=_python_command("raise SystemExit(7)"),
        nonzero_result=classification,
        target_paths=["src"],
    )

    assert value["execution_run"]["result"] == expected
    assert value["execution_run"]["exit_code"] == 7


def test_validation_command_preserves_an_existing_optional_check(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    record_validation(
        tmp_path,
        "local-focused-check",
        result="blocked",
        evidence=["Environment is unavailable."],
        required=False,
        target_paths=["src"],
    )

    value = run_validation_command(
        tmp_path,
        "local-focused-check",
        command=_python_command("raise SystemExit(7)"),
        nonzero_result="blocked",
        target_paths=["src"],
    )

    assert (
        value["active_change"]["validation_matrix"]["local-focused-check"]["required"]
        is False
    )


def test_validation_command_can_restore_an_ad_hoc_check_to_optional(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    record_validation(
        tmp_path,
        "local-focused-check",
        result="blocked",
        evidence=["Environment is unavailable."],
        required=True,
        target_paths=["src"],
    )

    value = run_validation_command(
        tmp_path,
        "local-focused-check",
        command=_python_command("raise SystemExit(7)"),
        nonzero_result="blocked",
        required=False,
        target_paths=["src"],
    )

    assert (
        value["active_change"]["validation_matrix"]["local-focused-check"]["required"]
        is False
    )


def test_validation_command_records_missing_tool_as_blocked(tmp_path: Path) -> None:
    _project(tmp_path)
    value = run_validation_command(
        tmp_path,
        "dynamic-security-assessment",
        command="devora-tool-that-does-not-exist --scan",
        target_paths=["src"],
    )

    assert value["execution_run"]["result"] == "blocked"
    assert value["execution_run"]["exit_code"] is None
    log = tmp_path / value["execution_run"]["artifact"]
    assert "could not start" in log.read_text(encoding="utf-8")


def test_validation_command_records_timeout_as_blocked(tmp_path: Path) -> None:
    _project(tmp_path)
    started = time.monotonic()
    value = run_validation_command(
        tmp_path,
        "bounded-check",
        command=_python_command("import time; time.sleep(10)"),
        timeout_seconds=1,
        target_paths=["src"],
    )

    assert time.monotonic() - started < 7
    assert value["execution_run"]["result"] == "blocked"
    log = tmp_path / value["execution_run"]["artifact"]
    assert "exceeded the 1s timeout" in log.read_text(encoding="utf-8")


def test_validation_command_rejects_unsafe_identity_before_execution(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    marker = tmp_path / "marker"
    command = _python_command(
        f"from pathlib import Path; Path({str(marker)!r}).touch()"
    )

    with pytest.raises(ProjectStateError, match="lowercase kebab-case"):
        run_validation_command(tmp_path, "../escape", command=command)

    assert not marker.exists()


def test_validation_command_rejects_symlinked_evidence_before_execution(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    change_dir = tmp_path / ".devora/changes/command-evidence"
    redirected = tmp_path / "redirected-evidence"
    redirected.mkdir()
    try:
        (change_dir / "evidence").symlink_to(redirected, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable")
    marker = tmp_path / "marker"
    command = _python_command(
        f"from pathlib import Path; Path({str(marker)!r}).touch()"
    )

    with pytest.raises(ProjectStateError, match="refusing symlinked"):
        run_validation_command(tmp_path, "bounded-check", command=command)

    assert not marker.exists()


def test_validation_command_rejects_source_like_evidence_pollution(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    evidence = tmp_path / ".devora/changes/command-evidence/evidence/probe.ts"
    evidence.parent.mkdir()
    evidence.write_text("export const probe = true;\n", encoding="utf-8")
    marker = tmp_path / "marker"
    command = _python_command(
        f"from pathlib import Path; Path({str(marker)!r}).touch()"
    )

    with pytest.raises(ProjectStateError, match="pollute host tool discovery"):
        run_validation_command(tmp_path, "bounded-check", command=command)

    assert not marker.exists()


def test_validation_artifact_inside_devora_uses_non_source_extension(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    evidence_dir = tmp_path / ".devora/changes/command-evidence/evidence"
    evidence_dir.mkdir()
    unsafe = evidence_dir / "openapi-probe.py"
    unsafe.write_text("print('probe')\n", encoding="utf-8")

    with pytest.raises(ProjectStateError, match="source-code extension"):
        record_validation(
            tmp_path,
            "contract-probe",
            result="passed",
            evidence=["The probe passed."],
            artifact_refs=[unsafe.relative_to(tmp_path).as_posix()],
        )


def test_quality_run_cli_exports_evidence_and_can_fail_the_caller(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "quality",
            "run",
            "focused-check",
            str(tmp_path),
            "--command",
            _python_command("raise SystemExit(3)"),
            "--target",
            "src",
            "--fail-on-result",
            "--json",
        ],
    )

    assert result.exit_code == 2
    value = json.loads(result.stdout)
    assert value["execution_run"]["result"] == "failed"
    assert (tmp_path / value["execution_run"]["artifact"]).is_file()
