from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_compact_pilot_smoke() -> None:
    repository = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, repository / "scripts/ci/pilot_smoke.py"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )

    result = json.loads(completed.stdout)
    assert result["status"] == "passed"
    assert [pilot["decision"] for pilot in result["pilots"]] == [
        "awaiting_approval",
        "awaiting_approval",
        "blocked",
    ]
