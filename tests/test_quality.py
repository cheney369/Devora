from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from devora_cli.continuity import (
    record_contract,
    register_repository,
    set_contract_status,
)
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
    complete_stage,
    record_validation,
    release_readiness,
    scan_quality,
    setup_stage,
    start_change,
)
from devora_cli.quality import build_policy_matrix, inspect_quality_baseline


def _write(root: Path, relative: str, content: str = "fixture\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_l1_l4_risk_policies_have_distinct_minimum_requirements() -> None:
    requirements = {
        level: set(
            build_policy_matrix(
                change_types=["general"], risk_level=level, baseline=None
            )
        )
        for level in ("L1", "L2", "L3", "L4")
    }

    assert requirements["L1"] == set()
    assert requirements["L2"] == {"unit-regression"}
    assert requirements["L3"] == {"unit-regression", "manual-risk-review"}
    assert requirements["L4"] == {
        "unit-regression",
        "manual-risk-review",
        "rollback-readiness",
    }


def test_quality_scan_builds_a_cross_stack_capability_baseline(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='fixture'\nversion='0.1.0'\n"
        "[project.optional-dependencies]\ntest=['pytest', 'semgrep', 'pip-audit']\n",
    )
    _write(
        tmp_path,
        "package.json",
        json.dumps(
            {
                "scripts": {"test:e2e": "playwright test"},
                "devDependencies": {
                    "@playwright/test": "1.0.0",
                    "@storybook/react": "1.0.0",
                    "@axe-core/playwright": "1.0.0",
                    "@percy/playwright": "1.0.0",
                    "@pact-foundation/pact": "1.0.0",
                },
            }
        ),
    )
    for path in (
        ".storybook/main.ts",
        "playwright.config.ts",
        "openapi.yaml",
        "db/migrations/001.sql",
        ".github/dependabot.yml",
        ".github/workflows/codeql.yml",
        "security/zap.yaml",
        "infra/main.tf",
        "services/catalog/go.mod",
    ):
        _write(tmp_path, path)
    install(tmp_path, get_integration("codex"))

    baseline = scan_quality(tmp_path)["baseline"]

    assert baseline["status"] == "complete"
    assert {
        "unit",
        "component",
        "browser",
        "visual",
        "accessibility",
        "contract",
        "database",
        "dependency",
        "sast",
        "dast",
        "infrastructure",
    } <= set(baseline["categories"])
    assert baseline["capabilities"]["browser:playwright"]["commands"] == [
        "npm run test:e2e"
    ]
    assert baseline["capabilities"]["unit:go-test"]["commands"] == ["go test ./..."]


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_quality_scan_accepts_internal_rule_links_and_detects_ci_services(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='fixture'\nversion='0.1.0'\n"
        "[project.optional-dependencies]\ntest=['pytest']\n",
    )
    _write(tmp_path, "AGENTS.md", "# Rules\n")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    _write(tmp_path, ".semgrep/security/no-secret.yaml", "rules: []\n")
    _write(
        tmp_path,
        ".github/workflows/tests.yml",
        "jobs:\n"
        "  tests:\n"
        "    services:\n"
        "      postgres:\n"
        "        image: postgres:15\n"
        "    steps:\n"
        "      - run: pytest\n",
    )
    install(tmp_path, get_integration("codex"))

    baseline = scan_quality(tmp_path)["baseline"]

    assert baseline["status"] == "complete"
    assert baseline["skipped_symlinks"] == []
    assert {"unit", "integration", "sast"} <= set(baseline["categories"])
    assert baseline["capabilities"]["sast:semgrep"]["commands"] == [
        "semgrep scan --config .semgrep"
    ]
    assert (
        ".github/workflows/tests.yml"
        in baseline["capabilities"]["integration:github-actions-services"]["evidence"]
    )


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_quality_scan_keeps_external_symlink_as_a_limitation(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("VALUE = 1\n", encoding="utf-8")
    (project / "linked.py").symlink_to(outside)

    baseline = inspect_quality_baseline(project)

    assert baseline["status"] == "limited"
    assert baseline["skipped_symlinks"] == ["linked.py"]


def test_change_types_create_distinct_minimum_matrices_and_release_exports(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "package.json",
        json.dumps(
            {
                "scripts": {"test": "vitest", "test:e2e": "playwright test"},
                "devDependencies": {
                    "vitest": "1.0.0",
                    "@playwright/test": "1.0.0",
                    "@storybook/react": "1.0.0",
                    "@axe-core/playwright": "1.0.0",
                    "@percy/playwright": "1.0.0",
                },
            }
        ),
    )
    target = _write(tmp_path, "web/app.ts", "export const value = 1;\n")
    _write(tmp_path, ".storybook/main.ts")
    _write(tmp_path, "playwright.config.ts")
    _write(tmp_path, "api/openapi.yaml")
    _write(tmp_path, "db/migrations/001.sql")
    _write(tmp_path, "services/auth/policy.ts")
    install(tmp_path, get_integration("codex"))
    scan_quality(tmp_path)
    register_repository(tmp_path, "fixture-api", location=".", role="producer")
    register_repository(tmp_path, "fixture-web", location="web", role="consumer")

    started = start_change(
        tmp_path,
        "cross-stack-check",
        allowed_paths=["web", "api", "db", "services/auth"],
        excluded_paths=["services/auth/legacy.ts"],
        change_types=[
            "frontend",
            "api",
            "database",
            "authorization",
            "cross-repository",
        ],
    )
    required = set(started["quality"]["required"])
    assert {
        "unit-regression",
        "frontend-component",
        "browser-behavior",
        "visual-regression",
        "accessibility-audit",
        "api-contract",
        "consumer-compatibility",
        "database-migration-compatibility",
        "database-rollback",
        "authorization-negative",
    } <= required
    record_contract(
        tmp_path,
        "fixture-contract",
        producer="fixture-api",
        consumers=["fixture-web"],
        kind="api",
        version="1.0.0",
        source="api/openapi.yaml",
    )
    set_contract_status(
        tmp_path,
        "fixture-contract",
        status="confirmed",
        evidence="Fixture producer and consumer approved the contract.",
        actor="fixture-review",
    )

    target.write_text("export const value = 2;\n", encoding="utf-8")
    report = _write(tmp_path, "web/quality-report.json", "{}\n")
    for check_id, check in started["active_change"]["validation_matrix"].items():
        record_validation(
            tmp_path,
            check_id,
            result="passed",
            evidence=[f"{check_id} passed."],
            command="quality tool run" if check["execution"] == "automatic" else None,
            execution=check["execution"],
            provider="fixture-quality-service"
            if check["execution"] == "external"
            else None,
            target_paths=["web/app.ts"],
            artifact_refs=[report.relative_to(tmp_path).as_posix()],
        )

    gate = release_readiness(tmp_path)
    assert gate["release_gate"]["decision"] == "ready"
    assert Path(gate["release_json"]).is_file()
    assert Path(gate["release_markdown"]).is_file()
    assert gate["release_gate"]["executions"]["external"]

    covered = record_validation(
        tmp_path,
        "extra-scan",
        result="passed",
        evidence=["Read-only coverage may extend beyond mutation scope."],
        target_paths=["unrelated/file.py"],
    )
    assert covered["active_change"]["validation_matrix"]["extra-scan"][
        "target_paths"
    ] == ["unrelated/file.py"]


def test_security_change_requires_dependency_vulnerability_gate_when_detected(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "package.json", '{"name":"fixture","version":"1.0.0"}')
    _write(tmp_path, "package-lock.json", '{"lockfileVersion":3}')
    _write(tmp_path, "src/auth.ts")
    install(tmp_path, get_integration("codex"))
    scan_quality(tmp_path)

    started = start_change(
        tmp_path,
        "secure-session",
        allowed_paths=["src"],
        change_types=["security"],
    )

    check = started["active_change"]["validation_matrix"][
        "dependency-vulnerability-audit"
    ]
    assert check["required"] is True
    assert check["providers"] == ["npm-audit"]
    assert (
        "validation:dependency-vulnerability-audit"
        in started["release_gate"]["blockers"]
    )
    with pytest.raises(ProjectStateError, match="cannot be not applicable"):
        record_validation(
            tmp_path,
            "dependency-vulnerability-audit",
            result="not_applicable",
            evidence=["Dependencies exist, so this gate cannot be skipped."],
        )


def test_governance_only_profile_does_not_invent_implementation_checks(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='fixture'\nversion='0.1.0'\n"
        "[project.optional-dependencies]\ntest=['pytest']\n",
    )
    install(tmp_path, get_integration("codex"))
    scan_quality(tmp_path)

    started = start_change(
        tmp_path,
        "clarify-ownership",
        profile="governance-only",
        change_types=["backend"],
    )

    assert started["active_change"]["profile"] == "governance-only"
    assert started["active_change"]["workflow"] == "tracked"
    assert started["active_change"]["validation_matrix"] == {}


def test_validation_only_profile_supports_explicit_not_applicable(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "web/app.ts")
    install(tmp_path, get_integration("codex"))
    start_change(
        tmp_path,
        "assess-current-ui",
        profile="validation-only",
        excluded_paths=["web"],
        change_types=["frontend"],
    )

    value = record_validation(
        tmp_path,
        "visual-regression",
        result="not_applicable",
        evidence=["No approved visual baseline exists for this assessment."],
        execution="external",
        target_paths=["web/app.ts"],
    )

    assert value["active_change"]["profile"] == "validation-only"
    assert value["quality"]["not_applicable"] == ["visual-regression"]


def test_failed_validation_can_reach_review_changes_required(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/app.py")
    install(tmp_path, get_integration("codex"))
    start_change(
        tmp_path,
        "validate-release",
        profile="validation-only",
        excluded_paths=["src"],
    )
    record_validation(
        tmp_path,
        "focused-regression",
        result="failed",
        evidence=["A reproducible regression remains."],
        target_paths=["src/app.py"],
    )

    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")
    setup_stage(tmp_path, "build")
    completed = complete_stage(tmp_path, "build")
    assert completed["active_change"]["stages"]["build"] == "complete"

    setup_stage(tmp_path, "review")
    reviewed = complete_stage(tmp_path, "review", result="changes_required")
    assert reviewed["active_change"]["stages"]["review"] == "changes_required"
    assert reviewed["release_gate"]["decision"] == "blocked"

    setup_stage(tmp_path, "review")
    with pytest.raises(ProjectStateError, match="validation is failed"):
        complete_stage(tmp_path, "review", result="approved")


def test_read_only_profiles_reject_business_file_mutation(tmp_path: Path) -> None:
    target = _write(tmp_path, "src/app.py", "VALUE = 1\n")
    install(tmp_path, get_integration("codex"))
    start_change(
        tmp_path,
        "read-only-assessment",
        profile="validation-only",
        allowed_paths=["src"],
    )
    target.write_text("VALUE = 2\n", encoding="utf-8")

    gate = release_readiness(tmp_path)["release_gate"]

    assert gate["scope_status"] == "violated"
    assert "scope:violated" in gate["blockers"]


def test_l4_security_change_needs_more_than_unit_tests_and_links_evidence(
    tmp_path: Path,
) -> None:
    target = _write(tmp_path, "services/auth/policy.py", "ALLOW = False\n")
    report = _write(tmp_path, "services/auth/security-report.json", "{}\n")
    _write(
        tmp_path,
        "pyproject.toml",
        "[project]\nname='fixture'\nversion='0.1.0'\n"
        "[project.optional-dependencies]\ntest=['pytest']\n",
    )
    install(tmp_path, get_integration("codex"))
    start_governance(tmp_path, "authorization")
    record_finding(
        tmp_path,
        "authorization",
        "admin-boundary",
        category="technical_risk",
        statement="Authorization changes can grant administrative access.",
        evidence=["services/auth/policy.py"],
        confidence="observed",
        target="risks",
        risk_level="L4",
        validation_requirements=["authorization-deny"],
    )
    conclude_finding(
        tmp_path,
        "authorization",
        "admin-boundary",
        outcome="rule",
        conclusion="Every privileged path must deny an unprivileged fixture.",
    )
    record_control(
        tmp_path,
        "authorization",
        "deny-fixture",
        finding_id="admin-boundary",
        kind="detect",
        statement="Run the negative authorization fixture before release.",
    )
    complete_governance(tmp_path, "authorization")
    scan_quality(tmp_path)
    started = start_change(
        tmp_path,
        "tighten-admin-policy",
        governance_scopes=["authorization"],
        allowed_paths=["services/auth"],
        change_types=["authorization"],
    )
    assert started["active_change"]["risk_level"] == "L4"
    assert {
        "unit-regression",
        "authorization-deny",
        "authorization-negative",
        "static-security-analysis",
        "dynamic-security-assessment",
        "manual-risk-review",
        "rollback-readiness",
    } <= set(started["quality"]["required"])

    record_validation(
        tmp_path,
        "unit-regression",
        result="passed",
        evidence=["Unit suite passed."],
        command="python -m pytest",
    )
    assert release_readiness(tmp_path)["release_gate"]["decision"] == "pending"

    target.write_text("ALLOW = 'admins-only'\n", encoding="utf-8")
    state_matrix = started["active_change"]["validation_matrix"]
    for check_id, check in state_matrix.items():
        if check_id == "unit-regression":
            continue
        is_security = check["kind"] == "security"
        record_validation(
            tmp_path,
            check_id,
            result="passed",
            evidence=[f"{check_id} passed."],
            command="run isolated check" if check["execution"] == "automatic" else None,
            execution=check["execution"],
            provider="security-lab" if check["execution"] == "external" else None,
            target_paths=["services/auth/policy.py"],
            risk_links=["authorization/admin-boundary"] if is_security else None,
            control_links=["authorization/deny-fixture"] if is_security else None,
            artifact_refs=[report.relative_to(tmp_path).as_posix()]
            if is_security
            else None,
        )

    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")
    setup_stage(tmp_path, "build")
    complete_stage(tmp_path, "build")
    setup_stage(tmp_path, "review")
    complete_stage(tmp_path, "review", result="awaiting_human")
    awaiting = release_readiness(tmp_path)["release_gate"]
    assert awaiting["decision"] == "awaiting_approval"
    assert "review:explicit-approval" in awaiting["blockers"]

    setup_stage(tmp_path, "review")
    complete_stage(tmp_path, "review", result="approved")
    ready = release_readiness(tmp_path)["release_gate"]
    assert ready["decision"] == "ready"
    linked = {item["id"]: item for item in ready["security_results"]}
    assert linked["authorization-deny"]["risk_links"] == [
        "authorization/admin-boundary"
    ]
    assert linked["authorization-deny"]["control_links"] == [
        "authorization/deny-fixture"
    ]
    assert linked["authorization-deny"]["target_paths"] == ["services/auth/policy.py"]


def test_unavailable_external_security_check_is_blocked_not_passed(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "services/api/app.py")
    install(tmp_path, get_integration("codex"))
    start_change(
        tmp_path,
        "security-check",
        allowed_paths=["services/api"],
        change_types=["security"],
    )
    blocked = record_validation(
        tmp_path,
        "dynamic-security-assessment",
        result="blocked",
        evidence=["No isolated DAST environment is available."],
        execution="external",
        target_paths=["services/api/app.py"],
    )
    assert blocked["quality"]["status"] == "blocked"
    assert "dynamic-security-assessment" in blocked["quality"]["unavailable"]
    assert release_readiness(tmp_path)["release_gate"]["decision"] == "blocked"
