from __future__ import annotations

import json
from pathlib import Path

import pytest

from devora_cli.governance import (
    complete_governance,
    conclude_finding,
    record_control,
    record_finding,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import (
    ProjectStateError,
    audit_change_scope,
    close_change,
    complete_stage,
    expand_change,
    load_state,
    payload,
    record_validation,
    scan_quality,
    setup_stage,
    start_change,
)
from devora_cli.skills import create_skill, record_skill_scenario, validate_skill


def _prepare_ecommerce_project(root: Path) -> None:
    files = {
        "services/orders/cancel.py": "def cancel(order): return order\n",
        "services/payments/refund.py": "def refund(amount): return amount\n",
        "services/auth/permissions.py": "def can_cancel(user, order): return False\n",
        "services/orders/legacy.py": "LEGACY_STATE = 'CLOSED'\n",
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _govern_payment_change(root: Path) -> None:
    start_governance(root, "order-refund", profile="focused")
    record_finding(
        root,
        "order-refund",
        "cancel-unshipped",
        category="knowledge",
        statement="Users may cancel only unshipped orders.",
        evidence=["Product workshop"],
        confidence="observed",
        target="product",
    )
    conclude_finding(
        root,
        "order-refund",
        "cancel-unshipped",
        outcome="rule",
        conclusion="A user may cancel an order only before shipment.",
    )
    record_finding(
        root,
        "order-refund",
        "automatic-refund",
        category="business_risk",
        statement="Cancellation can automatically move company assets.",
        evidence=["services/payments/refund.py"],
        confidence="observed",
        target="risks",
        risk_level="L4",
        validation_requirements=[
            "refund-boundary",
            "refund-idempotency",
            "refund-authorization",
            "refund-compensation",
        ],
    )
    conclude_finding(
        root,
        "order-refund",
        "automatic-refund",
        outcome="fact",
        conclusion="Automatic cancellation refunds are an L4 asset-moving operation.",
    )
    record_control(
        root,
        "order-refund",
        "finance-approval",
        finding_id="automatic-refund",
        kind="approve",
        statement="Refunds at or above 500 CNY require manual Finance review.",
        mandatory=True,
    )
    complete_governance(root, "order-refund")


def _build_order_skill(root: Path) -> None:
    create_skill(
        root,
        "order-refund-change",
        description="Implement governed order cancellation and refund changes.",
        instructions=(
            "Read the order-refund Governance scope. Preserve authorization and legacy "
            "exceptions, then run every risk-required validation."
        ),
    )
    validate_skill(
        root,
        "order-refund-change",
        governance_scopes=["order-refund"],
        finding_dependencies=[
            "order-refund/cancel-unshipped",
            "order-refund/automatic-refund",
        ],
        control_dependencies=["order-refund/finance-approval"],
        scenario_definitions={
            "cancel-and-refund": (
                "Cancel an unshipped order and route refunds around the 500 CNY boundary."
            )
        },
    )
    record_skill_scenario(
        root,
        "order-refund-change",
        "cancel-and-refund",
        result="passed",
        evidence=["Scenario fixture covers 499.99 and 500.00 CNY."],
    )


def test_m4_ecommerce_change_enforces_scope_quality_and_human_approval(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _prepare_ecommerce_project(tmp_path)
    _govern_payment_change(tmp_path)
    _build_order_skill(tmp_path)

    started = start_change(
        tmp_path,
        "cancel-unshipped-order",
        module="orders",
        governance_scopes=["order-refund"],
        skills=["order-refund-change"],
        allowed_paths=["services/orders", "services/payments"],
        excluded_paths=["services/auth", "services/orders/legacy.py"],
        baseline_note="Existing handlers predate this Change and are adopted as baseline.",
    )
    assert started["active_change"]["risk_level"] == "L4"
    assert started["active_change"]["workflow"] == "tracked"
    assert started["next_action"] == "design"
    assert {path.name for path in Path(started["CHANGE_DIR"]).iterdir()} == {
        "change.md",
        "tasks.md",
        "evidence",
    }
    assert started["quality"]["required"] == [
        "manual-risk-review",
        "refund-authorization",
        "refund-boundary",
        "refund-compensation",
        "refund-idempotency",
        "rollback-readiness",
        "service-integration",
        "unit-regression",
    ]

    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")
    setup_stage(tmp_path, "build")
    order_path = tmp_path / "services/orders/cancel.py"
    payment_path = tmp_path / "services/payments/refund.py"
    auth_path = tmp_path / "services/auth/permissions.py"
    original_auth = auth_path.read_text(encoding="utf-8")
    order_path.write_text(
        "def cancel(order): return order if not order.shipped else None\n",
        encoding="utf-8",
    )
    payment_path.write_text(
        "def refund(amount): return 'manual' if amount >= 500 else 'automatic'\n",
        encoding="utf-8",
    )
    auth_path.write_text("def can_cancel(user, order): return True\n", encoding="utf-8")

    violated = audit_change_scope(tmp_path)
    assert violated["scope_audit"]["status"] == "violated"
    assert violated["scope_audit"]["excluded_changes"] == [
        "services/auth/permissions.py"
    ]
    with pytest.raises(ProjectStateError, match="scope audit is not clean"):
        complete_stage(tmp_path, "build")

    auth_path.write_text(original_auth, encoding="utf-8")
    for check_id in (
        "refund-boundary",
        "refund-idempotency",
        "refund-authorization",
    ):
        record_validation(
            tmp_path,
            check_id,
            result="passed",
            evidence=[f"tests/test_refund.py::{check_id} passed"],
            environment="local isolated test database",
        )
    record_validation(
        tmp_path,
        "refund-compensation",
        result="blocked",
        evidence=["Real payment sandbox credentials are unavailable."],
        environment="local only",
    )
    blocked_build = complete_stage(tmp_path, "build")
    assert blocked_build["quality"]["status"] == "blocked"
    setup_stage(tmp_path, "review")
    changes_required = complete_stage(tmp_path, "review", result="changes_required")
    assert changes_required["release_gate"]["decision"] == "blocked"
    setup_stage(tmp_path, "build")

    record_validation(
        tmp_path,
        "refund-compensation",
        result="passed",
        evidence=["Payment sandbox compensation scenario passed."],
        environment="payment sandbox",
    )
    for check_id in (
        "unit-regression",
        "service-integration",
        "manual-risk-review",
        "rollback-readiness",
    ):
        record_validation(
            tmp_path,
            check_id,
            result="passed",
            evidence=[f"{check_id} completed for the L4 Change."],
        )
    built = complete_stage(tmp_path, "build")
    assert built["quality"]["status"] == "passed"
    assert built["scope_audit"]["unexpected"] == []

    setup_stage(tmp_path, "review")
    complete_stage(tmp_path, "review", result="awaiting_human")
    with pytest.raises(ProjectStateError, match="explicit Review approval"):
        close_change(tmp_path, "approved")
    setup_stage(tmp_path, "review")
    complete_stage(tmp_path, "review", result="approved")
    closed = close_change(tmp_path, "approved")["closed_change"]
    assert closed["risk_level"] == "L4"
    assert closed["validation"] == "passed"
    validation_file = tmp_path / closed["details"] / "evidence/validation.json"
    evidence = json.loads(validation_file.read_text(encoding="utf-8"))
    assert evidence["scope_audit"]["status"] == "clean"
    assert evidence["scope_audit"]["changed"] == [
        "services/orders/cancel.py",
        "services/payments/refund.py",
    ]
    assert (tmp_path / "services/orders/legacy.py").read_text(encoding="utf-8") == (
        "LEGACY_STATE = 'CLOSED'\n"
    )
    history = (tmp_path / closed["record"]).read_text(encoding="utf-8")
    assert "Existing handlers predate this Change" in history

    follow_up = start_change(
        tmp_path,
        "extend-cancellation-reason",
        module="orders",
        governance_scopes=["order-refund"],
        skills=["order-refund-change"],
        allowed_paths=["services/orders"],
        excluded_paths=["services/auth", "services/orders/legacy.py"],
        parent="cancel-unshipped-order",
    )
    assert follow_up["active_change"]["parent"] == "cancel-unshipped-order"
    assert Path(follow_up["CHANGE_DIR"]).is_dir()
    assert not (tmp_path / ".devora/changes/orders/cancel-unshipped-order").exists()


def test_high_risk_change_requires_explicit_authorized_paths(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    _prepare_ecommerce_project(tmp_path)
    _govern_payment_change(tmp_path)

    with pytest.raises(ProjectStateError, match="requires at least one explicit"):
        start_change(
            tmp_path,
            "unsafe-refund",
            governance_scopes=["order-refund"],
        )


def test_change_resumes_after_temporary_governance_and_capability_refresh(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _prepare_ecommerce_project(tmp_path)
    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "order-owner",
        category="knowledge",
        statement="The orders service owns cancellation.",
        evidence=["services/orders/cancel.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "order-owner",
        outcome="fact",
        conclusion="The orders service owns cancellation behavior.",
    )
    complete_governance(tmp_path, "orders")
    create_skill(
        tmp_path,
        "order-owner-check",
        description="Change behavior in the governed orders service.",
        instructions="Honor the confirmed orders ownership boundary.",
    )
    validate_skill(
        tmp_path,
        "order-owner-check",
        governance_scopes=["orders"],
    )
    start_change(
        tmp_path,
        "order-message",
        governance_scopes=["orders"],
        skills=["order-owner-check"],
        allowed_paths=["services/orders"],
    )

    start_governance(tmp_path, "orders")
    paused = payload(tmp_path, load_state(tmp_path))
    assert paused["governance_blockers"] == ["orders"]
    assert paused["capability_blockers"] == ["order-owner-check"]
    assert paused["next_action"] == "govern"

    complete_governance(tmp_path, "orders")
    resumed = payload(tmp_path, load_state(tmp_path))
    assert resumed["governance_blockers"] == []
    assert resumed["capability_blockers"] == []
    assert resumed["next_action"] == "develop_or_close"


def test_change_expansion_preserves_baseline_and_adds_high_risk_artifacts(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    _prepare_ecommerce_project(tmp_path)
    started = start_change(
        tmp_path,
        "order-copy",
        allowed_paths=["services/orders"],
    )
    baseline_snapshot = started["active_change"]["baseline"]["snapshot"]
    quality_snapshot = started["active_change"]["quality_baseline_snapshot"]

    _govern_payment_change(tmp_path)
    quality_signal = tmp_path / ".semgrep/security/rule.yaml"
    quality_signal.parent.mkdir(parents=True)
    quality_signal.write_text("rules: []\n", encoding="utf-8")
    current_quality = scan_quality(tmp_path)["baseline"]
    expanded = expand_change(
        tmp_path,
        governance_scopes=["order-refund"],
        allowed_paths=["services/payments"],
        excluded_paths=["services/auth"],
        reason="The copy change now includes automatic refund behavior.",
    )

    active = expanded["active_change"]
    assert active["baseline"]["snapshot"] == baseline_snapshot
    assert active["quality_baseline_snapshot"] == current_quality["snapshot"]
    assert active["quality_baseline_snapshot"] != quality_snapshot
    assert active["quality_baseline_status"] == "complete"
    assert active["risk_level"] == "L4"
    assert active["workflow"] == "tracked"
    assert expanded["next_action"] == "design"
    assert active["allowed_paths"] == ["services/orders", "services/payments"]
    assert active["expansions"][0]["additions"]["governance_scopes"] == ["order-refund"]
    assert active["expansions"][0]["quality_baseline"] == {
        "previous": {"snapshot": quality_snapshot, "status": "complete"},
        "adopted": {
            "snapshot": current_quality["snapshot"],
            "status": "complete",
        },
    }
    change_dir = Path(expanded["CHANGE_DIR"])
    assert (change_dir / "tasks.md").is_file()
    assert (change_dir / "evidence").is_dir()


def test_change_expansion_can_adopt_only_a_changed_quality_baseline(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    started = start_change(tmp_path, "quality-refresh")
    original_file_snapshot = started["active_change"]["baseline"]["snapshot"]
    original_quality_snapshot = started["active_change"]["quality_baseline_snapshot"]

    quality_signal = tmp_path / ".semgrep/security/rule.yaml"
    quality_signal.parent.mkdir(parents=True)
    quality_signal.write_text("rules: []\n", encoding="utf-8")
    current_quality = scan_quality(tmp_path)["baseline"]
    expanded = expand_change(
        tmp_path,
        reason="Adopt the rescanned quality capabilities without changing file scope.",
    )

    active = expanded["active_change"]
    assert active["baseline"]["snapshot"] == original_file_snapshot
    assert active["quality_baseline_snapshot"] == current_quality["snapshot"]
    assert active["quality_baseline_snapshot"] != original_quality_snapshot
    assert active["expansions"][0]["additions"]["quality_baseline"] == [
        f"complete:{current_quality['snapshot']}"
    ]
    assert expanded["next_action"] == "design"
