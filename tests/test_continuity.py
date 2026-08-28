from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from devora_cli.continuity import (
    ContinuityError,
    approve_exception,
    coverage,
    record_contract,
    record_feedback,
    record_policy,
    register_repository,
    revoke_exception,
    scan_drift,
    set_contract_status,
    set_feedback_status,
    set_policy_status,
    sync_policy_source,
)
from devora_cli.governance import (
    GovernanceError,
    complete_governance,
    conclude_finding,
    record_clarification,
    record_finding,
    resolve_clarification,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import (
    load_state,
    payload,
    refresh_change_policies,
    scan_quality,
    start_change,
)
from devora_cli.skills import create_skill, inspect_skill, validate_skill


def _write(root: Path, relative: str, content: str = "fixture\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _govern(root: Path, scope: str = "orders") -> None:
    _write(root, "src/orders.py", "OWNER = 'orders'\n")
    start_governance(root, scope)
    record_finding(
        root,
        scope,
        "module-owner",
        category="knowledge",
        statement="Orders owns this module.",
        evidence=["src/orders.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        root,
        scope,
        "module-owner",
        outcome="fact",
        conclusion="Orders owns this module.",
    )
    complete_governance(root, scope)


def test_drift_locates_changed_evidence_and_stales_dependent_skill(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _govern(tmp_path)
    create_skill(
        tmp_path,
        "edit-orders",
        description="Edit the governed orders module.",
        instructions="Honor ownership and validation rules.",
    )
    validate_skill(tmp_path, "edit-orders", governance_scopes=["orders"])
    start_change(
        tmp_path,
        "edit-order",
        governance_scopes=["orders"],
        skills=["edit-orders"],
        allowed_paths=["src"],
    )

    _write(tmp_path, "src/orders.py", "OWNER = 'platform'\n")
    result = scan_drift(tmp_path)

    assert result["status"] == "changed"
    assert result["issues"][0]["scope"] == "orders"
    assert result["issues"][0]["kind"] == "code"
    assert inspect_skill(tmp_path, "edit-orders")["status"] == "stale"
    assert payload(tmp_path, load_state(tmp_path))["governance_blockers"] == ["orders"]


def test_drift_distinguishes_quality_capability_changes_from_source_churn(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    source = _write(tmp_path, "src/app.py", "VALUE = 1\n")
    scan_quality(tmp_path)
    source.write_text("VALUE = 2\n", encoding="utf-8")
    assert scan_drift(tmp_path)["status"] == "clean"

    _write(tmp_path, "playwright.config.ts", "export default {}\n")
    result = scan_drift(tmp_path)
    assert result["status"] == "changed"
    assert len(result["issues"]) == 1
    assert result["issues"][0]["id"] == "quality/capabilities"
    assert result["issues"][0]["kind"] == "quality-capability"


def test_policy_updates_preserve_human_notes_and_invalidate_captured_dependencies(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    rules = tmp_path / ".devora/context/rules.md"
    rules.write_text(
        rules.read_text(encoding="utf-8") + "\nHuman-owned note.\n", encoding="utf-8"
    )
    record_policy(
        tmp_path,
        "security-review",
        statement="Security review is required for API changes.",
        enforcement="mandatory",
        scopes=["type:api"],
        validations=["security-approval"],
        risk_level="L3",
        exceptions_allowed=False,
        revision="1",
    )
    create_skill(
        tmp_path,
        "edit-api",
        description="Edit API behavior under organization policy.",
        instructions="Apply the governed API policy.",
    )
    validate_skill(tmp_path, "edit-api")
    started = start_change(
        tmp_path,
        "api-change",
        skills=["edit-api"],
        allowed_paths=["api"],
        change_types=["api"],
    )
    assert started["active_change"]["risk_level"] == "L3"
    assert "security-approval" in started["active_change"]["validation_matrix"]

    record_policy(
        tmp_path,
        "security-review",
        statement="Security and privacy review are required for API changes.",
        enforcement="mandatory",
        scopes=["type:api"],
        validations=["security-approval"],
        risk_level="L3",
        exceptions_allowed=False,
        revision="2",
    )

    assert "Human-owned note." in rules.read_text(encoding="utf-8")
    assert inspect_skill(tmp_path, "edit-api")["status"] == "stale"
    assert payload(tmp_path, load_state(tmp_path))["policy_blockers"] == [
        "security-review"
    ]
    refreshed = refresh_change_policies(
        tmp_path, reason="Adopt the approved privacy review revision."
    )
    assert refreshed["policy_blockers"] == []
    assert refreshed["active_change"]["stages"]["design"] == "not_started"
    assert refreshed["quality"]["status"] == "pending"


def test_policy_exception_requires_scope_approver_expiry_and_permission(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    record_policy(
        tmp_path,
        "asset-approval",
        statement="Asset movement requires approval.",
        enforcement="mandatory",
        exceptions_allowed=False,
    )
    expiry = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    with pytest.raises(ContinuityError, match="does not allow exceptions"):
        approve_exception(
            tmp_path,
            "legacy-payment",
            policy_id="asset-approval",
            scope="module:payments",
            reason="Legacy settlement window.",
            approver="finance-owner",
            expires_at=expiry,
        )

    record_policy(
        tmp_path,
        "asset-approval",
        statement="Asset movement requires approval.",
        enforcement="mandatory",
        exceptions_allowed=True,
    )
    item = approve_exception(
        tmp_path,
        "legacy-payment",
        policy_id="asset-approval",
        scope="module:payments",
        reason="Legacy settlement window.",
        approver="finance-owner",
        expires_at=expiry,
    )
    assert item["scope"] == "module:payments"
    assert item["approver"] == "finance-owner"
    assert item["expires_at"] == expiry
    revoked = revoke_exception(
        tmp_path,
        "legacy-payment",
        reason="The migration window closed.",
        actor="finance-owner",
    )
    assert revoked["status"] == "revoked"
    assert revoked["revoked_by"] == "finance-owner"


def test_local_policy_status_is_audited_and_source_policy_uses_sync(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    record_policy(
        tmp_path,
        "review-default",
        statement="Changes normally receive peer review.",
    )
    retired = set_policy_status(
        tmp_path,
        "review-default",
        status="retired",
        reason="The rule moved to the company baseline.",
        actor="platform-owner",
    )
    assert retired["status"] == "retired"
    decision = load_state(tmp_path)["continuity"]["decisions"][-1]
    assert decision["kind"] == "policy-retired"
    assert decision["source"] == "platform-owner"
    with pytest.raises(ContinuityError, match="policy-status"):
        record_policy(
            tmp_path,
            "review-default",
            statement="Attempt to reactivate without an actor.",
        )


def test_shared_policy_source_updates_revision_and_retires_removed_rules(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    source = _write(
        tmp_path,
        "config/devora-policies.json",
        json.dumps(
            {
                "revision": "2026.08",
                "policies": [
                    {
                        "id": "review-default",
                        "statement": "Changes receive peer review.",
                        "enforcement": "default",
                        "scopes": ["global"],
                        "validations": ["peer-review"],
                    }
                ],
            }
        ),
    )
    first = sync_policy_source(tmp_path, "company", source)
    assert first["revision"] == "2026.08"
    assert first["policies"] == ["review-default"]
    with pytest.raises(ContinuityError, match="policy-sync"):
        set_policy_status(
            tmp_path,
            "review-default",
            status="retired",
            reason="Attempted local override.",
            actor="local-user",
        )

    source.write_text(
        json.dumps({"revision": "2026.09", "policies": []}), encoding="utf-8"
    )
    second = sync_policy_source(tmp_path, "company", source)
    state = load_state(tmp_path)
    assert second["retired"] == ["review-default"]
    assert state["continuity"]["policies"]["review-default"]["status"] == "retired"


def test_cross_repository_change_requires_confirmed_versioned_contract(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    register_repository(tmp_path, "orders-api", location="../orders", role="producer")
    register_repository(
        tmp_path, "checkout-web", location="../checkout", role="consumer"
    )
    started = start_change(
        tmp_path,
        "order-contract",
        allowed_paths=["api"],
        change_types=["cross-repository"],
    )
    assert started["release_gate"]["blockers"] == [
        "contract:missing",
        "scope:pending",
        "validation:api-contract",
        "validation:consumer-compatibility",
    ]
    record_contract(
        tmp_path,
        "order-created",
        producer="orders-api",
        consumers=["checkout-web"],
        kind="event",
        version="2.0.0",
        source="api/order-created.json",
        status="proposed",
    )
    confirmed = set_contract_status(
        tmp_path,
        "order-created",
        status="confirmed",
        evidence="Producer and consumer approved schema 2.0.0.",
        actor="platform-review",
    )
    assert confirmed["status"] == "confirmed"
    implemented = set_contract_status(
        tmp_path,
        "order-created",
        status="implemented",
        evidence="Consumer compatibility suite passed.",
        actor="release-review",
    )
    assert implemented["status"] == "implemented"
    with pytest.raises(ContinuityError, match="cannot be reset"):
        record_contract(
            tmp_path,
            "order-created",
            producer="orders-api",
            consumers=["checkout-web"],
            kind="event",
            version="2.0.0",
            source="api/order-created.json",
        )
    state = load_state(tmp_path)
    assert payload(tmp_path, state)["contract_blockers"] == []
    contract = state["continuity"]["contracts"]["order-created"]
    assert contract["producer"] == "orders-api"
    assert contract["consumers"] == ["checkout-web"]
    handoff = tmp_path / state["active_change"]["path"] / "handoff/contracts.json"
    assert handoff.is_file()
    assert {"handoff/", "handoff/contracts.json"} <= set(
        state["active_change"]["artifacts"]
    )


def test_feedback_reopens_scope_stales_skill_and_appears_in_coverage(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _govern(tmp_path)
    create_skill(
        tmp_path,
        "edit-orders",
        description="Edit the governed orders module.",
        instructions="Honor ownership and validation rules.",
    )
    validate_skill(tmp_path, "edit-orders", governance_scopes=["orders"])
    record_feedback(
        tmp_path,
        "refund-incident",
        kind="incident",
        summary="A refund bypassed an ownership control.",
        severity="L4",
        evidence=["incident:INC-42"],
        scopes=["orders"],
        skills=["edit-orders"],
        action="Re-govern the refund boundary and revalidate the Skill.",
    )

    state = load_state(tmp_path)
    assert state["governance"]["scopes"]["orders"]["status"] == "in_progress"
    assert inspect_skill(tmp_path, "edit-orders")["status"] == "stale"
    report = coverage(tmp_path)
    assert "feedback:refund-incident" in report["blockers"]
    assert report["open_feedback"] == 1
    resolved = set_feedback_status(
        tmp_path,
        "refund-incident",
        status="addressed",
        evidence="Remediation review accepted; re-governance remains explicit.",
        actor="incident-owner",
    )
    assert resolved["resolution_actor"] == "incident-owner"
    with pytest.raises(ContinuityError, match="cannot be overwritten"):
        record_feedback(
            tmp_path,
            "refund-incident",
            kind="incident",
            summary="Attempted overwrite.",
            severity="L4",
            evidence=["incident:INC-42"],
            scopes=["orders"],
            skills=["edit-orders"],
            action="This must not replace the resolution.",
        )
    assert coverage(tmp_path)["open_feedback"] == 0


def test_answered_clarification_is_not_reasked_without_due_revisit(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "payments")
    record_clarification(
        tmp_path,
        "payments",
        "payment-owner",
        category="business_risk",
        observation="Ownership is not explicit in code.",
        question="Who approves payment reversals?",
        impact="The wrong owner can move assets without authority.",
        recommendation="Ask Finance.",
    )
    resolve_clarification(
        tmp_path,
        "payments",
        "payment-owner",
        outcome="rule",
        answer="Finance operations approves payment reversals.",
    )
    with pytest.raises(GovernanceError, match="already answered or deferred"):
        record_clarification(
            tmp_path,
            "payments",
            "payment-owner-again",
            category="business_risk",
            observation="A second scanner raised the same ambiguity.",
            question=" Who   approves PAYMENT reversals? ",
            impact="Repeated questions waste governance time.",
            recommendation=None,
        )
