#!/usr/bin/env python3
"""Resolve Devora's role and lightweight customization sources."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from common import DevoraScriptError, find_devora_root, load_json, print_json


def markdown_files(path: Path) -> list[str]:
    if not path.is_dir():
        return []
    return [str(item) for item in sorted(path.glob("*.md")) if item.is_file()]


def skills(path: Path, namespace: str) -> list[dict[str, str]]:
    if not path.is_dir():
        return []
    resolved: list[dict[str, str]] = []
    for item in sorted(path.iterdir()):
        skill = item / "SKILL.md"
        if item.is_dir() and skill.is_file():
            resolved.append({"name": f"{namespace}:{item.name}", "path": str(skill)})
    return resolved


def stage_commands(root: Path, integration: object) -> dict[str, str]:
    if integration == "codex":
        return {
            stage: str(root / f".agents/skills/devora-{stage}/SKILL.md")
            for stage in ("design", "build", "review")
        }
    if integration == "claude":
        return {
            stage: str(root / f".claude/skills/devora-{stage}/SKILL.md")
            for stage in ("design", "build", "review")
        }
    if integration in {"opencode", "cursor"}:
        folder = ".opencode" if integration == "opencode" else ".cursor"
        return {
            stage: str(root / f"{folder}/commands/devora-{stage}.md")
            for stage in ("design", "build", "review")
        }
    return {
        stage: str(root / f".devora/commands/devora.{stage}.md")
        for stage in ("design", "build", "review")
    }


def user_home() -> Path:
    """Resolve an explicitly configured home consistently across platforms."""
    configured_home = os.environ.get("HOME")
    return Path(configured_home) if configured_home else Path.home()


def resolve(root: Path) -> dict[str, object]:
    configured = load_json(root / ".devora/init-options.json", label="init options")
    user_config = user_home() / ".config" / "devora"
    company = user_config / "company"
    personal = user_config / "personal"
    project = root / ".devora" / "custom"
    role = configured.get("role", "full-stack")
    return {
        "role": role,
        "role_file": str(root / ".devora" / "roles" / f"{role}.md"),
        "stage_commands": stage_commands(root, configured.get("integration")),
        "company_rules": markdown_files(company / "rules"),
        "project_rules": markdown_files(project / "rules"),
        "personal_preferences": (
            str(personal / "preferences.md")
            if (personal / "preferences.md").is_file()
            else None
        ),
        "preferences_template": str(root / ".devora" / "templates" / "preferences.md"),
        "personal_rules": markdown_files(personal / "rules"),
        "skills": [
            *skills(company / "skills", "company"),
            *skills(project / "skills", "project"),
            *skills(personal / "skills", "personal"),
        ],
        "precedence": ["core", "company", "project", "personal"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv or sys.argv[1:])
    try:
        result = resolve(find_devora_root())
        if args.json:
            print_json(result)
        else:
            print(f"Role: {result['role']}")
        return 0
    except (DevoraScriptError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
