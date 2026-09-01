"""Install a built distribution and run a clean v2 workflow smoke test."""

from __future__ import annotations

import argparse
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
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--artifact",
        choices=("wheel", "sdist"),
        default="wheel",
        help="Built distribution to install and exercise.",
    )
    options = parser.parse_args()
    repository = Path(__file__).resolve().parents[2]
    project = tomllib.loads((repository / "pyproject.toml").read_text(encoding="utf-8"))
    package_version = project["project"]["version"]
    expected_version = f"devora {package_version}"
    pattern = (
        f"devora_cli-{package_version}-*.whl"
        if options.artifact == "wheel"
        else f"devora_cli-{package_version}.tar.gz"
    )
    artifacts = sorted((repository / "dist").glob(pattern))
    if len(artifacts) != 1:
        raise SystemExit(
            f"Expected exactly one {options.artifact} in dist/, found {len(artifacts)}"
        )

    with tempfile.TemporaryDirectory(
        prefix=f"devora-{options.artifact}-smoke-"
    ) as temporary:
        root = Path(temporary)
        environment = root / "clean environment"
        venv.EnvBuilder(with_pip=True).create(environment)
        if sys.platform == "win32":
            python = environment / "Scripts" / "python.exe"
            devora = environment / "Scripts" / "devora.exe"
        else:
            python = environment / "bin" / "python"
            devora = environment / "bin" / "devora"

        run(
            python,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            artifacts[0],
        )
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
        )
        command_root = workspace / ".opencode/commands"
        context_root = workspace / ".devora/context"
        expected_commands = {"design", "build", "review"}
        if (
            not all(
                (command_root / f"devora-{name}.md").is_file()
                for name in expected_commands
            )
            or not (command_root / "devora.md").is_file()
        ):
            raise SystemExit("Wheel installation omitted coding-agent commands")
        if len(list(context_root.glob("*.md"))) != 6:
            raise SystemExit("Wheel installation omitted project context files")
        if (workspace / ".devora/scripts").exists():
            raise SystemExit(
                "Wheel installation copied unexpected project-local scripts"
            )
        diagnosed = json.loads(run(devora, "doctor", workspace, "--json").stdout)
        if diagnosed["profile"] != "standard" or diagnosed["status"] != "attention":
            raise SystemExit("Installed CLI did not diagnose a fresh project")

        payment_path = workspace / "services/payments/refund.py"
        payment_path.parent.mkdir(parents=True)
        payment_path.write_text("def refund(): ...\n", encoding="utf-8")
        quality_scan = run(devora, "quality", "scan", workspace, "--json")
        if not json.loads(quality_scan.stdout)["has_baseline"]:
            raise SystemExit("Installed CLI did not persist the quality baseline")
        scanned = run(devora, "govern", "scan", workspace, "--json")
        scan_payload = json.loads(scanned.stdout)
        if not scan_payload["risk_hints"]:
            raise SystemExit("Installed CLI did not surface Governance risk hints")
        if not scan_payload["knowledge_sources"]["risks"]:
            raise SystemExit("Installed CLI did not route risk source candidates")
        if not any(
            candidate["path"] == "services/payments"
            for candidate in scan_payload["module_candidates"]
        ):
            raise SystemExit("Installed CLI did not surface module candidates")
        governed = run(
            devora,
            "govern",
            "start",
            "wheel-scope",
            workspace,
            "--json",
        )
        if json.loads(governed.stdout)["scope"]["name"] != "wheel-scope":
            raise SystemExit("Installed CLI did not persist Governance state")
        run(
            devora,
            "govern",
            "observe",
            "wheel-scope",
            "refund-path",
            "--category",
            "business_risk",
            "--statement",
            "The project contains a refund path.",
            "--evidence",
            "services/payments/refund.py",
            "--target",
            "risks",
            "--risk-level",
            "L3",
            "--validation",
            "wheel-risk",
            workspace,
            "--json",
        )
        run(
            devora,
            "govern",
            "conclude",
            "wheel-scope",
            "refund-path",
            "--outcome",
            "fact",
            "--conclusion",
            "Refund behavior requires business risk controls.",
            workspace,
            "--json",
        )
        run(
            devora,
            "govern",
            "control",
            "wheel-scope",
            "wheel-control",
            "--finding",
            "refund-path",
            "--kind",
            "approve",
            "--statement",
            "A reviewed control is required before refund release.",
            workspace,
            "--json",
        )
        completed_governance = run(
            devora,
            "govern",
            "complete",
            "wheel-scope",
            workspace,
            "--json",
        )
        if json.loads(completed_governance.stdout)["scope"]["readiness"] != "ready":
            raise SystemExit("Installed CLI did not calculate Governance readiness")
        if "refund-path" not in (context_root / "risks.md").read_text(encoding="utf-8"):
            raise SystemExit("Installed CLI did not write confirmed project context")
        rules_path = context_root / "rules.md"
        rules_path.write_text(
            rules_path.read_text(encoding="utf-8") + "\nHuman-owned wheel note.\n",
            encoding="utf-8",
        )
        policy = json.loads(
            run(
                devora,
                "govern",
                "policy",
                "wheel-approval",
                "--statement",
                "Checkout changes require a recorded approval.",
                "--enforcement",
                "mandatory",
                "--scope",
                "module:checkout",
                "--validation",
                "wheel-policy",
                "--risk-level",
                "L3",
                "--no-exceptions",
                workspace,
                "--json",
            ).stdout
        )
        if policy[
            "revision"
        ] is not None or "Human-owned wheel note." not in rules_path.read_text(
            encoding="utf-8"
        ):
            raise SystemExit("Installed CLI did not preserve human policy context")
        drift = json.loads(run(devora, "govern", "drift", workspace, "--json").stdout)
        if drift["status"] != "clean":
            raise SystemExit(
                "Installed CLI reported drift before project evidence changed"
            )
        skill_source = root / "reviewed-skill"
        skill_source.mkdir()
        (skill_source / "SKILL.md").write_text(
            "---\n"
            "name: wheel-check\n"
            "description: Verify the installed Devora wheel workflow.\n"
            "---\n\n"
            "# Wheel Check\n\nRun the project checks and report evidence.\n",
            encoding="utf-8",
        )
        installed_skill = run(
            devora,
            "skill",
            "install",
            skill_source,
            workspace,
            "--source",
            "wheel-smoke",
            "--revision",
            package_version,
            "--json",
        )
        if json.loads(installed_skill.stdout)["status"] != "active":
            raise SystemExit("Installed CLI did not activate a reviewed Skill")

        created_skill = run(
            devora,
            "skill",
            "create",
            "generated-check",
            "--description",
            "Validate generated Skill lifecycle behavior.",
            "--instructions",
            "Run the declared scenario and retain exact evidence.",
            workspace,
            "--json",
        )
        if json.loads(created_skill.stdout)["status"] != "unvalidated":
            raise SystemExit("Installed CLI did not create a project Skill")
        pending_skill = run(
            devora,
            "skill",
            "validate",
            "generated-check",
            workspace,
            "--scenario",
            "wheel-scenario=Exercise the generated Skill lifecycle.",
            "--json",
        )
        if json.loads(pending_skill.stdout)["status"] != "pending_validation":
            raise SystemExit(
                "Installed CLI activated a Skill before scenario validation"
            )
        active_skill = run(
            devora,
            "skill",
            "scenario",
            "generated-check",
            "wheel-scenario",
            "--result",
            "passed",
            "--evidence",
            "Wheel scenario passed.",
            workspace,
            "--json",
        )
        if json.loads(active_skill.stdout)["status"] != "active":
            raise SystemExit(
                "Installed CLI did not activate a scenario-validated Skill"
            )
        freshness = json.loads(
            run(devora, "govern", "coverage", workspace, "--json").stdout
        )
        if freshness["status"] != "ready":
            raise SystemExit("Installed CLI did not report current M6 coverage")

        requirement_path = workspace / "requirements/wheel-smoke.md"
        requirement_path.parent.mkdir(parents=True)
        requirement_path.write_text(
            "The controlled refund endpoint returns a controlled result.\n",
            encoding="utf-8",
        )
        created = run(
            devora,
            "change",
            "start",
            "wheel-smoke",
            workspace,
            "--module",
            "checkout",
            "--scope",
            "wheel-scope",
            "--skill",
            "wheel-check",
            "--allow",
            "services/payments",
            "--type",
            "api",
            "--json",
        )
        payload = json.loads(created.stdout)
        change_file = Path(payload["CHANGE_FILE"])
        expected_change = workspace / ".devora/changes/checkout/wheel-smoke/change.md"
        if (
            not change_file.is_file()
            or {item.name for item in change_file.parent.iterdir()}
            != {"change.md", "tasks.md", "evidence"}
            or change_file.resolve() != expected_change.resolve()
        ):
            raise SystemExit("Installed CLI did not create a module-scoped Change")
        run(
            devora,
            "change",
            "source",
            "record",
            "wheel-prd",
            "--kind",
            "file",
            "--location",
            "requirements/wheel-smoke.md",
            "--status",
            "read",
            "--summary",
            "The fixture requires a controlled refund result.",
            workspace,
            "--json",
        )
        requirement = json.loads(
            run(
                devora,
                "change",
                "requirement",
                "confirm",
                "--summary",
                "Return the controlled refund result.",
                "--acceptance",
                "The refund function returns controlled.",
                "--actor",
                "wheel-smoke-owner",
                workspace,
                "--json",
            ).stdout
        )
        if not requirement["requirements"]["ready"]:
            raise SystemExit("Installed CLI did not confirm requirement sources")
        run(
            devora,
            "change",
            "setup",
            "design",
            workspace,
            "--json",
        )
        run(
            devora,
            "change",
            "complete",
            "design",
            workspace,
            "--json",
        )
        run(
            devora,
            "change",
            "setup",
            "build",
            workspace,
            "--json",
        )
        if not (change_file.parent / "tasks.md").is_file():
            raise SystemExit("Tracked Build did not add tasks.md on demand")
        payment_path.write_text("def refund(): return 'controlled'\n", encoding="utf-8")
        audited = run(devora, "change", "audit", workspace, "--json")
        if json.loads(audited.stdout)["scope_audit"]["status"] != "clean":
            raise SystemExit("Installed CLI did not audit authorized Change scope")
        for check_id, check in payload["active_change"]["validation_matrix"].items():
            arguments = [
                devora,
                "change",
                "validate",
                check_id,
                "--result",
                "passed",
                "--execution",
                check["execution"],
                "--target",
                "services/payments/refund.py",
                "--evidence",
                f"{check_id} passed in the wheel smoke fixture.",
            ]
            if check["execution"] == "external":
                arguments.extend(("--provider", "wheel-smoke-provider"))
            arguments.extend((workspace, "--json"))
            validated = run(*arguments)
        if json.loads(validated.stdout)["quality"]["status"] != "passed":
            raise SystemExit("Installed CLI did not persist validation evidence")
        run(devora, "change", "complete", "build", workspace, "--json")
        gated = json.loads(run(devora, "quality", "gate", workspace, "--json").stdout)
        if gated["release_gate"]["decision"] != "awaiting_approval":
            raise SystemExit("Installed CLI did not enforce the release approval gate")
        if not Path(gated["release_markdown"]).is_file():
            raise SystemExit("Installed CLI did not export release-readiness evidence")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
