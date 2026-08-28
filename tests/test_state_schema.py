from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from devora_cli.governance import (
    complete_governance,
    conclude_finding,
    record_finding,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import (
    close_change,
    confirm_change_requirements,
    load_state,
    record_requirement_source,
    record_validation,
    start_change,
)
from devora_cli.skills import create_skill, validate_skill


def _validator() -> Draft202012Validator:
    schema_path = (
        Path(__file__).resolve().parents[1] / "docs/schema/devora-state.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_state_schema_accepts_initialized_active_and_historical_state(
    tmp_path: Path,
) -> None:
    validator = _validator()
    install(tmp_path, get_integration("codex"))
    validator.validate(load_state(tmp_path))

    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "order-owner",
        category="knowledge",
        statement="The orders service owns order changes.",
        evidence=["src/orders.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "order-owner",
        outcome="fact",
        conclusion="The orders service owns order changes.",
    )
    complete_governance(tmp_path, "orders")
    create_skill(
        tmp_path,
        "order-edit",
        description="Edit behavior in the governed orders service.",
        instructions="Honor the confirmed ownership boundary.",
    )
    validate_skill(tmp_path, "order-edit", governance_scopes=["orders"])
    start_change(
        tmp_path,
        "order-message",
        governance_scopes=["orders"],
        skills=["order-edit"],
        allowed_paths=["src"],
    )
    validator.validate(load_state(tmp_path))

    source = tmp_path / "src/orders.py"
    source.parent.mkdir()
    source.write_text("MESSAGE = 'updated'\n", encoding="utf-8")
    for check_id in ("unit-regression", "service-integration"):
        record_validation(
            tmp_path,
            check_id,
            result="passed",
            evidence=[f"{check_id} passed."],
        )
    close_change(tmp_path, "completed")
    validator.validate(load_state(tmp_path))


def test_state_schema_accepts_confirmed_multi_source_requirement_state(
    tmp_path: Path,
) -> None:
    validator = _validator()
    install(tmp_path, get_integration("codex"))
    start_change(tmp_path, "documented-change")
    record_requirement_source(
        tmp_path,
        "user-request",
        kind="text",
        location="human:user",
        status="read",
        summary="The user requested documented behavior.",
        revision="conversation-1",
    )
    confirm_change_requirements(
        tmp_path,
        summary="Implement the documented behavior.",
        acceptance_criteria=["The requested behavior is observable."],
        actor="user",
    )
    validator.validate(load_state(tmp_path))
