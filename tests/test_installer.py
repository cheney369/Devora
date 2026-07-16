from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from devora_cli.installer import InstallConflictError, install
from devora_cli.integrations import get_integration


def test_codex_install_creates_skills_and_optional_context_is_absent(
    tmp_path: Path,
) -> None:
    result = install(tmp_path, get_integration("codex"))

    skill = tmp_path / ".agents/skills/devora-specify/SKILL.md"
    assert skill.is_file()
    content = skill.read_text(encoding="utf-8")
    assert 'name: "devora-specify"' in content
    assert "$devora-plan" in content
    assert "internally analyze likely impact" in content
    assert "SRC-001" in content
    assert (tmp_path / ".devora/memory/constitution.md").is_file()
    assert not (tmp_path / ".devora/memory/project-context.md").exists()
    assert result.integration == "codex"
    assert result.artifact_language == "auto"

    metadata = tmp_path / ".agents/skills/devora-specify/agents/openai.yaml"
    assert metadata.is_file()
    metadata_content = metadata.read_text(encoding="utf-8")
    assert 'display_name: "Devora Specify"' in metadata_content
    assert "Use $devora-specify for this task." in metadata_content


def test_generic_install_renders_command_references(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))

    command = tmp_path / ".devora/commands/devora.specify.md"
    content = command.read_text(encoding="utf-8")
    assert "/devora.plan" in content
    assert "__DEVORA_COMMAND_PLAN__" not in content


def test_agent_invocation_styles_are_integration_specific() -> None:
    assert get_integration("codex").invocation("analyze") == "$devora-analyze"
    assert get_integration("claude").invocation("analyze") == "/devora-analyze"
    assert get_integration("generic").invocation("analyze") == "/devora.analyze"


def test_analysis_and_resolution_workflows_are_actionable(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)

    analyze = (tmp_path / integration.command_path("analyze")).read_text(
        encoding="utf-8"
    )
    resolve = (tmp_path / integration.command_path("resolve")).read_text(
        encoding="utf-8"
    )

    assert "analysis.md" in analyze
    assert "AUTO_FIX" in analyze
    assert "USER_DECISION" in analyze
    assert "$devora-resolve" in analyze
    assert "must not modify business source code" in resolve
    assert "never ask the user which document" in resolve
    assert "$devora-analyze" in resolve


def test_production_review_workflow_is_installed(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)

    review = (tmp_path / integration.command_path("review")).read_text(encoding="utf-8")
    implement = (tmp_path / integration.command_path("implement")).read_text(
        encoding="utf-8"
    )

    assert "AWAITING_HUMAN" in review
    assert "must not silently repair business source code" in review
    assert "$devora-implement" in review
    assert "$devora-review" in implement
    assert "active download/build/test progress" in implement
    assert "IN_PROGRESS" in implement


def test_rerun_is_idempotent(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    result = install(tmp_path, get_integration("codex"))

    assert result.unchanged
    assert result.written == (Path(".devora/integrations/codex.manifest.json"),)


def test_modified_managed_file_requires_force(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    skill = tmp_path / ".agents/skills/devora-plan/SKILL.md"
    skill.write_text("customized\n", encoding="utf-8")

    with pytest.raises(InstallConflictError):
        install(tmp_path, integration)

    install(tmp_path, integration, force=True)
    assert "customized" not in skill.read_text(encoding="utf-8")


def test_constitution_is_never_overwritten(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    constitution = tmp_path / ".devora/memory/constitution.md"
    constitution.write_text("# My Rules\n", encoding="utf-8")

    install(tmp_path, integration, force=True)

    assert constitution.read_text(encoding="utf-8") == "# My Rules\n"


def test_feature_scripts_create_the_artifact_chain(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    scripts = tmp_path / ".devora/scripts/bash"

    created = subprocess.run(
        [scripts / "create-new-feature.sh", "--json", "--short-name", "user-disable"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    created_data = json.loads(created.stdout)
    assert Path(created_data["SPEC_FILE"]).is_file()
    assert Path(created_data["INTAKE_FILE"]).is_file()
    assert Path(created_data["SUMMARY_FILE"]).is_file()
    assert created_data["ARTIFACT_LANGUAGE"] == "auto"
    assert (tmp_path / ".devora/feature.json").is_file()

    plan = subprocess.run(
        [scripts / "setup-plan.sh", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    plan_data = json.loads(plan.stdout)
    assert Path(plan_data["PLAN_FILE"]).is_file()
    assert Path(plan_data["TEST_CASES_FILE"]).is_file()

    tasks = subprocess.run(
        [scripts / "setup-tasks.sh", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    tasks_data = json.loads(tasks.stdout)
    assert Path(tasks_data["TASKS_FILE"]).is_file()

    checked = subprocess.run(
        [
            scripts / "check-prerequisites.sh",
            "--json",
            "--require-plan",
            "--require-tasks",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    checked_data = json.loads(checked.stdout)
    assert checked_data["FEATURE_DIR"].endswith("001-user-disable")
    analysis_file = Path(checked_data["ANALYSIS_FILE"])
    assert analysis_file.name == "analysis.md"
    assert Path(checked_data["INTAKE_FILE"]).name == "intake.md"
    assert Path(checked_data["SUMMARY_FILE"]).name == "summary.md"
    assert Path(checked_data["TEST_CASES_FILE"]).name == "test-cases.md"

    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(
            [
                scripts / "check-prerequisites.sh",
                "--json",
                "--require-plan",
                "--require-tasks",
                "--require-analysis",
            ],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )

    analysis_file.write_text("# Analysis\n\n**Result**: READY\n", encoding="utf-8")
    resolved = subprocess.run(
        [
            scripts / "check-prerequisites.sh",
            "--json",
            "--require-plan",
            "--require-tasks",
            "--require-analysis",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(resolved.stdout)["ANALYSIS_FILE"] == str(analysis_file)

    review = subprocess.run(
        [scripts / "setup-review.sh", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    review_data = json.loads(review.stdout)
    assert Path(review_data["REVIEW_FILE"]).is_file()


def test_feature_language_can_be_locked_per_feature(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"), artifact_language="en")
    script = tmp_path / ".devora/scripts/bash/create-new-feature.sh"

    created = subprocess.run(
        [
            script,
            "--json",
            "--short-name",
            "localized-feature",
            "--language",
            "zh-CN",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(created.stdout)
    state = json.loads((tmp_path / ".devora/feature.json").read_text(encoding="utf-8"))

    assert data["ARTIFACT_LANGUAGE"] == "zh-CN"
    assert state["artifact_language"] == "zh-CN"


def test_plan_setup_backfills_pre_v03_feature_artifacts(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    scripts = tmp_path / ".devora/scripts/bash"
    subprocess.run(
        [scripts / "create-new-feature.sh", "--short-name", "legacy-feature"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    feature = tmp_path / "specs/001-legacy-feature"
    (feature / "intake.md").unlink()
    (feature / "summary.md").unlink()

    result = subprocess.run(
        [scripts / "setup-plan.sh", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)

    assert Path(data["INTAKE_FILE"]).is_file()
    assert Path(data["SUMMARY_FILE"]).is_file()
    assert Path(data["TEST_CASES_FILE"]).is_file()


def test_reinstall_preserves_artifact_language_when_omitted(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration, artifact_language="zh-CN")

    install(tmp_path, integration)

    options = json.loads(
        (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    )
    assert options["artifact_language"] == "zh-CN"


def test_manifest_tracks_installed_files(tmp_path: Path) -> None:
    install(tmp_path, get_integration("claude"))

    manifest = json.loads(
        (tmp_path / ".devora/integrations/claude.manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["schema_version"] == 1
    assert manifest["integration"] == "claude"
    assert ".claude/skills/devora-project-context/SKILL.md" in manifest["files"]


@pytest.mark.parametrize("integration_key", ["codex", "claude", "generic"])
def test_all_installed_commands_have_rendered_references(
    tmp_path: Path, integration_key: str
) -> None:
    integration = get_integration(integration_key)
    install(tmp_path, integration)

    for command in (
        "project-context",
        "constitution",
        "specify",
        "clarify",
        "plan",
        "tasks",
        "analyze",
        "resolve",
        "implement",
        "review",
    ):
        content = (tmp_path / integration.command_path(command)).read_text(
            encoding="utf-8"
        )
        assert "__DEVORA_COMMAND_" not in content


def test_task_template_tracks_implementation_and_validation(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))

    template = (tmp_path / ".devora/templates/tasks-template.md").read_text(
        encoding="utf-8"
    )
    assert "Implementation: NOT_STARTED" in template
    assert "Validation: PENDING" in template
    assert "every dependency is complete" in template
