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
        run(devora, "init", workspace, "--integration", "opencode")
        command_root = workspace / ".opencode/commands"
        script_root = workspace / ".devora/scripts/python"
        template_root = workspace / ".devora/templates"
        expected_commands = {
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
        }
        expected_scripts = {
            "common.py",
            "create_new_feature.py",
            "check_prerequisites.py",
            "setup_plan.py",
            "setup_tasks.py",
            "setup_review.py",
        }
        if not all(
            (command_root / f"devora-{name}.md").is_file() for name in expected_commands
        ) or not all((script_root / name).is_file() for name in expected_scripts):
            raise SystemExit("Wheel installation omitted commands or Python scripts")
        if len(list(template_root.glob("*-template.md"))) < 10:
            raise SystemExit("Wheel installation omitted workflow templates")

        created = run(
            python,
            script_root / "create_new_feature.py",
            "--json",
            "--short-name",
            "wheel-smoke",
            cwd=workspace,
        )
        payload = json.loads(created.stdout)
        if not Path(payload["SPEC_FILE"]).is_file():
            raise SystemExit("Installed workflow script did not create spec.md")
        run(python, script_root / "setup_plan.py", "--json", cwd=workspace)
        run(python, script_root / "setup_tasks.py", "--json", cwd=workspace)
        analysis = Path(payload["FEATURE_DIR"]) / "analysis.md"
        analysis.write_text("# Analysis\n\n**Result**: READY\n", encoding="utf-8")
        run(
            python,
            script_root / "check_prerequisites.py",
            "--json",
            "--require-plan",
            "--require-tasks",
            "--require-analysis",
            "--require-test-cases",
            cwd=workspace,
        )
        run(python, script_root / "setup_review.py", "--json", cwd=workspace)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
