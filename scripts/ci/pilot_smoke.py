"""Run compact Java, Python, and frontend Devora pilot regressions."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def _run(repository: Path, *arguments: str | Path, json_output: bool = False) -> Any:
    completed = subprocess.run(
        [sys.executable, "-m", "devora_cli", *(str(value) for value in arguments)],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout) if json_output else completed.stdout


def _business_snapshot(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".devora" in path.parts or ".agents" in path.parts:
            continue
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()


def _record_matrix(
    repository: Path,
    workspace: Path,
    matrix: dict[str, dict[str, Any]],
    *,
    failed: set[str] | None = None,
) -> None:
    failures = failed or set()
    for check_id, check in sorted(matrix.items()):
        result = "failed" if check_id in failures else "passed"
        arguments = [
            "change",
            "validate",
            check_id,
            "--result",
            result,
            "--evidence",
            f"Compact pilot recorded {result} evidence for {check_id}.",
            "--execution",
            check["execution"],
            "--target",
            "src" if (workspace / "src").exists() else "app",
        ]
        if check["execution"] == "external":
            arguments.extend(("--provider", "devora-pilot-fixture"))
        arguments.extend((workspace, "--json"))
        _run(repository, *arguments, json_output=True)


def _complete_review(
    repository: Path, workspace: Path, *, result: str
) -> dict[str, Any]:
    for stage in ("design", "build"):
        _run(
            repository, "change", "setup", stage, workspace, "--json", json_output=True
        )
        _run(
            repository,
            "change",
            "complete",
            stage,
            workspace,
            "--json",
            json_output=True,
        )
    _run(repository, "change", "setup", "review", workspace, "--json", json_output=True)
    return _run(
        repository,
        "change",
        "complete",
        "review",
        workspace,
        "--result",
        result,
        "--json",
        json_output=True,
    )


def _pilot(
    repository: Path,
    fixture_root: Path,
    temporary: Path,
    *,
    name: str,
    change_types: tuple[str, ...],
    failed: set[str] | None = None,
) -> dict[str, Any]:
    workspace = temporary / name
    shutil.copytree(fixture_root / name, workspace)
    before = _business_snapshot(workspace)
    _run(repository, "init", workspace, "--integration", "codex")
    baseline = _run(
        repository, "quality", "scan", workspace, "--json", json_output=True
    )["baseline"]
    arguments: list[str | Path] = [
        "change",
        "start",
        f"{name}-pilot",
        workspace,
        "--module",
        name,
        "--profile",
        "validation-only",
        "--exclude",
        "src" if (workspace / "src").exists() else "app",
    ]
    for change_type in change_types:
        arguments.extend(("--type", change_type))
    arguments.append("--json")
    started = _run(repository, *arguments, json_output=True)
    matrix = started["active_change"]["validation_matrix"]
    _record_matrix(repository, workspace, matrix, failed=failed)
    review_result = "changes_required" if failed else "awaiting_human"
    reviewed = _complete_review(repository, workspace, result=review_result)
    gate = reviewed["release_gate"]
    expected = "blocked" if failed else "awaiting_approval"
    if gate["decision"] != expected:
        raise RuntimeError(
            f"{name} pilot gate was {gate['decision']}, expected {expected}"
        )
    if _business_snapshot(workspace) != before:
        raise RuntimeError(f"{name} pilot changed protected business files")
    source_evidence = [
        path
        for path in (workspace / ".devora").rglob("*")
        if path.is_file()
        and path.suffix.lower() in {".java", ".js", ".jsx", ".py", ".ts", ".tsx"}
    ]
    if source_evidence:
        raise RuntimeError(
            f"{name} pilot created source-like evidence: {source_evidence}"
        )
    return {
        "fixture": name,
        "profile": started["active_change"]["profile"],
        "quality_categories": baseline["categories"],
        "required_validations": sorted(matrix),
        "review": review_result,
        "decision": gate["decision"],
    }


def main() -> int:
    repository = Path(__file__).resolve().parents[2]
    fixtures = repository / "tests/fixtures/pilots"
    with tempfile.TemporaryDirectory(prefix="devora-pilot-smoke-") as raw:
        temporary = Path(raw)
        results = [
            _pilot(
                repository,
                fixtures,
                temporary,
                name="java-spring",
                change_types=("backend", "api"),
            ),
            _pilot(
                repository,
                fixtures,
                temporary,
                name="python-fastapi",
                change_types=("backend", "api", "security"),
            ),
            _pilot(
                repository,
                fixtures,
                temporary,
                name="react-fullstack",
                change_types=("frontend", "api", "security"),
                failed={"accessibility-audit", "dependency-vulnerability-audit"},
            ),
        ]
    print(json.dumps({"status": "passed", "pilots": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
