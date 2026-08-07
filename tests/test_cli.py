import json

from typer.testing import CliRunner

from devora_cli.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "devora 1.0.0"


def test_init_accepts_role_and_language(tmp_path) -> None:
    result = runner.invoke(
        app,
        [
            "init",
            str(tmp_path),
            "--integration",
            "codex",
            "--language",
            "zh-CN",
            "--role",
            "frontend",
        ],
    )
    assert result.exit_code == 0
    options = json.loads(
        (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    )
    assert options["artifact_language"] == "zh-CN"
    assert options["role"] == "frontend"
    assert "$devora" in result.stdout


def test_init_rejects_unknown_role(tmp_path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path), "--role", "qa"])
    assert result.exit_code == 1
    assert "Unsupported role" in result.stdout


def test_role_commands(tmp_path) -> None:
    initialized = runner.invoke(app, ["init", str(tmp_path), "--role", "backend"])
    assert initialized.exit_code == 0
    current = runner.invoke(app, ["role", "current", str(tmp_path)])
    assert current.stdout.strip() == "backend"
    changed = runner.invoke(app, ["role", "use", "frontend", str(tmp_path)])
    assert changed.exit_code == 0
    assert "frontend" in changed.stdout


def test_lists_integrations_and_roles() -> None:
    integrations = runner.invoke(app, ["integrations"])
    roles = runner.invoke(app, ["role", "list"])
    assert integrations.exit_code == 0
    assert all(name in integrations.stdout for name in ("codex", "claude", "cursor"))
    assert roles.exit_code == 0
    assert all(name in roles.stdout for name in ("frontend", "backend", "full-stack"))


def test_integration_lifecycle_preserves_role(tmp_path) -> None:
    assert (
        runner.invoke(
            app,
            ["init", str(tmp_path), "--integration", "codex", "--role", "frontend"],
        ).exit_code
        == 0
    )
    switched = runner.invoke(app, ["integration", "use", "opencode", str(tmp_path)])
    assert switched.exit_code == 0
    options = json.loads(
        (tmp_path / ".devora/init-options.json").read_text(encoding="utf-8")
    )
    assert options["role"] == "frontend"
    assert (tmp_path / ".opencode/commands/devora.md").is_file()
    upgraded = runner.invoke(app, ["integration", "upgrade", str(tmp_path)])
    assert upgraded.exit_code == 0
