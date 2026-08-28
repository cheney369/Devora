from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from devora_cli.cli import app
from devora_cli.diagnostics import diagnose, write_diagnostic_report
from devora_cli.governance import (
    complete_governance,
    conclude_finding,
    record_finding,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import (
    close_change,
    load_state,
    scan_quality,
    start_change,
    write_state,
)
from devora_cli.skills import create_skill, validate_skill

runner = CliRunner()


def _write(root: Path, relative: str, content: str = "fixture\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _complete_pilot_cycle(root: Path) -> None:
    source = _write(root, "src/orders.py", "OWNER = 'orders'\n")
    start_governance(root, "orders")
    record_finding(
        root,
        "orders",
        "orders-owner",
        category="knowledge",
        statement="Orders owns order behavior.",
        evidence=[source.relative_to(root).as_posix()],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        root,
        "orders",
        "orders-owner",
        outcome="fact",
        conclusion="Orders owns order behavior.",
    )
    complete_governance(root, "orders")
    scan_quality(root)
    create_skill(
        root,
        "edit-orders",
        description="Edit behavior in the governed orders module.",
        instructions="Honor its ownership boundary.",
    )
    validate_skill(root, "edit-orders", governance_scopes=["orders"])
    start_change(
        root,
        "pilot-cycle",
        governance_scopes=["orders"],
        skills=["edit-orders"],
        change_types=["general"],
    )
    close_change(root, "completed")


def test_standard_doctor_is_read_only_and_can_write_explicit_report(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    state_path = tmp_path / ".devora/state.json"
    before = state_path.read_bytes()

    report = diagnose(tmp_path)

    assert report["status"] == "attention"
    assert report["failures"] == []
    assert {
        "governance",
        "quality-baseline",
        "project-skills",
        "completed-cycle",
    } <= set(report["warnings"])
    assert state_path.read_bytes() == before
    destination = write_diagnostic_report(
        tmp_path, Path("reports/devora-health.md"), report
    )
    assert destination.is_file()
    assert "Devora Project Diagnostic" in destination.read_text(encoding="utf-8")


def test_pilot_doctor_requires_and_accepts_a_complete_representative_cycle(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    initial = diagnose(tmp_path, profile="pilot")
    assert initial["status"] == "blocked"
    assert not initial["pilot_ready"]

    _complete_pilot_cycle(tmp_path)
    accepted = diagnose(tmp_path, profile="pilot")

    assert accepted["status"] == "ready"
    assert accepted["pilot_ready"]
    assert accepted["failures"] == []


def test_doctor_detects_modified_agent_adapter_without_overwriting_it(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    adapter = tmp_path / ".agents/skills/devora/SKILL.md"
    adapter.write_text(
        adapter.read_text(encoding="utf-8") + "\nProject customization.\n",
        encoding="utf-8",
    )

    report = diagnose(tmp_path, profile="pilot")
    check = next(item for item in report["checks"] if item["id"] == "agent-adapter")
    assert check["status"] == "fail"
    assert check["details"] == ["modified:.agents/skills/devora/SKILL.md"]
    assert adapter.read_text(encoding="utf-8").endswith("Project customization.\n")


def test_doctor_cli_has_ci_exit_code_and_machine_readable_output(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    blocked = runner.invoke(
        app,
        [
            "doctor",
            str(tmp_path),
            "--profile",
            "pilot",
            "--fail-on-issues",
            "--json",
        ],
    )
    assert blocked.exit_code == 2
    assert '"status": "blocked"' in blocked.stdout

    _complete_pilot_cycle(tmp_path)
    ready = runner.invoke(
        app,
        [
            "doctor",
            str(tmp_path),
            "--profile",
            "pilot",
            "--fail-on-issues",
            "--json",
        ],
    )
    assert ready.exit_code == 0
    assert '"pilot_ready": true' in ready.stdout


def test_doctor_never_follows_unsafe_tracked_adapter_paths(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    state = load_state(tmp_path)
    state["install"]["codex"]["files"] = {"../outside-secret": "0" * 64}
    write_state(tmp_path, state)

    report = diagnose(tmp_path)
    check = next(item for item in report["checks"] if item["id"] == "agent-adapter")
    assert check["status"] == "fail"
    assert check["details"] == ["unsafe:../outside-secret"]
