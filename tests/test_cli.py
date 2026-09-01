from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from devora_cli.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "devora 2.0.0rc5"


def test_init_creates_v2_state_and_has_no_role_option(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "init",
            str(tmp_path),
            "--integration",
            "codex",
            "--language",
            "zh-CN",
        ],
    )
    assert result.exit_code == 0
    state = json.loads((tmp_path / ".devora/state.json").read_text(encoding="utf-8"))
    assert state["artifact_language"] == "zh-CN"
    assert state["integration"] == "codex"
    assert "$devora" in result.stdout

    rejected = runner.invoke(app, ["init", str(tmp_path), "--role", "frontend"])
    assert rejected.exit_code == 2


def test_cli_restores_an_invalid_state_from_the_previous_backup(tmp_path: Path) -> None:
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    assert (
        runner.invoke(app, ["init", str(tmp_path), "--language", "en"]).exit_code == 0
    )
    (tmp_path / ".devora/state.json").write_text("{broken", encoding="utf-8")

    restored = runner.invoke(app, ["state", "restore", str(tmp_path), "--json"])

    assert restored.exit_code == 0
    assert json.loads(restored.stdout)["recovered"] is True
    assert runner.invoke(app, ["status", str(tmp_path), "--json"]).exit_code == 0


def test_status_and_quick_change_lifecycle_return_json(tmp_path: Path) -> None:
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    initial = runner.invoke(app, ["status", str(tmp_path), "--json"])
    assert initial.exit_code == 0
    assert json.loads(initial.stdout)["next_action"] == "start_change"

    started = runner.invoke(
        app, ["change", "start", "small-fix", str(tmp_path), "--json"]
    )
    assert started.exit_code == 0
    payload = json.loads(started.stdout)
    assert Path(payload["CHANGE_FILE"]).is_file()
    assert {path.name for path in Path(payload["CHANGE_DIR"]).iterdir()} == {
        "change.md"
    }

    closed = runner.invoke(
        app,
        ["change", "close", str(tmp_path), "--result", "completed", "--json"],
    )
    assert closed.exit_code == 0
    assert json.loads(closed.stdout)["active_change"] is None


def test_cli_starts_a_module_scoped_change(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    started = runner.invoke(
        app,
        [
            "change",
            "start",
            "refund-control",
            str(tmp_path),
            "--module",
            "payments",
            "--json",
        ],
    )
    assert started.exit_code == 0
    payload = json.loads(started.stdout)
    assert payload["active_change"]["module"] == "payments"
    assert Path(payload["CHANGE_DIR"]).relative_to(tmp_path) == (
        Path(".devora/changes/payments/refund-control")
    )


def test_cli_selects_a_standard_change_profile(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    started = runner.invoke(
        app,
        [
            "change",
            "start",
            "release-assessment",
            str(tmp_path),
            "--profile",
            "validation-only",
            "--json",
        ],
    )

    assert started.exit_code == 0
    payload = json.loads(started.stdout)
    assert payload["active_change"]["profile"] == "validation-only"
    assert payload["active_change"]["workflow"] == "tracked"


def test_cli_normalizes_multi_source_requirement_baseline(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    runner.invoke(app, ["change", "start", "refund-copy", str(tmp_path)])
    prd = tmp_path / "requirements/refund.md"
    prd.parent.mkdir(parents=True)
    prd.write_text("Show the refund reason.\n", encoding="utf-8")

    recorded = runner.invoke(
        app,
        [
            "change",
            "source",
            "record",
            "refund-prd",
            "--kind",
            "file",
            "--location",
            "requirements/refund.md",
            str(tmp_path),
            "--status",
            "read",
            "--summary",
            "The PRD requires a visible refund reason.",
            "--json",
        ],
    )
    assert recorded.exit_code == 0, recorded.stdout
    assert json.loads(recorded.stdout)["requirements"]["status"] == "collecting"

    confirmed = runner.invoke(
        app,
        [
            "change",
            "requirement",
            "confirm",
            "--summary",
            "Show the refund reason.",
            "--acceptance",
            "The reason is visible in refund details.",
            "--actor",
            "product-owner",
            str(tmp_path),
            "--json",
        ],
    )
    assert confirmed.exit_code == 0, confirmed.stdout
    assert json.loads(confirmed.stdout)["requirements"]["ready"] is True

    status = runner.invoke(
        app,
        ["change", "requirement", "status", str(tmp_path), "--json"],
    )
    assert status.exit_code == 0
    assert json.loads(status.stdout)["status"] == "confirmed"


def test_cli_tracked_flow_requires_explicit_review_result(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    runner.invoke(app, ["change", "start", "safe-payment", str(tmp_path)])

    assert (
        runner.invoke(app, ["change", "setup", "design", str(tmp_path)]).exit_code == 0
    )
    assert (
        runner.invoke(app, ["change", "complete", "design", str(tmp_path)]).exit_code
        == 0
    )
    assert (
        runner.invoke(app, ["change", "setup", "build", str(tmp_path)]).exit_code == 0
    )
    assert (
        runner.invoke(app, ["change", "complete", "build", str(tmp_path)]).exit_code
        == 0
    )
    assert (
        runner.invoke(app, ["change", "setup", "review", str(tmp_path)]).exit_code == 0
    )
    missing_result = runner.invoke(app, ["change", "complete", "review", str(tmp_path)])
    assert missing_result.exit_code == 1
    assert "Review --result" in missing_result.stdout


def test_cli_rejects_invalid_change_and_empty_ensure(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    invalid = runner.invoke(app, ["change", "start", "Bad Name", str(tmp_path)])
    assert invalid.exit_code == 1
    assert "lowercase kebab-case" in invalid.stdout

    runner.invoke(app, ["change", "start", "valid-name", str(tmp_path)])
    empty = runner.invoke(app, ["change", "ensure", str(tmp_path)])
    assert empty.exit_code == 1
    assert "Select at least one artifact" in empty.stdout


def test_lists_and_switches_integrations(tmp_path: Path) -> None:
    integrations = runner.invoke(app, ["integrations"])
    assert integrations.exit_code == 0
    assert all(name in integrations.stdout for name in ("codex", "claude", "cursor"))

    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    switched = runner.invoke(app, ["integration", "use", "opencode", str(tmp_path)])
    assert switched.exit_code == 0
    state = json.loads((tmp_path / ".devora/state.json").read_text(encoding="utf-8"))
    assert state["integration"] == "opencode"
    assert (tmp_path / ".opencode/commands/devora.md").is_file()
    assert runner.invoke(app, ["integration", "upgrade", str(tmp_path)]).exit_code == 0


def test_cli_validates_and_lists_project_skills(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    skill = tmp_path / ".devora/skills/risk-check/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(
        "---\n"
        "name: risk-check\n"
        "description: Check project-specific technical and business risk.\n"
        "---\n\n"
        "# Risk Check\n\nRead risks.md and verify the required controls.\n",
        encoding="utf-8",
    )

    validated = runner.invoke(
        app, ["skill", "validate", "risk-check", str(tmp_path), "--json"]
    )
    assert validated.exit_code == 0
    assert json.loads(validated.stdout)["status"] == "active"
    listed = runner.invoke(app, ["skill", "list", str(tmp_path), "--json"])
    assert listed.exit_code == 0
    assert json.loads(listed.stdout)["skills"][0]["name"] == "risk-check"


def test_cli_installs_a_reviewed_existing_skill_with_provenance(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    source = tmp_path / "source/existing-check"
    runner.invoke(app, ["init", str(project)])
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text(
        "---\n"
        "name: existing-check\n"
        "description: Reuse a reviewed existing project check.\n"
        "---\n\n"
        "# Existing Check\n\nRun the project-specific checks.\n",
        encoding="utf-8",
    )

    installed = runner.invoke(
        app,
        [
            "skill",
            "install",
            str(source),
            str(project),
            "--source",
            "https://example.com/existing-check",
            "--revision",
            "v1.2.3",
            "--json",
        ],
    )
    assert installed.exit_code == 0
    payload = json.loads(installed.stdout)
    assert payload["source"] == "https://example.com/existing-check"
    assert payload["revision"] == "v1.2.3"
    assert (project / ".devora/skills/existing-check/SKILL.md").is_file()


def test_cli_tracks_governance_clarification_without_extra_files(
    tmp_path: Path,
) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    assert (
        runner.invoke(app, ["govern", "start", "payments", str(tmp_path)]).exit_code
        == 0
    )
    recorded = runner.invoke(
        app,
        [
            "govern",
            "record",
            "payments",
            "refund-threshold",
            "--category",
            "business_risk",
            "--observation",
            "No confirmed threshold is present.",
            "--question",
            "Which refunds require approval?",
            "--impact",
            "The wrong value can release assets.",
            str(tmp_path),
            "--json",
        ],
    )
    assert recorded.exit_code == 0
    assert json.loads(recorded.stdout)["scope"]["unresolved"] == ["refund-threshold"]
    resolved = runner.invoke(
        app,
        [
            "govern",
            "resolve",
            "payments",
            "refund-threshold",
            "--outcome",
            "rule",
            "--answer",
            "Refunds at or above 500 CNY require approval.",
            str(tmp_path),
        ],
    )
    assert resolved.exit_code == 0
    completed = runner.invoke(
        app,
        [
            "govern",
            "complete",
            "payments",
            "--readiness",
            "ready",
            str(tmp_path),
            "--json",
        ],
    )
    assert completed.exit_code == 0
    assert json.loads(completed.stdout)["scope"]["readiness"] == "ready"
    assert not (tmp_path / ".devora/governance").exists()


def test_cli_scans_records_and_concludes_a_governance_finding(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    payment = project / "src/payments/refund.py"
    payment.parent.mkdir(parents=True)
    payment.write_text("def refund(): ...\n", encoding="utf-8")
    assert runner.invoke(app, ["init", str(project)]).exit_code == 0

    scanned = runner.invoke(app, ["govern", "scan", str(project), "--json"])
    assert scanned.exit_code == 0, scanned.stdout
    assert json.loads(scanned.stdout)["risk_hints"]
    assert (
        runner.invoke(app, ["govern", "start", "payments", str(project)]).exit_code == 0
    )

    observed = runner.invoke(
        app,
        [
            "govern",
            "observe",
            "payments",
            "refund-path",
            "--category",
            "business_risk",
            "--statement",
            "The project contains a refund path.",
            "--evidence",
            "src/payments/refund.py",
            "--target",
            "risks",
            str(project),
            "--json",
        ],
    )
    assert observed.exit_code == 0, observed.stdout
    assert json.loads(observed.stdout)["scope"]["candidates"] == ["refund-path"]

    concluded = runner.invoke(
        app,
        [
            "govern",
            "conclude",
            "payments",
            "refund-path",
            "--outcome",
            "fact",
            "--conclusion",
            "Refund behavior moves company assets and requires risk controls.",
            str(project),
            "--json",
        ],
    )
    assert concluded.exit_code == 0, concluded.stdout
    completed = runner.invoke(
        app, ["govern", "complete", "payments", str(project), "--json"]
    )
    assert completed.exit_code == 0, completed.stdout
    assert json.loads(completed.stdout)["scope"]["readiness"] == "ready"
    change = runner.invoke(
        app,
        [
            "change",
            "start",
            "refund-guard",
            str(project),
            "--module",
            "payments",
            "--scope",
            "payments",
            "--json",
        ],
    )
    assert change.exit_code == 0, change.stdout
    assert json.loads(change.stdout)["active_change"]["governance_scopes"] == {
        "payments": "ready"
    }


def test_cli_starts_governance_with_a_coverage_profile(tmp_path: Path) -> None:
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0

    started = runner.invoke(
        app,
        [
            "govern",
            "start",
            "project",
            str(tmp_path),
            "--profile",
            "project",
            "--json",
        ],
    )

    assert started.exit_code == 0, started.stdout
    scope = json.loads(started.stdout)["scope"]
    assert scope["profile"] == "project"
    assert scope["missing_targets"] == [
        "architecture",
        "engineering",
        "product",
        "risks",
        "rules",
    ]


def test_cli_runs_capability_and_controlled_change_workflow(tmp_path: Path) -> None:
    source = tmp_path / "src/app.py"
    source.parent.mkdir()
    source.write_text("VALUE = 1\n", encoding="utf-8")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0

    created = runner.invoke(
        app,
        [
            "skill",
            "create",
            "safe-edit",
            "--description",
            "Safely edit the governed application module.",
            "--instructions",
            "Stay inside the authorized module and run its checks.",
            str(tmp_path),
            "--json",
        ],
    )
    assert created.exit_code == 0, created.stdout
    validated = runner.invoke(
        app,
        [
            "skill",
            "validate",
            "safe-edit",
            str(tmp_path),
            "--scenario",
            "bounded-edit=Edit only the authorized application module.",
            "--json",
        ],
    )
    assert json.loads(validated.stdout)["status"] == "pending_validation"
    scenario = runner.invoke(
        app,
        [
            "skill",
            "scenario",
            "safe-edit",
            "bounded-edit",
            "--result",
            "passed",
            "--evidence",
            "Fixture stayed inside src.",
            str(tmp_path),
            "--json",
        ],
    )
    assert json.loads(scenario.stdout)["status"] == "active"

    started = runner.invoke(
        app,
        [
            "change",
            "start",
            "safe-edit-change",
            str(tmp_path),
            "--skill",
            "safe-edit",
            "--allow",
            "src",
            "--json",
        ],
    )
    assert started.exit_code == 0, started.stdout
    source.write_text("VALUE = 2\n", encoding="utf-8")
    audited = runner.invoke(app, ["change", "audit", str(tmp_path), "--json"])
    assert json.loads(audited.stdout)["scope_audit"]["status"] == "clean"
    for validation_id in ("unit-regression", "service-integration"):
        checked = runner.invoke(
            app,
            [
                "change",
                "validate",
                validation_id,
                "--result",
                "passed",
                "--evidence",
                f"{validation_id} passed",
                str(tmp_path),
                "--json",
            ],
        )
    assert json.loads(checked.stdout)["quality"]["status"] == "passed"
    closed = runner.invoke(
        app,
        [
            "change",
            "close",
            str(tmp_path),
            "--result",
            "completed",
            "--json",
        ],
    )
    assert closed.exit_code == 0, closed.stdout


def test_cli_scans_quality_applies_frontend_policy_and_exports_gate(
    tmp_path: Path,
) -> None:
    source = tmp_path / "web/app.ts"
    source.parent.mkdir(parents=True)
    source.write_text("export const value = 1;\n", encoding="utf-8")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0

    scanned = runner.invoke(app, ["quality", "scan", str(tmp_path), "--json"])
    assert scanned.exit_code == 0, scanned.stdout
    assert json.loads(scanned.stdout)["has_baseline"] is True
    started = runner.invoke(
        app,
        [
            "change",
            "start",
            "frontend-copy",
            str(tmp_path),
            "--allow",
            "web",
            "--type",
            "frontend",
            "--json",
        ],
    )
    assert started.exit_code == 0, started.stdout
    matrix = json.loads(started.stdout)["active_change"]["validation_matrix"]
    for check_id, check in matrix.items():
        arguments = [
            "change",
            "validate",
            check_id,
            "--result",
            "passed",
            "--evidence",
            f"{check_id} passed",
            "--execution",
            check["execution"],
            "--target",
            "web/app.ts",
        ]
        if check["execution"] == "external":
            arguments.extend(("--provider", "frontend-lab"))
        arguments.extend((str(tmp_path), "--json"))
        validated = runner.invoke(app, arguments)
        assert validated.exit_code == 0, validated.stdout

    gated = runner.invoke(app, ["quality", "gate", str(tmp_path), "--json"])
    assert gated.exit_code == 0, gated.stdout
    payload = json.loads(gated.stdout)
    assert payload["release_gate"]["decision"] == "ready"
    assert Path(payload["release_markdown"]).is_file()
    human_gate = runner.invoke(app, ["quality", "gate", str(tmp_path)])
    assert human_gate.exit_code == 0, human_gate.stdout
    assert "No quality baseline" not in human_gate.stdout
    assert "Release decision: ready" in human_gate.stdout
