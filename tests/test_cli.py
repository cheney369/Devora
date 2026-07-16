from typer.testing import CliRunner

from devora_cli.cli import app


runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "devora 0.3.0"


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
    assert "generic" in result.stdout
