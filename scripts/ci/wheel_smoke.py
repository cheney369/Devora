"""Install the built wheel in a clean environment and run a workflow smoke test."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path


def run(
    *arguments: str | Path, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(argument) for argument in arguments],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def main() -> int:
    repository = Path(__file__).resolve().parents[2]
    project = tomllib.loads((repository / "pyproject.toml").read_text(encoding="utf-8"))
    package_version = project["project"]["version"]
    expected_version = f"devora {package_version}"
    wheels = sorted((repository / "dist").glob(f"devora_cli-{package_version}-*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"Expected exactly one wheel in dist/, found {len(wheels)}")

    with tempfile.TemporaryDirectory(prefix="devora-wheel-smoke-") as temporary:
        root = Path(temporary)
        environment = root / "clean environment"
        venv.EnvBuilder(with_pip=True).create(environment)
        if sys.platform == "win32":
            python = environment / "Scripts" / "python.exe"
            devora = environment / "Scripts" / "devora.exe"
        else:
            python = environment / "bin" / "python"
            devora = environment / "bin" / "devora"

        run(python, "-m", "pip", "install", "--disable-pip-version-check", wheels[0])
        version = run(devora, "--version").stdout.strip()
        if version != expected_version:
            raise SystemExit(f"Unexpected installed version: {version}")

        workspace = root / "中文 demo workspace"
        run(
            devora,
            "init",
            workspace,
            "--integration",
            "opencode",
            "--role",
            "frontend",
        )
        command_root = workspace / ".opencode/commands"
        script_root = workspace / ".devora/scripts/python"
        template_root = workspace / ".devora/templates"
        expected_commands = {"design", "build", "review"}
        expected_scripts = {"common.py", "workflow.py", "context.py"}
        if (
            not all(
                (command_root / f"devora-{name}.md").is_file()
                for name in expected_commands
            )
            or not (command_root / "devora.md").is_file()
            or not all((script_root / name).is_file() for name in expected_scripts)
        ):
            raise SystemExit("Wheel installation omitted commands or Python scripts")
        if len(list(template_root.glob("*.md"))) != 6:
            raise SystemExit("Wheel installation omitted workflow templates")

        created = run(
            python,
            script_root / "workflow.py",
            "setup",
            "design",
            "--short-name",
            "wheel-smoke",
            "--json",
            cwd=workspace,
        )
        payload = json.loads(created.stdout)
        if not Path(payload["DESIGN_FILE"]).is_file():
            raise SystemExit("Installed workflow script did not create design.md")
        run(
            python,
            script_root / "workflow.py",
            "complete",
            "design",
            "--json",
            cwd=workspace,
        )
        run(
            python,
            script_root / "workflow.py",
            "setup",
            "build",
            "--json",
            cwd=workspace,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
