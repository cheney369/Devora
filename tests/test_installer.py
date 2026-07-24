from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from devora_cli.installer import (
    _quote_yaml,
    _render_command,
    _strip_frontmatter,
    install,
    uninstall,
)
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
    assert "python .devora/scripts/python/create_new_feature.py" in content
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
    assert get_integration("opencode").invocation("analyze") == "/devora-analyze"
    assert get_integration("cursor").invocation("analyze") == "/devora-analyze"
    assert get_integration("generic").invocation("analyze") == "/devora.analyze"


def test_opencode_and_cursor_install_native_commands(tmp_path: Path) -> None:
    opencode_root = tmp_path / "opencode"
    cursor_root = tmp_path / "cursor"
    install(opencode_root, get_integration("opencode"))
    install(cursor_root, get_integration("cursor"))

    opencode = opencode_root / ".opencode/commands/devora-specify.md"
    cursor = cursor_root / ".cursor/commands/devora-specify.md"
    assert opencode.read_text(encoding="utf-8").startswith("---\n")
    assert "description:" in opencode.read_text(encoding="utf-8")
    assert not cursor.read_text(encoding="utf-8").startswith("---\n")
    assert "$ARGUMENTS" in cursor.read_text(encoding="utf-8")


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
    assert result.written == (
        Path(".devora/integrations/core.manifest.json"),
        Path(".devora/integrations/codex.manifest.json"),
    )


def test_modified_managed_file_is_preserved_unless_force_is_explicit(
    tmp_path: Path,
) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    skill = tmp_path / ".agents/skills/devora-plan/SKILL.md"
    skill.write_text("customized\n", encoding="utf-8")

    result = install(tmp_path, integration)
    assert skill.read_text(encoding="utf-8") == "customized\n"
    assert skill.relative_to(tmp_path) in result.preserved

    install(tmp_path, integration, force=True)
    assert "customized" not in skill.read_text(encoding="utf-8")


def test_constitution_is_never_overwritten(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    constitution = tmp_path / ".devora/memory/constitution.md"
    constitution.write_text("# My Rules\n", encoding="utf-8")

    install(tmp_path, integration, force=True)

    assert constitution.read_text(encoding="utf-8") == "# My Rules\n"


@pytest.mark.skipif(os.name == "nt", reason="Bash compatibility test")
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


def test_python_feature_scripts_create_the_artifact_chain(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    scripts = tmp_path / ".devora/scripts/python"

    created = subprocess.run(
        [
            sys.executable,
            scripts / "create_new_feature.py",
            "--json",
            "--short-name",
            "跨平台-feature",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert created.returncode == 1
    assert "lowercase kebab-case" in created.stderr

    created = subprocess.run(
        [
            sys.executable,
            scripts / "create_new_feature.py",
            "--json",
            "--short-name",
            "cross-platform",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    created_data = json.loads(created.stdout)
    assert Path(created_data["SPEC_FILE"]).is_file()

    plan = subprocess.run(
        [sys.executable, scripts / "setup_plan.py", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    plan_data = json.loads(plan.stdout)
    assert Path(plan_data["TEST_CASES_FILE"]).is_file()

    tasks = subprocess.run(
        [sys.executable, scripts / "setup_tasks.py", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert Path(json.loads(tasks.stdout)["TASKS_FILE"]).is_file()

    analysis = Path(created_data["FEATURE_DIR"]) / "analysis.md"
    analysis.write_text("# Analysis\n\n**Result**: READY\n", encoding="utf-8")
    review = subprocess.run(
        [sys.executable, scripts / "setup_review.py", "--json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert Path(json.loads(review.stdout)["REVIEW_FILE"]).is_file()


@pytest.mark.skipif(os.name == "nt", reason="Bash compatibility test")
def test_python_and_bash_feature_outputs_remain_compatible(tmp_path: Path) -> None:
    results: dict[str, dict[str, str]] = {}
    for backend in ("py", "sh"):
        root = tmp_path / f"workspace {backend}"
        install(root, get_integration("generic"), script_type=backend)
        if backend == "py":
            command = [
                sys.executable,
                root / ".devora/scripts/python/create_new_feature.py",
            ]
        else:
            command = [root / ".devora/scripts/bash/create-new-feature.sh"]
        completed = subprocess.run(
            [*command, "--json", "--short-name", "parity-check"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        results[backend] = json.loads(completed.stdout)

    assert results["py"].keys() == results["sh"].keys()
    for key in ("SPEC_FILE", "INTAKE_FILE", "SUMMARY_FILE"):
        assert Path(results["py"][key]).name == Path(results["sh"][key]).name
    assert results["py"]["ARTIFACT_LANGUAGE"] == results["sh"]["ARTIFACT_LANGUAGE"]


@pytest.mark.skipif(os.name == "nt", reason="Bash compatibility test")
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


@pytest.mark.skipif(os.name == "nt", reason="Bash compatibility test")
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
    assert manifest["schema_version"] == 2
    assert manifest["owner"] == "claude"
    assert manifest["integration"] == "claude"
    assert ".claude/skills/devora-project-context/SKILL.md" in manifest["files"]
    assert ".devora/templates/spec-template.md" not in manifest["files"]

    core = json.loads(
        (tmp_path / ".devora/integrations/core.manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert core["owner"] == "core"
    assert ".devora/templates/spec-template.md" in core["files"]
    assert ".devora/scripts/python/create_new_feature.py" in core["files"]


@pytest.mark.parametrize(
    "integration_key", ["codex", "claude", "opencode", "cursor", "generic"]
)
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
        assert "__DEVORA_SCRIPT_" not in content


def test_task_template_tracks_implementation_and_validation(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))

    template = (tmp_path / ".devora/templates/tasks-template.md").read_text(
        encoding="utf-8"
    )
    assert "Implementation: NOT_STARTED" in template
    assert "Validation: PENDING" in template
    assert "every dependency is complete" in template


def test_switching_integration_removes_old_commands_and_keeps_artifacts(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    user_artifact = tmp_path / "specs/001-existing/spec.md"
    user_artifact.parent.mkdir(parents=True)
    user_artifact.write_text("# Existing\n", encoding="utf-8")

    result = install(tmp_path, get_integration("cursor"))

    assert not (tmp_path / ".agents/skills/devora-specify/SKILL.md").exists()
    assert (tmp_path / ".cursor/commands/devora-specify.md").is_file()
    assert user_artifact.read_text(encoding="utf-8") == "# Existing\n"
    assert result.integration == "cursor"
    assert result.removed


def test_uninstall_preserves_modified_integration_files(tmp_path: Path) -> None:
    integration = get_integration("opencode")
    install(tmp_path, integration)
    customized = tmp_path / integration.command_path("plan")
    customized.write_text("# My customized plan\n", encoding="utf-8")

    result = uninstall(tmp_path, integration)

    assert customized.is_file()
    assert customized.relative_to(tmp_path) in result.preserved
    assert not (tmp_path / integration.command_path("specify")).exists()
    options = json.loads(
        (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    )
    assert options["integration"] is None


def test_legacy_combined_manifest_can_be_uninstalled_then_reinitialized(
    tmp_path: Path,
) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    core_path = tmp_path / ".devora/integrations/core.manifest.json"
    integration_path = tmp_path / ".devora/integrations/codex.manifest.json"
    core = json.loads(core_path.read_text(encoding="utf-8"))
    commands = json.loads(integration_path.read_text(encoding="utf-8"))
    legacy = {
        "schema_version": 1,
        "devora_version": "0.3.0",
        "integration": "codex",
        "files": {**core["files"], **commands["files"]},
    }
    core_path.unlink()
    integration_path.write_text(json.dumps(legacy), encoding="utf-8")

    uninstall(tmp_path, integration)

    assert core_path.is_file()
    result = install(tmp_path, get_integration("cursor"))
    assert result.integration == "cursor"
    assert (tmp_path / ".cursor/commands/devora-specify.md").is_file()


def test_upgrade_removes_stale_unmodified_files_and_preserves_modified_ones(
    tmp_path: Path,
) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    manifest_path = tmp_path / ".devora/integrations/codex.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    removable = tmp_path / ".agents/skills/devora-old/SKILL.md"
    removable.parent.mkdir(parents=True)
    removable.write_text("old\n", encoding="utf-8")
    preserved = tmp_path / ".agents/skills/devora-custom/SKILL.md"
    preserved.parent.mkdir(parents=True)
    preserved.write_text("original\n", encoding="utf-8")
    manifest["files"][removable.relative_to(tmp_path).as_posix()] = hashlib.sha256(
        removable.read_bytes()
    ).hexdigest()
    manifest["files"][preserved.relative_to(tmp_path).as_posix()] = hashlib.sha256(
        preserved.read_bytes()
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    preserved.write_text("user change\n", encoding="utf-8")

    result = install(tmp_path, integration)

    assert not removable.exists()
    assert preserved.read_text(encoding="utf-8") == "user change\n"
    assert removable.relative_to(tmp_path) in result.removed
    assert preserved.relative_to(tmp_path) in result.preserved


def test_unsafe_or_corrupt_manifest_fails_cleanly(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    manifest_path = tmp_path / ".devora/integrations/core.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["../outside"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="Unsafe manifest path"):
        install(tmp_path, get_integration("generic"))


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink creation needs privileges")
def test_install_rejects_symlinked_managed_directory(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".devora").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="escapes project root|symlinked"):
        install(tmp_path, get_integration("generic"))


def test_corrupt_feature_state_fails_cleanly(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    (tmp_path / ".devora/feature.json").write_text("{broken", encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            tmp_path / ".devora/scripts/python/check_prerequisites.py",
            "--json",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 1
    assert "invalid active feature state" in completed.stderr


def test_frontmatter_delimiters_and_yaml_quoting_are_robust(tmp_path: Path) -> None:
    source = tmp_path / "example.md"
    source.write_text(
        '---\ndescription: "left --- right 中文"\n---\n\nBody $ARGUMENTS\n',
        encoding="utf-8",
    )
    metadata, body = _strip_frontmatter(
        source.read_text(encoding="utf-8"), source=source
    )
    rendered = _render_command(source, get_integration("opencode"), "py")

    assert metadata["description"] == "left --- right 中文"
    assert body == "Body $ARGUMENTS\n"
    assert 'description: "left --- right 中文"' in rendered
    assert json.loads(_quote_yaml('line 1\n"line 2"\t')) == 'line 1\n"line 2"\t'

    source.write_text("---\ndescription: broken\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unclosed YAML frontmatter"):
        _strip_frontmatter(source.read_text(encoding="utf-8"), source=source)
