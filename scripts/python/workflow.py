#!/usr/bin/env python3
"""Manage Devora v1 change workspaces and three-stage workflow state."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from common import (
    DevoraScriptError,
    atomic_write_json,
    copy_template_if_missing,
    find_devora_root,
    load_json,
    print_json,
    require_file,
)

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
STAGES = ("design", "build", "review")


def state_path(root: Path) -> Path:
    return root / ".devora" / "change.json"


def load_state(root: Path, *, required: bool = True) -> dict[str, object]:
    path = state_path(root)
    if not path.is_file():
        if required:
            raise DevoraScriptError("no active change; start Design with a short name")
        return {}
    return load_json(path, label="active change state")


def change_dir(root: Path, state: dict[str, object]) -> Path:
    raw = state.get("change_directory")
    if not isinstance(raw, str) or not raw:
        raise DevoraScriptError("invalid active change state: change_directory")
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        raise DevoraScriptError("unsafe change_directory in .devora/change.json")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise DevoraScriptError("change_directory escapes the project") from exc
    return resolved


def options(root: Path) -> dict[str, object]:
    return load_json(root / ".devora" / "init-options.json", label="init options")


def setup_design(root: Path, short_name: str | None) -> dict[str, object]:
    state = load_state(root, required=False)
    existing_stages = state.get("stages") if state else None
    create_new = not state or (
        short_name is not None
        and isinstance(existing_stages, dict)
        and existing_stages.get("review") == "approved"
    )
    if create_new:
        if short_name is None or not SLUG_RE.fullmatch(short_name):
            raise DevoraScriptError(
                "--short-name is required for a new change and must be lowercase kebab-case"
            )
        relative = Path(".devora") / "changes" / short_name
        directory = root / relative
        if directory.exists():
            raise DevoraScriptError(f"change directory already exists: {directory}")
        directory.mkdir(parents=True)
        configured = options(root)
        state = {
            "name": short_name,
            "change_directory": relative.as_posix(),
            "role": configured.get("role", "full-stack"),
            "artifact_language": configured.get("artifact_language", "auto"),
            "stage": "design",
            "stages": {
                "design": "in_progress",
                "build": "not_started",
                "review": "not_started",
            },
            "created_at": datetime.now(UTC).isoformat(),
        }
    else:
        directory = change_dir(root, state)
        stages = state.get("stages")
        if not isinstance(stages, dict) or stages.get("design") == "complete":
            raise DevoraScriptError(
                "active change Design is already complete; finish it before starting another change"
            )

    for template, name in (
        ("design.md", "design.md"),
        ("tasks.md", "tasks.md"),
        ("summary.md", "summary.md"),
    ):
        copy_template_if_missing(root, template, directory / name)
    atomic_write_json(state_path(root), state)
    return payload(root, state)


def setup_stage(root: Path, stage: str) -> dict[str, object]:
    state = load_state(root)
    directory = change_dir(root, state)
    stages = state.get("stages")
    if not isinstance(stages, dict):
        raise DevoraScriptError("invalid active change state: stages")
    if stage == "build":
        if stages.get("design") != "complete":
            raise DevoraScriptError("Design must be complete before Build")
        require_file(directory / "design.md", "design")
        require_file(directory / "tasks.md", "tasks")
        handoff_dir = directory / "handoff"
        copy_template_if_missing(root, "handoff.md", handoff_dir / "handoff.md")
        (handoff_dir / "contracts").mkdir(parents=True, exist_ok=True)
        manifest = handoff_dir / "manifest.json"
        if not manifest.exists():
            atomic_write_json(
                manifest,
                {
                    "handoff_id": None,
                    "change": state.get("name"),
                    "producer_role": state.get("role"),
                    "status": "PROPOSED",
                    "revision": 1,
                    "contract_files": [],
                },
            )
    elif stage == "review":
        if stages.get("build") != "complete":
            raise DevoraScriptError("Build must be complete before Review")
        for name in ("design.md", "tasks.md", "handoff/handoff.md"):
            require_file(directory / name, name)
        copy_template_if_missing(root, "review.md", directory / "review.md")
    stages[stage] = "in_progress"
    state["stage"] = stage
    atomic_write_json(state_path(root), state)
    return payload(root, state)


def complete(root: Path, stage: str, result: str | None) -> dict[str, object]:
    state = load_state(root)
    stages = state.get("stages")
    if not isinstance(stages, dict) or state.get("stage") != stage:
        raise DevoraScriptError(f"{stage.title()} is not the active stage")
    if stage == "review":
        normalized = (result or "awaiting_human").lower()
        allowed = {"awaiting_human", "approved", "changes_required", "blocked"}
        if normalized not in allowed:
            raise DevoraScriptError("invalid review result")
        stages[stage] = normalized
    else:
        stages[stage] = "complete"
    state["updated_at"] = datetime.now(UTC).isoformat()
    atomic_write_json(state_path(root), state)
    return payload(root, state)


def payload(root: Path, state: dict[str, object]) -> dict[str, object]:
    directory = change_dir(root, state)
    stages = state.get("stages", {})
    next_stage = "complete"
    if isinstance(stages, dict):
        if stages.get("design") != "complete":
            next_stage = "design"
        elif stages.get("build") != "complete":
            next_stage = "build"
        elif stages.get("review") != "approved":
            next_stage = "review"
    return {
        **state,
        "CHANGE_DIR": str(directory),
        "DESIGN_FILE": str(directory / "design.md"),
        "TASKS_FILE": str(directory / "tasks.md"),
        "SUMMARY_FILE": str(directory / "summary.md"),
        "HANDOFF_DIR": str(directory / "handoff"),
        "REVIEW_FILE": str(directory / "review.md"),
        "next_stage": next_stage,
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    status = sub.add_parser("status")
    status.add_argument("--json", action="store_true")
    setup = sub.add_parser("setup")
    setup.add_argument("stage", choices=STAGES)
    setup.add_argument("--short-name")
    setup.add_argument("--json", action="store_true")
    done = sub.add_parser("complete")
    done.add_argument("stage", choices=STAGES)
    done.add_argument("--result")
    done.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv or sys.argv[1:])
        root = find_devora_root()
        if args.action == "status":
            state = load_state(root, required=False)
            result = payload(root, state) if state else {"next_stage": "design"}
        elif args.action == "setup":
            result = (
                setup_design(root, args.short_name)
                if args.stage == "design"
                else setup_stage(root, args.stage)
            )
        else:
            result = complete(root, args.stage, args.result)
        if args.json:
            print_json(result)
        else:
            print(f"Next stage: {result['next_stage']}")
        return 0
    except (DevoraScriptError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
