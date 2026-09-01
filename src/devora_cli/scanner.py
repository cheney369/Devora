"""Read-only project inventory used by Devora Governance."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tomllib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SCAN_SCHEMA_VERSION = 2
DEFAULT_MAX_FILES = 50_000
MAX_MANIFEST_BYTES = 1_000_000
MAX_SOURCE_CANDIDATES_PER_TARGET = 200
MAX_MODULE_CANDIDATES = 200

EXCLUDED_DIRECTORIES = {
    ".devora",
    ".git",
    ".hg",
    ".svn",
    ".venv",
    ".cache",
    ".angular",
    ".gradle",
    ".idea",
    ".mypy_cache",
    ".next",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "target",
    "vendor",
    "venv",
}

LANGUAGE_SUFFIXES = {
    ".c": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cs": "C#",
    ".css": "CSS",
    ".dart": "Dart",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".go": "Go",
    ".h": "C/C++ Header",
    ".hpp": "C++ Header",
    ".html": "HTML",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript JSX",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".php": "PHP",
    ".py": "Python",
    ".rb": "Ruby",
    ".rs": "Rust",
    ".scala": "Scala",
    ".sh": "Shell",
    ".sql": "SQL",
    ".swift": "Swift",
    ".ts": "TypeScript",
    ".tsx": "TypeScript JSX",
    ".vue": "Vue",
}

MANIFEST_NAMES = {
    "Cargo.toml": "rust",
    "Gemfile": "ruby",
    "Package.swift": "swift",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle",
    "composer.json": "php",
    "docker-compose.yml": "containers",
    "docker-compose.yaml": "containers",
    "go.mod": "go",
    "go.work": "go-workspace",
    "mix.exs": "elixir",
    "package.json": "node",
    "pnpm-workspace.yaml": "node-workspace",
    "pom.xml": "maven",
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "settings.gradle": "gradle-workspace",
    "settings.gradle.kts": "gradle-workspace",
}

WORKSPACE_CONTAINERS = {"apps", "libs", "modules", "packages", "services"}
DOCUMENT_SUFFIXES = {".adoc", ".md", ".rst", ".txt"}
PRODUCT_SOURCE_NAMES = {
    "product.md",
    "prd.md",
    "readme.md",
    "requirements.md",
}
PRODUCT_SOURCE_TOKENS = {
    "business",
    "domain",
    "prd",
    "product",
    "requirement",
    "requirements",
}
ARCHITECTURE_SOURCE_NAMES = {
    "architecture.md",
    "docker-compose.yaml",
    "docker-compose.yml",
    "openapi.json",
    "openapi.yaml",
    "openapi.yml",
}
ARCHITECTURE_SOURCE_SUFFIXES = {".graphql", ".proto"}
ARCHITECTURE_SOURCE_TOKENS = {
    "adr",
    "architecture",
    "decisions",
    "infrastructure",
    "openapi",
    "schema",
}
RULE_SOURCE_NAMES = {
    ".editorconfig",
    "agents.md",
    "claude.md",
    "codeowners",
    "contributing.md",
    "eslint.config.js",
    "eslint.config.mjs",
    "ruff.toml",
}
RULE_SOURCE_TOKENS = {"conventions", "guidelines", "policies", "standards"}
ENGINEERING_SOURCE_NAMES = {
    "justfile",
    "makefile",
    "package-lock.json",
    "pnpm-lock.yaml",
    "poetry.lock",
    "tox.ini",
    "uv.lock",
    "yarn.lock",
}

ENTRY_POINT_NAMES = {
    "app.py",
    "main.go",
    "main.py",
    "main.rs",
    "manage.py",
    "server.js",
    "server.ts",
}
ENTRY_POINT_EXCLUDED_TOKENS = {
    "example",
    "examples",
    "fixture",
    "fixtures",
    "sample",
    "samples",
    "test",
    "tests",
}

RISK_SURFACES = (
    (
        "business_risk",
        "payments-and-assets",
        {
            "billing",
            "checkout",
            "invoice",
            "payment",
            "payments",
            "refund",
            "refunds",
            "wallet",
        },
        "Paths suggest payment or asset-moving behavior that may require business controls.",
    ),
    (
        "business_risk",
        "privacy-and-rights",
        {"consent", "gdpr", "personal", "pii", "privacy"},
        "Paths suggest privacy, consent, or user-rights behavior.",
    ),
    (
        "business_risk",
        "pricing-and-inventory",
        {"discount", "inventory", "price", "pricing", "stock"},
        "Paths suggest pricing or inventory behavior with business impact.",
    ),
    (
        "technical_risk",
        "authorization",
        {"acl", "auth", "oauth", "permission", "permissions", "rbac"},
        "Paths suggest authentication or authorization boundaries.",
    ),
    (
        "technical_risk",
        "data-mutation",
        {"database", "db", "migration", "migrations", "schema", "sql"},
        "Paths suggest persistent data or schema mutation.",
    ),
    (
        "technical_risk",
        "infrastructure-and-production",
        {
            "deploy",
            "deployment",
            "helm",
            "k8s",
            "kubernetes",
            "prod",
            "production",
            "terraform",
        },
        "Paths suggest infrastructure or production-operation boundaries.",
    ),
)


def _path_tokens(relative: Path) -> set[str]:
    return {
        token
        for part in relative.parts
        for token in re.split(r"[^a-z0-9]+", part.lower())
        if token
    }


def _top_level_area(relative: Path) -> str:
    return relative.parts[0] if len(relative.parts) > 1 else "project-root"


def _manifest_commands(path: Path, relative: str) -> list[dict[str, str]]:
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            return []
        if path.name == "package.json":
            value = json.loads(path.read_text(encoding="utf-8"))
            scripts = value.get("scripts", {}) if isinstance(value, dict) else {}
            if not isinstance(scripts, dict):
                return []
            return [
                {
                    "purpose": str(name),
                    "command": f"npm run {name}",
                    "evidence": relative,
                }
                for name in sorted(scripts)
                if isinstance(name, str) and isinstance(scripts[name], str)
            ]
        if path.name == "pyproject.toml":
            value = tomllib.loads(path.read_text(encoding="utf-8"))
            project = value.get("project", {}) if isinstance(value, dict) else {}
            scripts = project.get("scripts", {}) if isinstance(project, dict) else {}
            if not isinstance(scripts, dict):
                return []
            return [
                {
                    "purpose": f"entry:{name}",
                    "command": str(name),
                    "evidence": relative,
                }
                for name in sorted(scripts)
                if isinstance(name, str) and isinstance(scripts[name], str)
            ]
    except (OSError, UnicodeError, json.JSONDecodeError, tomllib.TOMLDecodeError):
        return []
    return []


def _source_signals(
    relative: Path, *, manifest_kind: str | None, risk_surfaces: list[str]
) -> dict[str, set[str]]:
    """Route promising files to context targets without asserting their meaning."""
    name = relative.name.lower()
    tokens = _path_tokens(relative)
    suffix = relative.suffix.lower()
    signals: dict[str, set[str]] = defaultdict(set)

    if manifest_kind:
        signals["engineering"].add(f"{manifest_kind} manifest")
    if name in ENGINEERING_SOURCE_NAMES or ".github" in relative.parts:
        signals["engineering"].add("build, dependency, test, or CI configuration")
    if name in PRODUCT_SOURCE_NAMES or (
        suffix in DOCUMENT_SUFFIXES and tokens & PRODUCT_SOURCE_TOKENS
    ):
        signals["product"].add("product, requirement, or domain documentation")
    if (
        name in ARCHITECTURE_SOURCE_NAMES
        or suffix in ARCHITECTURE_SOURCE_SUFFIXES
        or (suffix in DOCUMENT_SUFFIXES and tokens & ARCHITECTURE_SOURCE_TOKENS)
    ):
        signals["architecture"].add("architecture, contract, or decision evidence")
    if name in RULE_SOURCE_NAMES or (
        suffix in DOCUMENT_SUFFIXES and tokens & RULE_SOURCE_TOKENS
    ):
        signals["rules"].add("project or organization guidance")
    for surface in risk_surfaces:
        signals["risks"].add(f"path signal: {surface}")
    return signals


def _scope_hint(path: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", Path(path).name.lower()).strip("-")
    return normalized or "module"


def _is_entry_point(relative: Path) -> bool:
    tokens = _path_tokens(relative)
    if tokens & ENTRY_POINT_EXCLUDED_TOKENS:
        return False
    name = relative.name
    if name in {"index.js", "index.ts"}:
        return len(relative.parts) <= 3
    if name not in ENTRY_POINT_NAMES:
        return False
    if name == "manage.py":
        return len(relative.parts) <= 2
    if len(relative.parts) <= 3:
        return True
    return (
        relative.parts[0].lower() in WORKSPACE_CONTAINERS and len(relative.parts) <= 5
    )


def _is_generated_migration(path: str | Path) -> bool:
    relative = Path(path)
    return (
        "migrations" in {part.lower() for part in relative.parts[:-1]}
        and relative.suffix.lower() in {".py", ".sql"}
        and (relative.stem[:1].isdigit() or relative.stem == "__init__")
    )


def _risk_candidate_key(path: str) -> tuple[int, str]:
    tokens = _path_tokens(Path(path))
    if _is_generated_migration(path):
        return (2, path)
    if tokens & ENTRY_POINT_EXCLUDED_TOKENS:
        return (1, path)
    return (0, path)


def _django_installed_app_paths(path: Path, root: Path) -> list[str]:
    """Extract local INSTALLED_APPS entries without importing project code."""
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            return []
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, SyntaxError):
        return []

    values: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        else:
            targets = [node.target]
            value = node.value
        if not any(
            isinstance(target, ast.Name) and target.id == "INSTALLED_APPS"
            for target in targets
        ):
            continue
        values.update(
            item.value
            for item in ast.walk(value)
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        )

    modules: set[str] = set()
    for value in values:
        parts = value.split(".")
        for length in range(len(parts), 0, -1):
            candidate = root.joinpath(*parts[:length])
            if (
                candidate.is_dir()
                and not candidate.is_symlink()
                and (candidate / "__init__.py").is_file()
            ):
                modules.add(candidate.relative_to(root).as_posix())
                break
    return sorted(modules)


def _is_django_app_config(path: Path) -> bool:
    try:
        return (
            path.stat().st_size <= MAX_MANIFEST_BYTES
            and "AppConfig" in path.read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError):
        return False


def is_safe_internal_file_symlink(root: Path, path: Path) -> bool:
    """Return whether a file link resolves to a scanned file inside the project."""
    try:
        target = path.resolve(strict=True)
        relative = target.relative_to(root)
    except (OSError, ValueError):
        return False
    return target.is_file() and not set(relative.parts) & EXCLUDED_DIRECTORIES


def inspect_project(
    root: Path,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    excluded_paths: set[str] | None = None,
) -> dict[str, Any]:
    """Return a bounded, read-only inventory without following symlinks."""
    root = root.expanduser().resolve()
    if max_files < 1:
        raise ValueError("scan max_files must be positive")

    digest = hashlib.sha256()
    language_counts: Counter[str] = Counter()
    area_counts: Counter[str] = Counter()
    manifests: list[dict[str, str]] = []
    commands: list[dict[str, str]] = []
    entry_points: list[str] = []
    skipped_symlinks: list[str] = []
    errors: list[str] = []
    risk_evidence: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    source_evidence: dict[str, dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    module_evidence: dict[str, dict[str, set[str]]] = defaultdict(
        lambda: {"signals": set(), "evidence": set()}
    )
    file_count = 0
    byte_count = 0
    manifest_count = 0
    truncated = False
    excluded = excluded_paths or set()

    def on_error(error: OSError) -> None:
        if len(errors) < 20:
            errors.append(str(error))

    for current_raw, directory_names, file_names in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        current = Path(current_raw)
        retained_directories: list[str] = []
        for name in sorted(directory_names):
            directory = current / name
            if name in EXCLUDED_DIRECTORIES:
                continue
            if directory.is_symlink():
                if len(skipped_symlinks) < 20:
                    skipped_symlinks.append(directory.relative_to(root).as_posix())
                continue
            retained_directories.append(name)
        directory_names[:] = retained_directories

        for name in sorted(file_names):
            if file_count >= max_files:
                truncated = True
                directory_names[:] = []
                break
            path = current / name
            relative_path = path.relative_to(root)
            relative = relative_path.as_posix()
            if relative in excluded:
                continue
            if path.is_symlink():
                if is_safe_internal_file_symlink(root, path):
                    continue
                if len(skipped_symlinks) < 20:
                    skipped_symlinks.append(relative)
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
            byte_count += stat.st_size
            area_counts[_top_level_area(relative_path)] += 1
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(str(stat.st_size).encode("ascii"))
            digest.update(b"\0")
            digest.update(str(stat.st_mtime_ns).encode("ascii"))
            digest.update(b"\n")

            language = LANGUAGE_SUFFIXES.get(path.suffix.lower())
            if language:
                language_counts[language] += 1
            manifest_kind = MANIFEST_NAMES.get(name)
            if manifest_kind:
                manifest_count += 1
                if len(manifests) < 500:
                    manifests.append({"path": relative, "kind": manifest_kind})
                if len(commands) < 100:
                    commands.extend(
                        _manifest_commands(path, relative)[: 100 - len(commands)]
                    )
                if len(relative_path.parts) > 1:
                    module_root = relative_path.parent.as_posix()
                    module_evidence[module_root]["signals"].add("nested manifest")
                    module_evidence[module_root]["evidence"].add(relative)
            if _is_entry_point(relative_path):
                entry_points.append(relative)

            if name == "settings.py":
                for module_root in _django_installed_app_paths(path, root):
                    module_evidence[module_root]["signals"].add("django installed app")
                    module_evidence[module_root]["evidence"].add(relative)
            if (
                name == "apps.py"
                and (path.parent / "__init__.py").is_file()
                and _is_django_app_config(path)
            ):
                module_root = relative_path.parent.as_posix()
                module_evidence[module_root]["signals"].add("django app configuration")
                module_evidence[module_root]["evidence"].add(relative)

            tokens = _path_tokens(relative_path)
            matched_risk_surfaces: list[str] = []
            for category, surface, keywords, reason in RISK_SURFACES:
                if tokens & keywords:
                    matched_risk_surfaces.append(surface)
                    key = (category, surface, reason)
                    if len(risk_evidence[key]) < 200:
                        risk_evidence[key].append(relative)
            for target, signals in _source_signals(
                relative_path,
                manifest_kind=manifest_kind,
                risk_surfaces=matched_risk_surfaces,
            ).items():
                source_evidence[target][relative].update(signals)

            if (
                len(relative_path.parts) >= 3
                and relative_path.parts[0].lower() in WORKSPACE_CONTAINERS
            ):
                module_root = Path(*relative_path.parts[:2]).as_posix()
                module_evidence[module_root]["signals"].add("workspace directory")
                if len(module_evidence[module_root]["evidence"]) < 12:
                    module_evidence[module_root]["evidence"].add(relative)

        if truncated:
            break

    risks = [
        {
            "category": category,
            "surface": surface,
            "reason": reason,
            "evidence": sorted(evidence, key=_risk_candidate_key)[:12],
        }
        for (category, surface, reason), evidence in sorted(risk_evidence.items())
    ]
    knowledge_sources = {
        target: [
            {"path": path, "signals": sorted(signals)}
            for path, signals in sorted(
                source_evidence.get(target, {}).items(),
                key=(
                    (lambda item: _risk_candidate_key(item[0]))
                    if target == "risks"
                    else (lambda item: item[0])
                ),
            )[:MAX_SOURCE_CANDIDATES_PER_TARGET]
        ]
        for target in ("product", "engineering", "architecture", "rules", "risks")
    }
    module_candidates = [
        {
            "path": path,
            "scope_hint": _scope_hint(path),
            "signals": sorted(details["signals"]),
            "evidence": sorted(details["evidence"])[:12],
        }
        for path, details in sorted(module_evidence.items())[:MAX_MODULE_CANDIDATES]
    ]
    return {
        "scan_schema_version": SCAN_SCHEMA_VERSION,
        "snapshot": digest.hexdigest(),
        "file_count": file_count,
        "byte_count": byte_count,
        "truncated": truncated,
        "max_files": max_files,
        "languages": [
            {"name": name, "files": count}
            for name, count in sorted(
                language_counts.items(), key=lambda item: (-item[1], item[0])
            )
        ],
        "top_level_areas": [
            {"name": name, "files": count}
            for name, count in sorted(
                area_counts.items(), key=lambda item: (-item[1], item[0])
            )[:200]
        ],
        "manifest_count": manifest_count,
        "manifests": sorted(manifests, key=lambda item: item["path"]),
        "commands": commands,
        "entry_points": sorted(set(entry_points))[:100],
        "knowledge_sources": knowledge_sources,
        "module_candidates": module_candidates,
        "risk_hints": risks,
        "skipped_symlinks": sorted(skipped_symlinks),
        "errors": errors,
    }
