from __future__ import annotations

from pathlib import Path

import pytest

from devora_cli.governance import (
    complete_governance,
    conclude_finding,
    record_finding,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import load_state
from devora_cli.skills import (
    SkillValidationError,
    create_skill,
    inspect_skill,
    install_skill,
    list_skills,
    record_skill_scenario,
    validate_skill,
)


def _write_skill(root: Path, name: str = "release-check") -> Path:
    path = root / ".devora/skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\n"
        f"name: {name}\n"
        "description: Check this project's release controls and evidence.\n"
        "---\n\n"
        "# Release Check\n\n"
        "Read project risks, run the release validation, and report residual risk.\n",
        encoding="utf-8",
    )
    return path


def test_project_skill_moves_from_unvalidated_to_active_then_stale(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    path = _write_skill(tmp_path)

    assert inspect_skill(tmp_path, "release-check")["status"] == "unvalidated"
    result = validate_skill(tmp_path, "release-check")
    assert result["status"] == "active"
    capability = load_state(tmp_path)["capabilities"]["release-check"]
    assert capability["digest"] == result["digest"]
    assert list_skills(tmp_path)[0]["status"] == "active"

    reference = path.parent / "references/policy.md"
    reference.parent.mkdir()
    reference.write_text("# New control\n", encoding="utf-8")
    assert inspect_skill(tmp_path, "release-check")["status"] == "stale"


def test_invalid_project_skill_is_reported_without_activation(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    path = tmp_path / ".devora/skills/broken/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Missing frontmatter\n", encoding="utf-8")

    result = list_skills(tmp_path)[0]
    assert result["status"] == "invalid"
    assert "frontmatter" in result["error"]
    with pytest.raises(SkillValidationError, match="frontmatter"):
        validate_skill(tmp_path, "broken")


def test_project_skill_name_and_directory_must_match(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    path = _write_skill(tmp_path, "expected-name")
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "name: expected-name", "name: different-name"
        ),
        encoding="utf-8",
    )

    with pytest.raises(SkillValidationError, match="match its directory"):
        validate_skill(tmp_path, "expected-name")
    with pytest.raises(SkillValidationError, match="lowercase kebab-case"):
        validate_skill(tmp_path, "Invalid Name")


def test_existing_skill_can_be_reviewed_locally_installed_and_pinned(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    upstream = tmp_path / "upstream/.devora/skills/release-check"
    install(project, get_integration("codex"))
    skill_file = _write_skill(tmp_path / "upstream")
    reference = upstream / "references/checks.md"
    reference.parent.mkdir()
    reference.write_text("# Release checks\n", encoding="utf-8")

    result = install_skill(
        project,
        upstream,
        source="https://example.com/skills/release-check",
        revision="abc123",
    )

    installed = project / ".devora/skills/release-check"
    assert result["status"] == "active"
    assert result["source"] == "https://example.com/skills/release-check"
    assert result["revision"] == "abc123"
    assert (installed / "SKILL.md").read_text(encoding="utf-8") == (
        skill_file.read_text(encoding="utf-8")
    )
    assert (installed / "references/checks.md").is_file()
    with pytest.raises(SkillValidationError, match="already exists"):
        install_skill(project, upstream)

    reference.write_text("# Updated release checks\n", encoding="utf-8")
    replaced = install_skill(
        project,
        upstream,
        source="https://example.com/skills/release-check",
        revision="def456",
        force=True,
    )
    assert replaced["revision"] == "def456"
    assert "Updated" in (installed / "references/checks.md").read_text(encoding="utf-8")


def test_created_skill_requires_declared_scenarios_before_activation(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    created = create_skill(
        tmp_path,
        "order-change",
        description="Change order behavior while preserving confirmed order rules.",
        instructions="Read the governed order context and validate state transitions.",
    )
    assert created["status"] == "unvalidated"

    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "cancel-rule",
        category="knowledge",
        statement="Only unshipped orders can be cancelled.",
        evidence=["docs/orders.md"],
        confidence="observed",
        target="product",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "cancel-rule",
        outcome="rule",
        conclusion="Only unshipped orders can be cancelled.",
    )
    complete_governance(tmp_path, "orders")

    pending = validate_skill(
        tmp_path,
        "order-change",
        governance_scopes=["orders"],
        finding_dependencies=["orders/cancel-rule"],
        scenario_definitions={
            "cancel-unshipped": "Cancel an unshipped order without altering shipped orders."
        },
    )
    assert pending["status"] == "pending_validation"

    failed = record_skill_scenario(
        tmp_path,
        "order-change",
        "cancel-unshipped",
        result="failed",
        evidence=["Shipped order was incorrectly cancelled."],
    )
    assert failed["status"] == "validation_failed"
    passed = record_skill_scenario(
        tmp_path,
        "order-change",
        "cancel-unshipped",
        result="passed",
        evidence=["tests/test_orders.py::test_cancel_unshipped passed"],
    )
    assert passed["status"] == "active"

    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "cancellation-event",
        category="knowledge",
        statement="Cancellation emits an order event.",
        evidence=["src/orders/events.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "cancellation-event",
        outcome="fact",
        conclusion="Successful cancellation emits OrderCancelled.",
    )
    complete_governance(tmp_path, "orders")
    assert inspect_skill(tmp_path, "order-change")["status"] == "stale"
    revalidated = validate_skill(
        tmp_path,
        "order-change",
        governance_scopes=["orders"],
        finding_dependencies=["orders/cancel-rule"],
        scenario_definitions={
            "cancel-unshipped": "Cancel an unshipped order without altering shipped orders."
        },
    )
    assert revalidated["status"] == "pending_validation"
    assert revalidated["scenarios"] == {}


def test_mandatory_rule_changes_make_every_validated_skill_stale(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _write_skill(tmp_path, "payment-check")
    start_governance(tmp_path, "company-rules")
    record_finding(
        tmp_path,
        "company-rules",
        "finance-approval",
        category="knowledge",
        statement="Finance approval is required for high-value refunds.",
        evidence=["Company policy FIN-12"],
        confidence="observed",
        target="rules",
        mandatory=True,
    )
    conclude_finding(
        tmp_path,
        "company-rules",
        "finance-approval",
        outcome="rule",
        conclusion="Refunds at or above 500 CNY require Finance approval.",
    )
    complete_governance(tmp_path, "company-rules")
    active = validate_skill(tmp_path, "payment-check")
    assert active["status"] == "active"
    assert active["dependencies"]["mandatory_findings"]

    start_governance(tmp_path, "company-rules")
    record_finding(
        tmp_path,
        "company-rules",
        "finance-approval-v2",
        category="knowledge",
        statement="Finance changed the approval threshold.",
        evidence=["Company policy FIN-13"],
        confidence="observed",
        target="rules",
        relations=[("supersedes", "finance-approval")],
        mandatory=True,
    )
    conclude_finding(
        tmp_path,
        "company-rules",
        "finance-approval-v2",
        outcome="corrected",
        conclusion="Refunds at or above 300 CNY require Finance approval.",
    )
    complete_governance(tmp_path, "company-rules")

    stale = inspect_skill(tmp_path, "payment-check")
    assert stale["status"] == "stale"
    assert "governance-dependency-changed" in stale["stale_reasons"]
