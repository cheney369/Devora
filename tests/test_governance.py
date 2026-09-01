from __future__ import annotations

import os
from pathlib import Path

import pytest

from devora_cli.governance import (
    GovernanceError,
    complete_governance,
    conclude_finding,
    governance_status,
    record_clarification,
    record_control,
    record_finding,
    resolve_clarification,
    scan_governance,
    start_governance,
)
from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import ProjectStateError


def test_governance_persists_multi_round_technical_and_business_clarification(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "order-refund")
    record_clarification(
        tmp_path,
        "order-refund",
        "direct-database-update",
        category="technical_risk",
        observation="The refund handler updates payment rows directly.",
        question="Is this the approved transaction boundary?",
        impact="A wrong boundary can create partial financial state.",
        recommendation="Keep the current boundary as a legacy exception.",
    )
    record_clarification(
        tmp_path,
        "order-refund",
        "manual-approval-threshold",
        category="business_risk",
        observation="No confirmed automatic-refund threshold is present in code.",
        question="Which amount requires manual approval?",
        impact="An incorrect threshold can release company assets without approval.",
        recommendation="Treat the threshold as unknown until Finance confirms it.",
    )

    status = governance_status(tmp_path, "order-refund")["scope"]
    assert status["unresolved"] == [
        "direct-database-update",
        "manual-approval-threshold",
    ]
    assert status["calculated_readiness"] == "blocked"
    assert status["next_action"] == "clarify_or_conclude"
    with pytest.raises(
        GovernanceError, match="unresolved candidates or clarifications"
    ):
        complete_governance(tmp_path, "order-refund", readiness="limited")

    resolve_clarification(
        tmp_path,
        "order-refund",
        "direct-database-update",
        outcome="exception",
        answer="It is a known legacy boundary; do not refactor it in this task.",
    )
    resolve_clarification(
        tmp_path,
        "order-refund",
        "manual-approval-threshold",
        outcome="unknown",
        answer="Finance has not confirmed a threshold yet.",
    )
    with pytest.raises(GovernanceError, match="calculated as limited"):
        complete_governance(tmp_path, "order-refund", readiness="ready")

    completed = complete_governance(tmp_path, "order-refund", readiness="limited")[
        "scope"
    ]
    assert completed["status"] == "complete"
    assert completed["readiness"] == "limited"
    assert completed["unknown"] == ["manual-approval-threshold"]
    assert completed["next_action"] == "develop_with_controls"
    risks = (tmp_path / ".devora/context/risks.md").read_text(encoding="utf-8")
    assert "direct-database-update" in risks
    assert "Finance has not confirmed a threshold yet." in risks


def test_governance_readiness_is_local_and_new_questions_reopen_scope(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "order-module",
        category="knowledge",
        statement="Order behavior is implemented in the orders module.",
        evidence=["src/orders/service.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "order-module",
        outcome="fact",
        conclusion="The orders module owns order state transitions.",
    )
    complete_governance(tmp_path, "orders")
    start_governance(tmp_path, "marketing")

    scopes = governance_status(tmp_path)["scopes"]
    assert [(scope["name"], scope["readiness"]) for scope in scopes] == [
        ("marketing", None),
        ("orders", "ready"),
    ]
    record_clarification(
        tmp_path,
        "orders",
        "cancelled-state",
        category="knowledge",
        observation="Both CANCELLED and CLOSED appear in order records.",
        question="Which state represents a user cancellation?",
        impact="The wrong state changes downstream fulfillment behavior.",
        recommendation=None,
    )
    orders = governance_status(tmp_path, "orders")["scope"]
    assert orders["status"] == "in_progress"
    assert orders["readiness"] is None


def test_read_only_scan_inventories_structure_and_surfaces_risk_hints(
    tmp_path: Path,
) -> None:
    (tmp_path / "services/payments").mkdir(parents=True)
    (tmp_path / "db/migrations").mkdir(parents=True)
    (tmp_path / ".git").mkdir()
    (tmp_path / ".angular/cache/vite/deps").mkdir(parents=True)
    (tmp_path / "node_modules/pkg").mkdir(parents=True)
    (tmp_path / "package.json").write_text(
        '{"scripts":{"test":"vitest","build":"tsc"}}\n', encoding="utf-8"
    )
    refund = tmp_path / "services/payments/refund.ts"
    refund.write_text("export const refund = true;\n", encoding="utf-8")
    (tmp_path / "db/migrations/001.sql").write_text(
        "alter table orders add column refunded int;\n", encoding="utf-8"
    )
    (tmp_path / ".git/ignored.py").write_text("ignored = True\n", encoding="utf-8")
    (tmp_path / ".angular/cache/vite/deps/package.json").write_text(
        '{"name":"generated-cache"}\n', encoding="utf-8"
    )
    (tmp_path / "node_modules/pkg/index.js").write_text(
        "module.exports = {};\n", encoding="utf-8"
    )
    install(tmp_path, get_integration("codex"))

    first = scan_governance(tmp_path)

    assert first["file_count"] == 3
    assert refund.read_text(encoding="utf-8") == "export const refund = true;\n"
    assert first["truncated"] is False
    assert first["manifests"] == [{"path": "package.json", "kind": "node"}]
    assert {item["command"] for item in first["commands"]} == {
        "npm run build",
        "npm run test",
    }
    assert {item["name"] for item in first["languages"]} == {"SQL", "TypeScript"}
    assert {item["surface"] for item in first["risk_hints"]} >= {
        "payments-and-assets",
        "data-mutation",
    }
    assert first["module_candidates"] == [
        {
            "path": "services/payments",
            "scope_hint": "payments",
            "signals": ["workspace directory"],
            "evidence": ["services/payments/refund.ts"],
        }
    ]
    assert {item["path"] for item in first["knowledge_sources"]["risks"]} == {
        "db/migrations/001.sql",
        "services/payments/refund.ts",
    }
    project = (tmp_path / ".devora/project.md").read_text(encoding="utf-8")
    assert project.count("<!-- devora:governance-summary:start -->") == 1

    refund.write_text("export const refund = 'controlled';\n", encoding="utf-8")
    second = scan_governance(tmp_path)
    assert second["snapshot"] != first["snapshot"]
    project = (tmp_path / ".devora/project.md").read_text(encoding="utf-8")
    assert project.count("<!-- devora:governance-summary:start -->") == 1


def test_scan_routes_five_context_source_types_and_nested_modules(
    tmp_path: Path,
) -> None:
    files = {
        "README.md": "# Checkout\n",
        "CONTRIBUTING.md": "# Rules\n",
        "docs/architecture.md": "# Architecture\n",
        "openapi.yaml": "openapi: 3.1.0\n",
        "services/payments/package.json": '{"scripts":{"test":"vitest"}}\n',
        "services/payments/src/refund.ts": "export const refund = true;\n",
    }
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# Rules\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    install(tmp_path, get_integration("codex"))

    scan = scan_governance(tmp_path)

    sources = {
        target: {item["path"] for item in items}
        for target, items in scan["knowledge_sources"].items()
    }
    assert "README.md" in sources["product"]
    assert "services/payments/package.json" in sources["engineering"]
    assert {"docs/architecture.md", "openapi.yaml"} <= sources["architecture"]
    assert "CONTRIBUTING.md" in sources["rules"]
    assert "services/payments/src/refund.ts" in sources["risks"]
    assert scan["module_candidates"] == [
        {
            "path": "services/payments",
            "scope_hint": "payments",
            "signals": ["nested manifest", "workspace directory"],
            "evidence": [
                "services/payments/package.json",
                "services/payments/src/refund.ts",
            ],
        }
    ]
    assert scan["skipped_symlinks"] == []


def test_scan_detects_django_apps_and_deprioritizes_generated_noise(
    tmp_path: Path,
) -> None:
    files = {
        "manage.py": "def main(): pass\n",
        "shop/__init__.py": "",
        "shop/settings.py": (
            "INSTALLED_APPS = [\n"
            "    'django.contrib.contenttypes',\n"
            "    'shop.checkout',\n"
            "    'shop.payment.apps.PaymentConfig',\n"
            "]\n"
        ),
        "shop/checkout/__init__.py": "",
        "shop/checkout/service.py": "CHECKOUT = True\n",
        "shop/payment/__init__.py": "",
        "shop/payment/apps.py": (
            "from django.apps import AppConfig\n"
            "class PaymentConfig(AppConfig):\n"
            "    name = 'shop.payment'\n"
        ),
        "shop/payment/database.py": "MUTATES_BALANCE = True\n",
        "shop/payment/migrations/0001_initial.py": "MIGRATION = True\n",
        "shop/graphql/app/dataloaders/app.py": "NOT_AN_ENTRY_POINT = True\n",
        "tests/fixtures/app.py": "FIXTURE = True\n",
    }
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    install(tmp_path, get_integration("codex"))

    scan = scan_governance(tmp_path)

    modules = {item["path"]: item for item in scan["module_candidates"]}
    assert {"shop/checkout", "shop/payment"} <= set(modules)
    assert modules["shop/checkout"]["signals"] == ["django installed app"]
    assert modules["shop/payment"]["signals"] == [
        "django app configuration",
        "django installed app",
    ]
    assert scan["entry_points"] == ["manage.py"]
    assert scan["skipped_symlinks"] == []
    data_mutation = next(
        item for item in scan["risk_hints"] if item["surface"] == "data-mutation"
    )
    assert data_mutation["evidence"][0] == "shop/payment/database.py"
    risk_sources = [item["path"] for item in scan["knowledge_sources"]["risks"]]
    assert risk_sources.index("shop/payment/database.py") < risk_sources.index(
        "shop/payment/migrations/0001_initial.py"
    )


def test_project_profile_requires_all_five_context_targets(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    started = start_governance(tmp_path, "project", profile="project")["scope"]
    assert started["profile"] == "project"
    assert started["covered_targets"] == []
    assert started["missing_targets"] == [
        "architecture",
        "engineering",
        "product",
        "risks",
        "rules",
    ]
    assert started["next_action"] == "inspect_missing_context"
    assert start_governance(tmp_path, "project")["scope"]["profile"] == "project"
    with pytest.raises(GovernanceError, match="required context is covered"):
        complete_governance(tmp_path, "project")

    conclusions = (
        ("product-model", "knowledge", "product", "README.md", "Product intent."),
        (
            "engineering-workflow",
            "knowledge",
            "engineering",
            "pyproject.toml",
            "Engineering workflow.",
        ),
        (
            "architecture-boundary",
            "knowledge",
            "architecture",
            "src/service.py",
            "Architecture boundary.",
        ),
        ("project-rules", "knowledge", "rules", "AGENTS.md", "Project rules."),
        (
            "asset-risk",
            "business_risk",
            "risks",
            "src/payments.py",
            "Asset risk remains partly unknown.",
        ),
    )
    for finding_id, category, target, evidence, conclusion in conclusions:
        record_finding(
            tmp_path,
            "project",
            finding_id,
            category=category,
            statement=conclusion,
            evidence=[evidence],
            confidence="observed",
            target=target,
        )
        conclude_finding(
            tmp_path,
            "project",
            finding_id,
            outcome="unknown" if target == "risks" else "fact",
            conclusion=conclusion,
        )

    assessed = governance_status(tmp_path, "project")["scope"]
    assert assessed["covered_targets"] == [
        "architecture",
        "engineering",
        "product",
        "risks",
        "rules",
    ]
    assert assessed["missing_targets"] == []
    assert assessed["calculated_readiness"] == "limited"
    assert complete_governance(tmp_path, "project")["scope"]["readiness"] == "limited"


def test_profile_cannot_change_after_governance_evidence_exists(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "order-owner",
        category="knowledge",
        statement="Orders owns order state.",
        evidence=["src/orders.py"],
        confidence="observed",
        target="architecture",
    )

    with pytest.raises(GovernanceError, match="after evidence has been recorded"):
        start_governance(tmp_path, "orders", profile="module")


def test_conflicting_knowledge_blocks_until_a_correction_supersedes_it(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "cancel-state",
        category="knowledge",
        statement="CANCELLED is the terminal cancellation state.",
        evidence=["src/orders/state.py"],
        confidence="observed",
        target="product",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "cancel-state",
        outcome="fact",
        conclusion="CANCELLED is emitted for user cancellation.",
    )
    record_finding(
        tmp_path,
        "orders",
        "closed-state",
        category="knowledge",
        statement="CLOSED is the terminal cancellation state.",
        evidence=["docs/order-states.md"],
        confidence="observed",
        target="product",
        relations=[("conflicts_with", "cancel-state")],
    )
    conclude_finding(
        tmp_path,
        "orders",
        "closed-state",
        outcome="fact",
        conclusion="CLOSED is emitted for user cancellation.",
    )

    conflicted = governance_status(tmp_path, "orders")["scope"]
    assert conflicted["conflicts"] == ["cancel-state: closed-state"]
    assert conflicted["next_action"] == "resolve_knowledge_relations"
    with pytest.raises(GovernanceError, match="knowledge relations"):
        complete_governance(tmp_path, "orders")

    record_finding(
        tmp_path,
        "orders",
        "confirmed-cancel-state",
        category="knowledge",
        statement="CANCELLED is confirmed by the owning team.",
        evidence=["Order owner workshop"],
        confidence="observed",
        target="product",
        relations=[("supersedes", "closed-state")],
    )
    conclude_finding(
        tmp_path,
        "orders",
        "confirmed-cancel-state",
        outcome="corrected",
        conclusion="CANCELLED is the only user-cancellation state; CLOSED was stale documentation.",
    )
    completed = complete_governance(tmp_path, "orders")["scope"]
    assert completed["readiness"] == "ready"
    product = (tmp_path / ".devora/context/product.md").read_text(encoding="utf-8")
    assert "confirmed-cancel-state" in product
    assert "`closed-state`" not in product


def test_high_business_risk_requires_a_control_and_validation_baseline(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "payments")
    record_finding(
        tmp_path,
        "payments",
        "automatic-refund",
        category="business_risk",
        statement="Automatic refunds move company assets.",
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
        tmp_path,
        "payments",
        "automatic-refund",
        outcome="fact",
        conclusion="Automatic refunds are an L4 asset-moving operation.",
    )

    blocked = governance_status(tmp_path, "payments")["scope"]
    assert blocked["max_risk_level"] == "L4"
    assert blocked["missing_controls"] == ["automatic-refund"]
    with pytest.raises(GovernanceError, match="high-risk Findings have Controls"):
        complete_governance(tmp_path, "payments")

    controlled = record_control(
        tmp_path,
        "payments",
        "manual-approval",
        finding_id="automatic-refund",
        kind="approve",
        statement="Refunds at or above 500 CNY require Finance approval.",
        mandatory=True,
    )["scope"]
    assert controlled["missing_controls"] == []
    assert complete_governance(tmp_path, "payments")["scope"]["readiness"] == "ready"


def test_governance_completion_detects_business_file_drift(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    source = tmp_path / "src/orders.py"
    source.parent.mkdir()
    source.write_text("STATE = 'OPEN'\n", encoding="utf-8")
    start_governance(tmp_path, "orders")
    record_finding(
        tmp_path,
        "orders",
        "open-state",
        category="knowledge",
        statement="Orders begin OPEN.",
        evidence=["src/orders.py"],
        confidence="observed",
        target="product",
    )
    conclude_finding(
        tmp_path,
        "orders",
        "open-state",
        outcome="fact",
        conclusion="Orders begin in OPEN state.",
    )
    source.write_text("STATE = 'PENDING'\n", encoding="utf-8")

    with pytest.raises(GovernanceError, match="changed during Governance"):
        complete_governance(tmp_path, "orders")

    restarted = start_governance(tmp_path, "orders")["scope"]
    assert restarted["status"] == "in_progress"
    assert complete_governance(tmp_path, "orders")["scope"]["readiness"] == "ready"


def test_finding_can_be_clarified_written_to_context_and_auto_assessed(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("codex"))
    risks_path = tmp_path / ".devora/context/risks.md"
    risks_path.write_text(
        risks_path.read_text(encoding="utf-8") + "\nTeam-maintained note.\n",
        encoding="utf-8",
    )
    start_governance(tmp_path, "payments")
    observed = record_finding(
        tmp_path,
        "payments",
        "refund-threshold",
        category="business_risk",
        statement="Refund approval threshold is not represented in code.",
        evidence=["src/payments/refund.py", "Finance workshop 2026-08-27"],
        confidence="inferred",
    )["scope"]
    assert observed["candidates"] == ["refund-threshold"]
    assert observed["calculated_readiness"] == "blocked"

    record_clarification(
        tmp_path,
        "payments",
        "refund-threshold-question",
        finding_id="refund-threshold",
        category="business_risk",
        observation="No approval threshold is present in the refund handler.",
        question="Which refund amount requires approval?",
        impact="The wrong threshold can release assets without approval.",
        recommendation="Require approval at 500 CNY.",
    )
    resolved = resolve_clarification(
        tmp_path,
        "payments",
        "refund-threshold-question",
        outcome="rule",
        answer="Refunds at or above 500 CNY require Finance approval.",
    )["scope"]
    assert resolved["candidates"] == []
    assert resolved["unresolved"] == []
    assert resolved["calculated_readiness"] == "ready"

    completed = complete_governance(tmp_path, "payments")["scope"]
    assert completed["readiness"] == "ready"
    risks = risks_path.read_text(encoding="utf-8")
    assert "Team-maintained note." in risks
    assert risks.count("`refund-threshold` **RULE**") == 1
    assert "refund-threshold-question" not in risks


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_governance_refuses_to_write_context_through_a_symlink(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "payments")
    record_finding(
        tmp_path,
        "payments",
        "payment-risk",
        category="business_risk",
        statement="Payment execution can move assets.",
        evidence=["src/payments/service.py"],
        confidence="observed",
    )
    outside = tmp_path / "outside.md"
    outside.write_text("outside\n", encoding="utf-8")
    risks = tmp_path / ".devora/context/risks.md"
    risks.unlink()
    risks.symlink_to(outside)

    with pytest.raises(ProjectStateError, match="symlinked Governance context"):
        conclude_finding(
            tmp_path,
            "payments",
            "payment-risk",
            outcome="fact",
            conclusion="Payment execution requires asset controls.",
        )

    assert outside.read_text(encoding="utf-8") == "outside\n"
    status = governance_status(tmp_path, "payments")["scope"]
    assert status["candidates"] == ["payment-risk"]


def test_governance_rejects_duplicate_or_unbounded_identifiers(tmp_path: Path) -> None:
    install(tmp_path, get_integration("codex"))
    with pytest.raises(GovernanceError, match="lowercase kebab-case"):
        start_governance(tmp_path, "All Project")
    start_governance(tmp_path, "orders")
    record_clarification(
        tmp_path,
        "orders",
        "order-state",
        category="knowledge",
        observation="Two terminal states exist.",
        question="Which state is normative?",
        impact="New code may emit the wrong event.",
        recommendation=None,
    )
    with pytest.raises(GovernanceError, match="already exists"):
        record_clarification(
            tmp_path,
            "orders",
            "order-state",
            category="knowledge",
            observation="Changed observation.",
            question="Changed question?",
            impact="Changed impact.",
            recommendation=None,
        )
