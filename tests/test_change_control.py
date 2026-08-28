from __future__ import annotations

import os
from pathlib import Path

import pytest

from devora_cli.change_control import capture_project_files, compare_project_files


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_internal_file_symlink_is_audited_and_may_be_retargeted(tmp_path: Path) -> None:
    first = tmp_path / "AGENTS.md"
    second = tmp_path / "OTHER.md"
    first.write_text("first\n", encoding="utf-8")
    second.write_text("second\n", encoding="utf-8")
    link = tmp_path / "CLAUDE.md"
    link.symlink_to("AGENTS.md")

    baseline = capture_project_files(tmp_path)

    assert baseline["symlinks"] == []
    assert baseline["internal_symlinks"] == {"CLAUDE.md": "AGENTS.md"}

    link.unlink()
    link.symlink_to("OTHER.md")
    current = capture_project_files(tmp_path)
    comparison = compare_project_files(
        baseline,
        current,
        allowed_paths=["CLAUDE.md"],
        excluded_paths=[],
    )

    assert comparison["symlink_changes"] == ["CLAUDE.md"]
    assert comparison["status"] == "clean"


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_external_file_symlink_remains_unsafe(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    (project / "link.txt").symlink_to(outside)

    snapshot = capture_project_files(project)

    assert snapshot["symlinks"] == ["link.txt"]
    assert snapshot["internal_symlinks"] == {}
