"""Project test-capability discovery and reusable M5 quality policies."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from collections import defaultdict
from pathlib import Path
from typing import Any

from .scanner import EXCLUDED_DIRECTORIES, is_safe_internal_file_symlink

QUALITY_SCHEMA_VERSION = 1
MAX_QUALITY_FILES = 50_000
MAX_CONFIG_BYTES = 1_000_000

CHANGE_TYPES = {
    "general",
    "backend",
    "frontend",
    "api",
    "database",
    "authorization",
    "security",
    "dependency",
    "infrastructure",
    "cross-repository",
}
EXECUTION_MODES = {"automatic", "manual", "external"}
CHANGE_PROFILES = {"implementation", "validation-only", "governance-only"}

_PATH_CHANGE_TYPES = {
    "frontend": {"frontend", "ui", "web", "components", "pages", "views"},
    "api": {"api", "openapi", "graphql", "proto", "contracts"},
    "database": {"db", "database", "migration", "migrations", "schema", "sql"},
    "authorization": {"auth", "authorization", "permission", "permissions", "rbac"},
    "dependency": {
        "dependencies",
        "dependency",
        "package",
        "packages",
        "lock",
        "vendor",
    },
    "infrastructure": {
        "deploy",
        "deployment",
        "helm",
        "infra",
        "infrastructure",
        "k8s",
        "kubernetes",
        "terraform",
    },
}

_TYPE_CHECKS = {
    "general": (),
    "backend": ("unit-regression", "service-integration"),
    "frontend": (
        "frontend-component",
        "browser-behavior",
        "visual-regression",
        "accessibility-audit",
    ),
    "api": ("api-contract", "service-integration"),
    "database": (
        "database-migration-compatibility",
        "database-rollback",
    ),
    "authorization": ("authorization-negative",),
    "security": (
        "authorization-negative",
        "static-security-analysis",
        "dynamic-security-assessment",
    ),
    "dependency": ("dependency-vulnerability-audit",),
    "infrastructure": ("infrastructure-plan", "rollback-readiness"),
    "cross-repository": ("api-contract", "consumer-compatibility"),
}

_RISK_CHECKS = {
    "L1": (),
    "L2": ("unit-regression",),
    "L3": ("unit-regression", "manual-risk-review"),
    "L4": ("unit-regression", "manual-risk-review", "rollback-readiness"),
}

_CHECK_DEFINITIONS: dict[str, dict[str, str]] = {
    "unit-regression": {
        "kind": "unit",
        "check_type": "unit",
        "execution": "automatic",
        "capability": "unit",
    },
    "service-integration": {
        "kind": "integration",
        "check_type": "integration",
        "execution": "automatic",
        "capability": "integration",
    },
    "frontend-component": {
        "kind": "unit",
        "check_type": "component",
        "execution": "automatic",
        "capability": "component",
    },
    "browser-behavior": {
        "kind": "integration",
        "check_type": "browser",
        "execution": "automatic",
        "capability": "browser",
    },
    "visual-regression": {
        "kind": "manual",
        "check_type": "visual",
        "execution": "external",
        "capability": "visual",
    },
    "accessibility-audit": {
        "kind": "manual",
        "check_type": "accessibility",
        "execution": "external",
        "capability": "accessibility",
    },
    "api-contract": {
        "kind": "contract",
        "check_type": "contract",
        "execution": "automatic",
        "capability": "contract",
    },
    "consumer-compatibility": {
        "kind": "contract",
        "check_type": "cross-repository",
        "execution": "external",
        "capability": "contract",
    },
    "database-migration-compatibility": {
        "kind": "integration",
        "check_type": "database-compatibility",
        "execution": "automatic",
        "capability": "database",
    },
    "database-rollback": {
        "kind": "recovery",
        "check_type": "database-rollback",
        "execution": "automatic",
        "capability": "database",
    },
    "authorization-negative": {
        "kind": "security",
        "check_type": "authorization",
        "execution": "automatic",
        "capability": "security",
    },
    "dependency-vulnerability-audit": {
        "kind": "security",
        "check_type": "dependency",
        "execution": "external",
        "capability": "dependency",
    },
    "static-security-analysis": {
        "kind": "security",
        "check_type": "sast",
        "execution": "external",
        "capability": "sast",
    },
    "dynamic-security-assessment": {
        "kind": "security",
        "check_type": "dast",
        "execution": "external",
        "capability": "dast",
    },
    "infrastructure-plan": {
        "kind": "integration",
        "check_type": "infrastructure-plan",
        "execution": "automatic",
        "capability": "infrastructure",
    },
    "rollback-readiness": {
        "kind": "recovery",
        "check_type": "rollback",
        "execution": "manual",
        "capability": "recovery",
    },
    "manual-risk-review": {
        "kind": "manual",
        "check_type": "risk-review",
        "execution": "manual",
        "capability": "manual",
    },
}


def _tokens(value: str) -> set[str]:
    return {token for token in re.split(r"[^a-z0-9]+", value.lower()) if token}


def normalize_change_types(values: list[str]) -> list[str]:
    normalized = sorted({value.strip().lower() for value in values if value.strip()})
    unknown = set(normalized) - CHANGE_TYPES
    if unknown:
        raise ValueError(
            "Change type must be one of: " + ", ".join(sorted(CHANGE_TYPES))
        )
    return normalized


def infer_change_types(paths: list[str]) -> list[str]:
    inferred: set[str] = set()
    for path in paths:
        path_tokens = _tokens(path)
        for change_type, signals in _PATH_CHANGE_TYPES.items():
            if path_tokens & signals:
                inferred.add(change_type)
    if not inferred and paths:
        inferred.add("backend")
    return sorted(inferred or {"general"})


def _add_capability(
    capabilities: dict[str, dict[str, Any]],
    *,
    category: str,
    provider: str,
    evidence: str,
    command: str | None = None,
) -> None:
    capability_id = f"{category}:{provider}"
    item = capabilities.setdefault(
        capability_id,
        {
            "id": capability_id,
            "category": category,
            "provider": provider,
            "evidence": [],
            "commands": [],
        },
    )
    item["evidence"].append(evidence)
    if command:
        item["commands"].append(command)


def _inspect_package_json(
    path: Path, relative: str, capabilities: dict[str, dict[str, Any]]
) -> None:
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return
    if not isinstance(value, dict):
        return
    dependencies: set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        section = value.get(key, {})
        if isinstance(section, dict):
            dependencies.update(str(name).lower() for name in section)
    providers = (
        ("unit", "vitest", {"vitest"}),
        ("unit", "jest", {"jest"}),
        (
            "component",
            "storybook",
            {"storybook", "@storybook/react", "@storybook/vue3"},
        ),
        ("browser", "playwright", {"@playwright/test", "playwright"}),
        ("browser", "cypress", {"cypress"}),
        ("visual", "percy", {"@percy/cli", "@percy/playwright", "@percy/cypress"}),
        ("visual", "chromatic", {"chromatic"}),
        ("accessibility", "axe", {"axe-core", "jest-axe", "@axe-core/playwright"}),
        ("contract", "pact", {"@pact-foundation/pact"}),
        ("dependency", "snyk", {"snyk"}),
        ("sast", "semgrep", {"semgrep"}),
    )
    scripts = value.get("scripts", {})
    scripts = scripts if isinstance(scripts, dict) else {}
    for category, provider, names in providers:
        if dependencies & names:
            command = next(
                (
                    f"npm run {name}"
                    for name, body in scripts.items()
                    if isinstance(name, str)
                    and isinstance(body, str)
                    and provider in f"{name} {body}".lower()
                ),
                None,
            )
            _add_capability(
                capabilities,
                category=category,
                provider=provider,
                evidence=relative,
                command=command,
            )
    for name, body in scripts.items():
        if not isinstance(name, str) or not isinstance(body, str):
            continue
        combined = f"{name} {body}".lower()
        if any(token in combined for token in ("test", "spec", "check")):
            category = "integration" if "integration" in combined else "unit"
            _add_capability(
                capabilities,
                category=category,
                provider=f"npm-script-{name}",
                evidence=relative,
                command=f"npm run {name}",
            )


def _inspect_pyproject(
    path: Path, relative: str, capabilities: dict[str, dict[str, Any]]
) -> None:
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return
        value = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return
    encoded = repr(value).lower()
    for dependency, category, provider, command in (
        ("pytest", "unit", "pytest", "python -m pytest"),
        ("playwright", "browser", "playwright", "python -m pytest"),
        ("axe", "accessibility", "axe", None),
        ("pact", "contract", "pact", None),
        ("semgrep", "sast", "semgrep", "semgrep scan"),
        ("bandit", "sast", "bandit", "bandit -r ."),
        ("pip-audit", "dependency", "pip-audit", "pip-audit"),
    ):
        if dependency in encoded:
            _add_capability(
                capabilities,
                category=category,
                provider=provider,
                evidence=relative,
                command=command,
            )


def _inspect_github_workflow(
    path: Path, relative: str, capabilities: dict[str, dict[str, Any]]
) -> None:
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return
        content = path.read_text(encoding="utf-8").lower()
    except (OSError, UnicodeError):
        return
    if (
        "pytest" in content
        and "services:" in content
        and any(
            service in content for service in ("postgres", "mysql", "redis", "valkey")
        )
    ):
        _add_capability(
            capabilities,
            category="integration",
            provider="github-actions-services",
            evidence=relative,
        )
    if "semgrep" in content:
        _add_capability(
            capabilities,
            category="sast",
            provider="semgrep",
            evidence=relative,
        )


def inspect_quality_baseline(
    root: Path, *, max_files: int = MAX_QUALITY_FILES
) -> dict[str, Any]:
    """Detect declared project quality capabilities without executing project code."""
    root = root.expanduser().resolve()
    if max_files < 1:
        raise ValueError("quality scan max_files must be positive")
    digest = hashlib.sha256()
    capabilities: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    symlinks: list[str] = []
    file_count = 0
    truncated = False

    def on_error(error: OSError) -> None:
        if len(errors) < 20:
            errors.append(str(error))

    for current_raw, directory_names, file_names in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        current = Path(current_raw)
        retained: list[str] = []
        for name in sorted(directory_names):
            path = current / name
            if name in EXCLUDED_DIRECTORIES:
                continue
            if path.is_symlink():
                if len(symlinks) < 20:
                    symlinks.append(path.relative_to(root).as_posix())
                continue
            retained.append(name)
        directory_names[:] = retained
        for name in sorted(file_names):
            if file_count >= max_files:
                truncated = True
                directory_names[:] = []
                break
            path = current / name
            relative_path = path.relative_to(root)
            relative = relative_path.as_posix()
            if path.is_symlink():
                if is_safe_internal_file_symlink(root, path):
                    continue
                if len(symlinks) < 20:
                    symlinks.append(relative)
                continue
            try:
                stat = path.stat()
            except OSError as exc:
                if len(errors) < 20:
                    errors.append(f"{relative}: {exc}")
                continue
            if not path.is_file():
                continue
            file_count += 1
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(str(stat.st_size).encode("ascii"))
            digest.update(b"\0")
            digest.update(str(stat.st_mtime_ns).encode("ascii"))
            digest.update(b"\n")

            lower = relative.lower()
            tokens = _tokens(lower)
            if name == "package.json":
                _inspect_package_json(path, relative, capabilities)
            elif name == "pyproject.toml":
                _inspect_pyproject(path, relative, capabilities)
            if (
                len(relative_path.parts) >= 3
                and relative_path.parts[:2] == (".github", "workflows")
                and path.suffix.lower() in {".yml", ".yaml"}
            ):
                _inspect_github_workflow(path, relative, capabilities)
            elif name == "go.mod":
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="go-test",
                    evidence=relative,
                    command="go test ./...",
                )
            elif name == "Cargo.toml":
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="cargo-test",
                    evidence=relative,
                    command="cargo test",
                )
            elif name == "pom.xml":
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="maven-test",
                    evidence=relative,
                    command="mvn test",
                )
            elif name in {"build.gradle", "build.gradle.kts"}:
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="gradle-test",
                    evidence=relative,
                    command="gradle test",
                )
            elif name == "Package.swift":
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="swift-test",
                    evidence=relative,
                    command="swift test",
                )
            elif path.suffix.lower() in {".csproj", ".sln"}:
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="dotnet-test",
                    evidence=relative,
                    command="dotnet test",
                )
            if name in {"pytest.ini", "tox.ini"} or name.startswith("test_"):
                _add_capability(
                    capabilities,
                    category="unit",
                    provider="pytest",
                    evidence=relative,
                    command="python -m pytest",
                )
            if name.startswith("playwright.config"):
                _add_capability(
                    capabilities,
                    category="browser",
                    provider="playwright",
                    evidence=relative,
                )
                _add_capability(
                    capabilities,
                    category="visual",
                    provider="playwright-snapshots",
                    evidence=relative,
                )
            if name.startswith("cypress.config"):
                _add_capability(
                    capabilities,
                    category="browser",
                    provider="cypress",
                    evidence=relative,
                )
            if ".storybook" in relative_path.parts:
                _add_capability(
                    capabilities,
                    category="component",
                    provider="storybook",
                    evidence=relative,
                )
            if name.startswith("openapi.") or path.suffix.lower() in {
                ".proto",
                ".graphql",
            }:
                _add_capability(
                    capabilities,
                    category="contract",
                    provider="declared-contract",
                    evidence=relative,
                )
            if tokens & {"migration", "migrations"}:
                _add_capability(
                    capabilities,
                    category="database",
                    provider="migration-suite",
                    evidence=relative,
                )
            if lower == ".github/dependabot.yml" or lower == ".github/dependabot.yaml":
                _add_capability(
                    capabilities,
                    category="dependency",
                    provider="dependabot",
                    evidence=relative,
                )
            if name in {"package-lock.json", "npm-shrinkwrap.json"}:
                _add_capability(
                    capabilities,
                    category="dependency",
                    provider="npm-audit",
                    evidence=relative,
                    command="npm audit",
                )
            if "codeql" in lower:
                _add_capability(
                    capabilities, category="sast", provider="codeql", evidence=relative
                )
            if ".semgrep" in relative_path.parts and path.suffix.lower() in {
                ".yml",
                ".yaml",
            }:
                _add_capability(
                    capabilities,
                    category="sast",
                    provider="semgrep",
                    evidence=relative,
                    command="semgrep scan --config .semgrep",
                )
            if tokens & {"zap", "zaproxy"}:
                _add_capability(
                    capabilities,
                    category="dast",
                    provider="owasp-zap",
                    evidence=relative,
                )
            if path.suffix.lower() in {".tf", ".tfvars"}:
                _add_capability(
                    capabilities,
                    category="infrastructure",
                    provider="terraform",
                    evidence=relative,
                    command="terraform plan",
                )
        if truncated:
            break

    for item in capabilities.values():
        item["evidence"] = sorted(set(item["evidence"]))[:50]
        item["commands"] = sorted(set(item["commands"]))[:20]
    capabilities = dict(sorted(capabilities.items()))
    capability_digest = hashlib.sha256(
        json.dumps(
            capabilities,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    present = {item["category"] for item in capabilities.values()}
    standard = {
        "unit",
        "integration",
        "component",
        "browser",
        "visual",
        "accessibility",
        "contract",
        "database",
        "dependency",
        "sast",
        "dast",
    }
    return {
        "quality_schema_version": QUALITY_SCHEMA_VERSION,
        "snapshot": digest.hexdigest(),
        "capability_digest": capability_digest,
        "status": "complete"
        if not truncated and not errors and not symlinks
        else "limited",
        "file_count": file_count,
        "truncated": truncated,
        "max_files": max_files,
        "capabilities": capabilities,
        "categories": sorted(present),
        "gaps": sorted(standard - present),
        "skipped_symlinks": sorted(symlinks),
        "errors": errors,
    }


def baseline_providers(baseline: object, category: str) -> list[str]:
    if not isinstance(baseline, dict):
        return []
    capabilities = baseline.get("capabilities", {})
    if not isinstance(capabilities, dict):
        return []
    return sorted(
        {
            item["provider"]
            for item in capabilities.values()
            if isinstance(item, dict)
            and item.get("category") == category
            and isinstance(item.get("provider"), str)
        }
    )


def build_policy_matrix(
    *,
    change_types: list[str],
    risk_level: str,
    baseline: object,
    profile: str = "implementation",
) -> dict[str, dict[str, Any]]:
    """Build the minimum reusable validation matrix for a Change."""
    if profile not in CHANGE_PROFILES:
        raise ValueError(
            "Change profile must be one of: " + ", ".join(sorted(CHANGE_PROFILES))
        )
    if profile == "governance-only":
        return {}
    selected = normalize_change_types(change_types)
    requirements: dict[str, set[str]] = defaultdict(set)
    for change_type in selected:
        for check_id in _TYPE_CHECKS[change_type]:
            requirements[check_id].add(f"change-type:{change_type}")

    # A discovered unit capability becomes the default regression floor without
    # forcing an empty or documentation-only project to invent a test command.
    if baseline_providers(baseline, "unit"):
        requirements["unit-regression"].add("quality-baseline:unit")
    dependency_capable = bool(baseline_providers(baseline, "dependency"))
    if "security" in selected:
        requirements["dependency-vulnerability-audit"].add("change-type:security")
    if dependency_capable and risk_level in {"L3", "L4"}:
        requirements["dependency-vulnerability-audit"].add(f"risk-policy:{risk_level}")
    if risk_level not in _RISK_CHECKS:
        raise ValueError(f"Unsupported Change risk level: {risk_level}")
    for check_id in _RISK_CHECKS[risk_level]:
        requirements[check_id].add(f"risk-policy:{risk_level}")
    if risk_level in {"L3", "L4"} and (
        set(selected) & {"api", "authorization", "security", "frontend"}
        or baseline_providers(baseline, "sast")
    ):
        requirements["static-security-analysis"].add(f"risk-policy:{risk_level}")
    if risk_level == "L4" and set(selected) & {
        "api",
        "authorization",
        "security",
        "frontend",
    }:
        requirements["dynamic-security-assessment"].add("risk-policy:L4")

    matrix: dict[str, dict[str, Any]] = {}
    for check_id, sources in sorted(requirements.items()):
        definition = _CHECK_DEFINITIONS[check_id]
        capability = definition["capability"]
        providers = baseline_providers(baseline, capability)
        available = definition["execution"] == "manual" or bool(providers)
        matrix[check_id] = {
            "kind": definition["kind"],
            "check_type": definition["check_type"],
            "execution": definition["execution"],
            "providers": providers,
            "available": available,
            "required": True,
            "sources": sorted(sources),
            "risk_links": [],
            "control_links": [],
            "target_paths": [],
            "result": None,
            "command": None,
            "environment": None,
            "provider": providers[0] if len(providers) == 1 else None,
            "evidence": [],
            "artifact_refs": [],
            "updated_at": None,
        }
    return matrix


def quality_overview(state: dict[str, Any]) -> dict[str, Any]:
    quality = state.get("quality", {})
    baseline = quality.get("baseline") if isinstance(quality, dict) else None
    return {
        "quality_schema_version": QUALITY_SCHEMA_VERSION,
        "baseline": baseline,
        "has_baseline": isinstance(baseline, dict),
    }
