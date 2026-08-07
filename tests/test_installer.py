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


def run(*args: str | Path, cwd: Path, env: dict[str, str] | None = None) -> dict:
    completed = subprocess.run(
        [str(arg) for arg in args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_codex_install_creates_v1_skills_and_role(tmp_path: Path) -> None:
    result = install(tmp_path, get_integration("codex"), role="frontend")

    assert result.role == "frontend"
    assert (tmp_path / ".agents/skills/devora/SKILL.md").is_file()
    assert (tmp_path / ".agents/skills/devora-design/SKILL.md").is_file()
    assert (tmp_path / ".agents/skills/devora-build/SKILL.md").is_file()
    assert (tmp_path / ".agents/skills/devora-review/SKILL.md").is_file()
    assert not (tmp_path / ".agents/skills/devora-specify").exists()
    assert (tmp_path / ".devora/roles/frontend.md").is_file()
    assert (tmp_path / ".devora/custom/rules/.gitkeep").is_file()
    options = json.loads(
        (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    )
    assert options["version"] == 4
    assert options["role"] == "frontend"
    assert options["change_directory"] == ".devora/changes"

    skill = (tmp_path / ".agents/skills/devora/SKILL.md").read_text(encoding="utf-8")
    assert 'name: "devora"' in skill
    assert "$devora-design" in skill
    assert "__DEVORA_" not in skill


@pytest.mark.parametrize(
    "integration_key,root_command",
    [
        ("codex", ".agents/skills/devora/SKILL.md"),
        ("claude", ".claude/skills/devora/SKILL.md"),
        ("opencode", ".opencode/commands/devora.md"),
        ("cursor", ".cursor/commands/devora.md"),
        ("generic", ".devora/commands/devora.md"),
    ],
)
def test_all_integrations_install_four_commands(
    tmp_path: Path, integration_key: str, root_command: str
) -> None:
    root = tmp_path / integration_key
    integration = get_integration(integration_key)
    install(root, integration, role="backend")

    assert (root / root_command).is_file()
    for command in ("design", "build", "review"):
        content = (root / integration.command_path(command)).read_text(encoding="utf-8")
        assert "__DEVORA_" not in content


def test_invocation_styles_include_root_command() -> None:
    assert get_integration("codex").invocation("run") == "$devora"
    assert get_integration("claude").invocation("run") == "/devora"
    assert get_integration("generic").invocation("run") == "/devora"
    assert get_integration("generic").invocation("design") == "/devora.design"


def test_workflow_creates_readable_change_and_advances_stages(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"), role="backend")
    script = tmp_path / ".devora/scripts/python/workflow.py"

    assert run(sys.executable, script, "status", "--json", cwd=tmp_path) == {
        "next_stage": "design"
    }
    created = run(
        sys.executable,
        script,
        "setup",
        "design",
        "--short-name",
        "order-cancel",
        "--json",
        cwd=tmp_path,
    )
    change = tmp_path / ".devora/changes/order-cancel"
    assert created["role"] == "backend"
    assert change.is_dir()
    assert {item.name for item in change.iterdir()} == {
        "design.md",
        "tasks.md",
        "summary.md",
    }

    completed = run(
        sys.executable, script, "complete", "design", "--json", cwd=tmp_path
    )
    assert completed["next_stage"] == "build"
    build = run(sys.executable, script, "setup", "build", "--json", cwd=tmp_path)
    assert Path(build["HANDOFF_DIR"]).is_dir()
    assert (change / "handoff/manifest.json").is_file()
    run(sys.executable, script, "complete", "build", "--json", cwd=tmp_path)
    review = run(sys.executable, script, "setup", "review", "--json", cwd=tmp_path)
    assert Path(review["REVIEW_FILE"]).is_file()
    awaiting = run(
        sys.executable,
        script,
        "complete",
        "review",
        "--result",
        "awaiting_human",
        "--json",
        cwd=tmp_path,
    )
    assert awaiting["next_stage"] == "review"
    approved = run(
        sys.executable,
        script,
        "complete",
        "review",
        "--result",
        "approved",
        "--json",
        cwd=tmp_path,
    )
    assert approved["next_stage"] == "complete"
    next_change = run(
        sys.executable,
        script,
        "setup",
        "design",
        "--short-name",
        "refund-order",
        "--json",
        cwd=tmp_path,
    )
    assert Path(next_change["CHANGE_DIR"]).name == "refund-order"
    assert change.is_dir()


def test_workflow_rejects_invalid_names_and_out_of_order_stages(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    script = tmp_path / ".devora/scripts/python/workflow.py"
    invalid = subprocess.run(
        [sys.executable, script, "setup", "design", "--short-name", "Bad Name"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert invalid.returncode == 1
    assert "lowercase kebab-case" in invalid.stderr

    run(
        sys.executable,
        script,
        "setup",
        "design",
        "--short-name",
        "safe-change",
        "--json",
        cwd=tmp_path,
    )
    blocked = subprocess.run(
        [sys.executable, script, "setup", "build"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked.returncode == 1
    assert "Design must be complete" in blocked.stderr


def test_context_resolves_flat_rules_preferences_and_namespaced_skills(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    home = tmp_path / "home"
    install(root, get_integration("generic"), role="full-stack")
    project_rule = root / ".devora/custom/rules/project.md"
    project_rule.write_text("# Project\n", encoding="utf-8")
    project_skill = root / ".devora/custom/skills/release/SKILL.md"
    project_skill.parent.mkdir(parents=True)
    project_skill.write_text(
        "---\nname: release\ndescription: Release safely.\n---\n", encoding="utf-8"
    )
    personal = home / ".config/devora/personal"
    (personal / "rules").mkdir(parents=True)
    (personal / "preferences.md").write_text("# Preferences\n", encoding="utf-8")
    (personal / "rules/style.md").write_text("# Style\n", encoding="utf-8")
    company = home / ".config/devora/company/rules"
    company.mkdir(parents=True)
    (company / "security.md").write_text("# Security\n", encoding="utf-8")

    env = {**os.environ, "HOME": str(home)}
    payload = run(
        sys.executable,
        root / ".devora/scripts/python/context.py",
        "--json",
        cwd=root,
        env=env,
    )
    assert payload["role"] == "full-stack"
    assert payload["stage_commands"]["design"] == str(
        root / ".devora/commands/devora.design.md"
    )
    assert payload["precedence"] == ["core", "company", "project", "personal"]
    assert payload["company_rules"] == [str(company / "security.md")]
    assert payload["project_rules"] == [str(project_rule)]
    assert payload["personal_preferences"] == str(personal / "preferences.md")
    assert payload["preferences_template"] == str(
        root / ".devora/templates/preferences.md"
    )
    assert payload["personal_rules"] == [str(personal / "rules/style.md")]
    assert payload["skills"] == [
        {"name": "project:release", "path": str(project_skill)}
    ]


@pytest.mark.skipif(os.name == "nt", reason="Bash wrapper test")
def test_bash_backend_wraps_python_workflow(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"), script_type="sh")
    payload = run(
        tmp_path / ".devora/scripts/bash/workflow.sh",
        "setup",
        "design",
        "--short-name",
        "bash-flow",
        "--json",
        cwd=tmp_path,
    )
    assert Path(payload["CHANGE_DIR"]).name == "bash-flow"


def test_rerun_is_idempotent_and_modified_files_are_preserved(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    result = install(tmp_path, integration)
    assert result.unchanged

    skill = tmp_path / integration.command_path("design")
    skill.write_text("customized\n", encoding="utf-8")
    result = install(tmp_path, integration)
    assert skill.relative_to(tmp_path) in result.preserved
    assert skill.read_text(encoding="utf-8") == "customized\n"
    install(tmp_path, integration, force=True)
    assert "customized" not in skill.read_text(encoding="utf-8")


def test_switching_and_uninstalling_integrations(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"), role="frontend")
    result = install(tmp_path, get_integration("cursor"))
    assert result.role == "frontend"
    assert not (tmp_path / ".agents/skills/devora/SKILL.md").exists()
    assert (tmp_path / ".cursor/commands/devora.md").is_file()

    removed = uninstall(tmp_path, get_integration("cursor"))
    assert removed.removed
    assert not (tmp_path / ".cursor/commands/devora.md").exists()


def test_manifest_rejects_unsafe_paths(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    path = tmp_path / ".devora/integrations/core.manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"]["../outside"] = "0" * 64
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe manifest path"):
        install(tmp_path, get_integration("generic"))


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_install_rejects_symlinked_managed_directory(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".devora").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes project root|symlinked"):
        install(tmp_path, get_integration("generic"))


def test_frontmatter_and_yaml_rendering_are_robust(tmp_path: Path) -> None:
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


def test_manifest_tracks_v1_core_files(tmp_path: Path) -> None:
    install(tmp_path, get_integration("claude"))
    core = json.loads(
        (tmp_path / ".devora/integrations/core.manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert core["owner"] == "core"
    assert ".devora/templates/design.md" in core["files"]
    assert ".devora/scripts/python/workflow.py" in core["files"]
    assert ".devora/roles/backend.md" in core["files"]
    assert hashlib.sha256(b"").hexdigest() == core["files"][".devora/changes/.gitkeep"]
