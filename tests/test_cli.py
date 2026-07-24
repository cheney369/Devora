from typer.testing import CliRunner

from devora_cli.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "devora 0.4.0"


def test_init_accepts_artifact_language(tmp_path) -> None:
    result = runner.invoke(
        app,
        ["init", str(tmp_path), "--integration", "codex", "--language", "zh-CN"],
    )

    assert result.exit_code == 0
    options = (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    assert '"artifact_language": "zh-CN"' in options


def test_init_rejects_unknown_artifact_language(tmp_path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path), "--language", "fr"])

    assert result.exit_code == 1
    assert "Unsupported artifact language" in result.stdout


def test_lists_integrations() -> None:
    result = runner.invoke(app, ["integrations"])

    assert result.exit_code == 0
    assert "codex" in result.stdout
    assert "claude" in result.stdout
    assert "opencode" in result.stdout
    assert "cursor" in result.stdout
    assert "generic" in result.stdout


def test_init_defaults_to_python_scripts(tmp_path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path), "--integration", "cursor"])

    assert result.exit_code == 0
    options = (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    assert '"script_type": "py"' in options
    command = (tmp_path / ".cursor/commands/devora-plan.md").read_text(encoding="utf-8")
    assert "python .devora/scripts/python/setup_plan.py --json" in command


def test_integration_use_upgrade_and_uninstall(tmp_path) -> None:
    initialized = runner.invoke(app, ["init", str(tmp_path), "--integration", "codex"])
    assert initialized.exit_code == 0

    switched = runner.invoke(app, ["integration", "use", "opencode", str(tmp_path)])
    assert switched.exit_code == 0
    assert (tmp_path / ".opencode/commands/devora-plan.md").is_file()
    assert not (tmp_path / ".agents/skills/devora-plan/SKILL.md").exists()

    upgraded = runner.invoke(app, ["integration", "upgrade", str(tmp_path)])
    assert upgraded.exit_code == 0

    removed = runner.invoke(
        app, ["integration", "uninstall", "opencode", str(tmp_path)]
    )
    assert removed.exit_code == 0
    assert not (tmp_path / ".opencode/commands/devora-specify.md").exists()
