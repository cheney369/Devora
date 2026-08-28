"""Project scanning, findings, clarification, and local readiness for Devora v2."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .change_control import capture_project_files
from .continuity import capture_scope_evidence, continuity
from .project import (
    ProjectStateError,
    _atomic_write,
    _ensure_safe_project_path,
    load_state,
    write_state,
)
from .scanner import DEFAULT_MAX_FILES, inspect_project

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
CATEGORIES = {"knowledge", "technical_risk", "business_risk"}
OUTCOMES = {"fact", "rule", "exception", "unknown", "corrected"}
FINDING_OUTCOMES = {*OUTCOMES, "rejected"}
READINESS = {"ready", "limited"}
CALCULATED_READINESS = {"unassessed", "blocked", *READINESS}
CONFIDENCE = {"observed", "inferred"}
RISK_LEVELS = {"L1", "L2", "L3", "L4"}
RELATION_TYPES = {"supports", "conflicts_with", "depends_on", "supersedes"}
CONTROL_KINDS = {"prevent", "detect", "recover", "approve"}
CONTROL_STATUSES = {"planned", "verified", "unavailable", "waived"}
CONTEXT_TARGETS = {
    "product",
    "engineering",
    "architecture",
    "rules",
    "risks",
    "decisions",
}
GOVERNANCE_PROFILES = {
    "focused": (),
    "module": ("product", "engineering", "architecture", "risks"),
    "project": ("product", "engineering", "architecture", "rules", "risks"),
}
DEFAULT_TARGET = {
    "knowledge": "product",
    "technical_risk": "risks",
    "business_risk": "risks",
}
CONTEXT_START = "<!-- devora:governance:start -->"
CONTEXT_END = "<!-- devora:governance:end -->"
SUMMARY_START = "<!-- devora:governance-summary:start -->"
SUMMARY_END = "<!-- devora:governance-summary:end -->"


class GovernanceError(ValueError):
    """Governance state or transition is invalid."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _validate_slug(value: str, *, label: str) -> None:
    if not SLUG_RE.fullmatch(value):
        raise GovernanceError(f"{label} must be lowercase kebab-case")


def _single_line(value: str, *, label: str) -> str:
    normalized = " ".join(value.split())
    if not normalized:
        raise GovernanceError(f"{label} cannot be empty")
    if CONTEXT_START in normalized or CONTEXT_END in normalized:
        raise GovernanceError(f"{label} contains a reserved Devora marker")
    return normalized


def _governance(state: dict[str, Any]) -> dict[str, Any]:
    governance = state.setdefault("governance", {"scopes": {}})
    if not isinstance(governance, dict):
        raise ProjectStateError("invalid governance in .devora/state.json")
    return governance


def _scopes(state: dict[str, Any]) -> dict[str, Any]:
    scopes = _governance(state).setdefault("scopes", {})
    if not isinstance(scopes, dict):
        raise ProjectStateError("invalid governance scopes in .devora/state.json")
    return scopes


def _validate_finding(item: object) -> None:
    if not isinstance(item, dict):
        raise ProjectStateError("invalid Governance finding in state.json")
    evidence = item.get("evidence")
    relations = item.get("relations", [])
    validation_requirements = item.get("validation_requirements", [])
    if (
        not isinstance(item.get("id"), str)
        or not SLUG_RE.fullmatch(item["id"])
        or item.get("category") not in CATEGORIES
        or item.get("confidence") not in CONFIDENCE
        or item.get("target") not in CONTEXT_TARGETS
        or item.get("outcome") not in {*FINDING_OUTCOMES, None}
        or (item.get("outcome") is None and item.get("conclusion") is not None)
        or (
            item.get("outcome") is not None
            and not isinstance(item.get("conclusion"), str)
        )
        or not isinstance(evidence, list)
        or not evidence
        or not all(isinstance(value, str) and value for value in evidence)
        or item.get("risk_level") not in {*RISK_LEVELS, None}
        or not isinstance(item.get("mandatory", False), bool)
        or (item.get("category") == "knowledge" and item.get("risk_level") is not None)
        or not isinstance(validation_requirements, list)
        or not all(
            isinstance(value, str) and SLUG_RE.fullmatch(value)
            for value in validation_requirements
        )
        or not isinstance(relations, list)
        or not all(
            isinstance(relation, dict)
            and relation.get("type") in RELATION_TYPES
            and isinstance(relation.get("finding_id"), str)
            and SLUG_RE.fullmatch(relation["finding_id"])
            for relation in relations
        )
    ):
        raise ProjectStateError("invalid Governance finding in state.json")


def _validate_control(item: object, finding_ids: set[str]) -> None:
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("id"), str)
        or not SLUG_RE.fullmatch(item["id"])
        or item.get("finding_id") not in finding_ids
        or item.get("kind") not in CONTROL_KINDS
        or item.get("status") not in CONTROL_STATUSES
        or not isinstance(item.get("statement"), str)
        or not item["statement"]
        or not isinstance(item.get("evidence"), list)
        or not all(isinstance(value, str) and value for value in item["evidence"])
        or not isinstance(item.get("mandatory"), bool)
    ):
        raise ProjectStateError("invalid Governance control in state.json")


def _scope(state: dict[str, Any], name: str) -> dict[str, Any]:
    _validate_slug(name, label="Governance scope")
    scope = _scopes(state).get(name)
    if not isinstance(scope, dict):
        raise GovernanceError(f"unknown Governance scope: {name}")
    profile = scope.setdefault("profile", "focused")
    if profile not in GOVERNANCE_PROFILES:
        raise ProjectStateError("invalid Governance profile in state.json")
    required_targets = scope.setdefault(
        "required_targets", list(GOVERNANCE_PROFILES[profile])
    )
    if required_targets != list(GOVERNANCE_PROFILES[profile]):
        raise ProjectStateError("invalid Governance required targets in state.json")
    baseline_snapshot = scope.get("baseline_snapshot")
    baseline_symlinks = scope.get("baseline_symlinks")
    if not isinstance(baseline_snapshot, str) or not re.fullmatch(
        r"[0-9a-f]{64}", baseline_snapshot
    ):
        raise ProjectStateError("invalid Governance baseline snapshot in state.json")
    if not isinstance(baseline_symlinks, list) or not all(
        isinstance(value, str) for value in baseline_symlinks
    ):
        raise ProjectStateError("invalid Governance baseline symlinks in state.json")
    findings = scope.setdefault("findings", [])
    clarifications = scope.get("clarifications")
    controls = scope.setdefault("controls", [])
    if (
        not isinstance(findings, list)
        or not isinstance(clarifications, list)
        or not isinstance(controls, list)
    ):
        raise ProjectStateError("invalid Governance scope collections in state.json")
    finding_ids: set[str] = set()
    for item in findings:
        _validate_finding(item)
        if item["id"] in finding_ids:
            raise ProjectStateError("duplicate Governance finding in state.json")
        finding_ids.add(item["id"])
    for item in findings:
        if any(
            relation["finding_id"] not in finding_ids
            or relation["finding_id"] == item["id"]
            for relation in item.get("relations", [])
        ):
            raise ProjectStateError("invalid Governance finding relation in state.json")
    clarification_ids: set[str] = set()
    for item in clarifications:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not SLUG_RE.fullmatch(item["id"])
            or item.get("category") not in CATEGORIES
            or item.get("outcome") not in {*OUTCOMES, None}
            or item.get("target", DEFAULT_TARGET[item["category"]])
            not in CONTEXT_TARGETS
            or item.get("finding_id") not in {*finding_ids, None}
        ):
            raise ProjectStateError("invalid Governance clarification in state.json")
        if item["id"] in clarification_ids:
            raise ProjectStateError("duplicate Governance clarification in state.json")
        clarification_ids.add(item["id"])
    control_ids: set[str] = set()
    for item in controls:
        _validate_control(item, finding_ids)
        if item["id"] in control_ids:
            raise ProjectStateError("duplicate Governance control in state.json")
        control_ids.add(item["id"])
    return scope


def _superseded_finding_ids(scope: dict[str, Any]) -> set[str]:
    return {
        relation["finding_id"]
        for item in scope["findings"]
        if item.get("outcome") not in {None, "rejected"}
        for relation in item.get("relations", [])
        if relation["type"] == "supersedes"
    }


def _active_findings(scope: dict[str, Any]) -> list[dict[str, Any]]:
    superseded = _superseded_finding_ids(scope)
    return [
        item
        for item in scope["findings"]
        if item.get("outcome") not in {None, "rejected"}
        and item["id"] not in superseded
    ]


def _relation_blockers(scope: dict[str, Any]) -> tuple[list[str], list[str]]:
    active = {item["id"]: item for item in _active_findings(scope)}
    all_findings = {item["id"]: item for item in scope["findings"]}
    conflicts: set[str] = set()
    missing_dependencies: set[str] = set()
    for finding_id, item in active.items():
        for relation in item.get("relations", []):
            related_id = relation["finding_id"]
            if relation["type"] == "conflicts_with" and related_id in active:
                conflicts.add(": ".join(sorted((finding_id, related_id))))
            elif relation["type"] == "depends_on":
                related = all_findings[related_id]
                if related_id not in active or related.get("outcome") in {
                    None,
                    "rejected",
                }:
                    missing_dependencies.add(f"{finding_id}:{related_id}")
    return sorted(conflicts), sorted(missing_dependencies)


def _covered_targets(scope: dict[str, Any]) -> set[str]:
    covered = {item["target"] for item in _active_findings(scope)}
    covered.update(
        item.get("target", DEFAULT_TARGET[item["category"]])
        for item in scope["clarifications"]
        if item.get("finding_id") is None and item.get("outcome") is not None
    )
    return covered


def _calculated_readiness(scope: dict[str, Any]) -> str:
    findings = scope["findings"]
    clarifications = scope["clarifications"]
    if any(item.get("outcome") is None for item in findings) or any(
        item.get("outcome") is None for item in clarifications
    ):
        return "blocked"
    conflicts, missing_dependencies = _relation_blockers(scope)
    if conflicts or missing_dependencies:
        return "blocked"
    outcomes = {item["outcome"] for item in _active_findings(scope)}
    outcomes.update(
        item["outcome"]
        for item in clarifications
        if item.get("finding_id") is None and item.get("outcome") is not None
    )
    missing_targets = set(scope["required_targets"]) - _covered_targets(scope)
    if not outcomes or missing_targets:
        return "unassessed"
    if "unknown" in outcomes:
        return "limited"
    active_ids = {item["id"] for item in _active_findings(scope)}
    if any(
        control["status"] in {"unavailable", "waived"}
        and control["finding_id"] in active_ids
        for control in scope["controls"]
    ):
        return "limited"
    active_risks = [
        item
        for item in _active_findings(scope)
        if item["category"] in {"technical_risk", "business_risk"}
        and item.get("risk_level") in {"L3", "L4"}
    ]
    controlled_findings = {control["finding_id"] for control in scope["controls"]}
    if any(item["id"] not in controlled_findings for item in active_risks):
        return "blocked"
    return "ready"


def _scope_payload(name: str, scope: dict[str, Any]) -> dict[str, Any]:
    clarifications = scope["clarifications"]
    findings = scope["findings"]
    unresolved = [item["id"] for item in clarifications if item.get("outcome") is None]
    candidates = [item["id"] for item in findings if item.get("outcome") is None]
    unknown = sorted(
        {
            item["id"]
            for item in _active_findings(scope)
            if item.get("outcome") == "unknown"
        }
        | {
            item["id"]
            for item in clarifications
            if item.get("outcome") == "unknown" and item.get("finding_id") is None
        }
    )
    conflicts, missing_dependencies = _relation_blockers(scope)
    active_high_risks = [
        item["id"]
        for item in _active_findings(scope)
        if item["category"] in {"technical_risk", "business_risk"}
        and item.get("risk_level") in {"L3", "L4"}
    ]
    controlled = {control["finding_id"] for control in scope["controls"]}
    missing_controls = sorted(set(active_high_risks) - controlled)
    risk_levels = [
        item["risk_level"]
        for item in _active_findings(scope)
        if item.get("risk_level") in RISK_LEVELS
    ]
    max_risk_level = (
        max(risk_levels, key=lambda value: int(value[1])) if risk_levels else None
    )
    calculated = _calculated_readiness(scope)
    covered_targets = sorted(_covered_targets(scope))
    missing_targets = sorted(set(scope["required_targets"]) - set(covered_targets))
    if unresolved or candidates:
        next_action = "clarify_or_conclude"
    elif conflicts or missing_dependencies:
        next_action = "resolve_knowledge_relations"
    elif missing_controls:
        next_action = "define_risk_controls"
    elif calculated == "unassessed":
        next_action = "inspect_missing_context"
    elif scope.get("readiness") is None:
        next_action = "complete"
    elif scope.get("readiness") == "limited":
        next_action = "develop_with_controls"
    else:
        next_action = "develop"
    return {
        "name": name,
        **scope,
        "unresolved": unresolved,
        "candidates": candidates,
        "unknown": unknown,
        "covered_targets": covered_targets,
        "missing_targets": missing_targets,
        "conflicts": conflicts,
        "missing_dependencies": missing_dependencies,
        "missing_controls": missing_controls,
        "max_risk_level": max_risk_level,
        "calculated_readiness": calculated,
        "next_action": next_action,
    }


def _scan_summary(scan: object) -> dict[str, Any] | None:
    if not isinstance(scan, dict):
        return None
    if (
        not isinstance(scan.get("snapshot"), str)
        or not isinstance(scan.get("scanned_at"), str)
        or not isinstance(scan.get("file_count"), int)
        or not isinstance(scan.get("byte_count"), int)
        or not isinstance(scan.get("truncated"), bool)
        or not isinstance(scan.get("max_files"), int)
        or not isinstance(scan.get("risk_hints", []), list)
        or not isinstance(scan.get("module_candidates", []), list)
        or not isinstance(scan.get("knowledge_sources", {}), dict)
    ):
        raise ProjectStateError("invalid Governance scan in state.json")
    knowledge_sources = scan.get("knowledge_sources", {})
    source_targets = {"product", "engineering", "architecture", "rules", "risks"}
    if set(knowledge_sources) != source_targets or any(
        not isinstance(items, list)
        or any(
            not isinstance(item, dict)
            or not isinstance(item.get("path"), str)
            or not isinstance(item.get("signals"), list)
            or not all(isinstance(signal, str) for signal in item["signals"])
            for item in items
        )
        for items in knowledge_sources.values()
    ):
        raise ProjectStateError("invalid Governance knowledge sources in state.json")
    module_candidates = scan.get("module_candidates", [])
    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("path"), str)
        or not isinstance(item.get("scope_hint"), str)
        or not isinstance(item.get("signals"), list)
        or not isinstance(item.get("evidence"), list)
        or not all(isinstance(value, str) for value in item["signals"])
        or not all(isinstance(value, str) for value in item["evidence"])
        for item in module_candidates
    ):
        raise ProjectStateError("invalid Governance module candidates in state.json")
    return {
        key: scan.get(key)
        for key in (
            "snapshot",
            "scanned_at",
            "file_count",
            "byte_count",
            "truncated",
            "max_files",
        )
    } | {
        "risk_hint_count": len(scan.get("risk_hints", [])),
        "module_candidate_count": len(scan.get("module_candidates", [])),
        "source_candidate_count": sum(
            len(items) for items in knowledge_sources.values()
        ),
    }


def governance_status(root: Path, scope_name: str | None = None) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    governance = _governance(state)
    scopes = _scopes(state)
    result: dict[str, Any] = {"scan": _scan_summary(governance.get("scan"))}
    if scope_name is not None:
        result["scope"] = _scope_payload(scope_name, _scope(state, scope_name))
        return result
    result["scopes"] = [
        _scope_payload(name, _scope(state, name)) for name in sorted(scopes)
    ]
    return result


def _replace_managed_block(
    root: Path,
    path: Path,
    *,
    start: str,
    end: str,
    body: str,
    label: str,
) -> None:
    content = _validate_managed_file(
        root,
        path,
        start=start,
        end=end,
        label=label,
    )
    has_start = content.count(start) == 1
    block = f"{start}\n{body.rstrip()}\n{end}"
    if has_start:
        prefix, remainder = content.split(start, 1)
        _, suffix = remainder.split(end, 1)
        updated = prefix.rstrip() + "\n\n" + block + suffix
    else:
        updated = content.rstrip() + "\n\n" + block + "\n"
    _atomic_write(path, updated.encode("utf-8"))


def _validate_managed_file(
    root: Path,
    path: Path,
    *,
    start: str,
    end: str,
    label: str,
) -> str:
    _ensure_safe_project_path(root, path, label=label)
    if not path.is_file():
        raise GovernanceError(f"missing Devora project file: {path}")
    content = path.read_text(encoding="utf-8")
    start_count = content.count(start)
    end_count = content.count(end)
    if start_count != end_count or start_count > 1:
        raise GovernanceError(f"incomplete managed block in {path}")
    return content


def _preflight_context_target(root: Path, target: str) -> None:
    _validate_managed_file(
        root,
        root / ".devora" / "context" / f"{target}.md",
        start=CONTEXT_START,
        end=CONTEXT_END,
        label="Governance context",
    )


def _context_entries(state: dict[str, Any], target: str) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    for scope_name in sorted(_scopes(state)):
        scope = _scope(state, scope_name)
        for finding in _active_findings(scope):
            outcome = finding.get("outcome")
            if finding.get("target") != target:
                continue
            result.append(
                {
                    "scope": scope_name,
                    "id": finding["id"],
                    "category": finding["category"],
                    "outcome": outcome,
                    "conclusion": finding["conclusion"],
                    "evidence": "; ".join(finding["evidence"]),
                    "risk_level": finding.get("risk_level") or "",
                    "controls": "; ".join(
                        f"{control['id']} ({control['status']})"
                        for control in scope["controls"]
                        if control["finding_id"] == finding["id"]
                    ),
                    "mandatory": "yes" if finding.get("mandatory") else "",
                }
            )
        for clarification in scope["clarifications"]:
            outcome = clarification.get("outcome")
            clarification_target = clarification.get(
                "target", DEFAULT_TARGET[clarification["category"]]
            )
            if (
                clarification.get("finding_id") is not None
                or clarification_target != target
                or outcome is None
            ):
                continue
            result.append(
                {
                    "scope": scope_name,
                    "id": clarification["id"],
                    "category": clarification["category"],
                    "outcome": outcome,
                    "conclusion": clarification["answer"],
                    "evidence": clarification["observation"],
                    "risk_level": "",
                    "controls": "",
                    "mandatory": "",
                }
            )
    return result


def _write_context_target(root: Path, state: dict[str, Any], target: str) -> None:
    entries = _context_entries(state, target)
    sections = ["## Confirmed Governance Conclusions", ""]
    if not entries:
        sections.append("No active confirmed conclusions.")
    current_scope: str | None = None
    for entry in entries:
        if entry["scope"] != current_scope:
            current_scope = entry["scope"]
            sections.extend((f"### `{current_scope}`", ""))
        sections.extend(
            (
                f"- `{entry['id']}` **{entry['outcome'].upper()}** — {entry['conclusion']}",
                f"  - Category: `{entry['category']}`",
                f"  - Evidence: {entry['evidence']}",
            )
        )
        if entry["risk_level"]:
            sections.append(f"  - Risk level: `{entry['risk_level']}`")
        if entry["controls"]:
            sections.append(f"  - Controls: {entry['controls']}")
        if entry["mandatory"]:
            sections.append("  - Enforcement: `mandatory`")
    _replace_managed_block(
        root,
        root / ".devora" / "context" / f"{target}.md",
        start=CONTEXT_START,
        end=CONTEXT_END,
        body="\n".join(sections),
        label="Governance context",
    )


def _refresh_project_summary(root: Path, state: dict[str, Any]) -> None:
    governance = _governance(state)
    scan = _scan_summary(governance.get("scan"))
    lines = ["## Devora Governance Snapshot", ""]
    if scan is None:
        lines.append("- **Project scan**: not run")
    else:
        qualifier = "truncated" if scan["truncated"] else "complete"
        lines.append(
            f"- **Project scan**: `{scan['snapshot'][:12]}`; "
            f"{scan['file_count']} files; {qualifier}; {scan['scanned_at']}"
        )
    scopes = _scopes(state)
    if not scopes:
        lines.append("- **Governance scopes**: none")
    else:
        lines.append("- **Governance scopes**:")
        for name in sorted(scopes):
            scope = _scope_payload(name, _scope(state, name))
            lines.append(
                f"  - `{name}`: status={scope['status']}; "
                f"profile={scope['profile']}; "
                f"readiness={scope['readiness'] or scope['calculated_readiness']}; "
                f"candidates={len(scope['candidates'])}; "
                f"unresolved={len(scope['unresolved'])}; "
                f"missing={len(scope['missing_targets'])}; "
                f"risk={scope['max_risk_level'] or 'none'}; "
                f"controls={len(scope['controls'])}"
            )
    _replace_managed_block(
        root,
        root / ".devora" / "project.md",
        start=SUMMARY_START,
        end=SUMMARY_END,
        body="\n".join(lines),
        label="Governance project summary",
    )


def _excluded_project_paths(state: dict[str, Any]) -> set[str]:
    excluded_paths: set[str] = set()
    install_state = state.get("install", {})
    if isinstance(install_state, dict):
        for owner in install_state.values():
            files = owner.get("files", {}) if isinstance(owner, dict) else {}
            if isinstance(files, dict):
                excluded_paths.update(key for key in files if isinstance(key, str))
    return excluded_paths


def _project_inventory(
    root: Path, state: dict[str, Any], *, max_files: int = DEFAULT_MAX_FILES
) -> dict[str, Any]:
    return inspect_project(
        root,
        max_files=max_files,
        excluded_paths=_excluded_project_paths(state),
    )


def scan_governance(
    root: Path, *, max_files: int = DEFAULT_MAX_FILES
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    state = load_state(root)
    scan = {
        **_project_inventory(root, state, max_files=max_files),
        "scanned_at": _now(),
    }
    _governance(state)["scan"] = scan
    _refresh_project_summary(root, state)
    write_state(root, state)
    return scan


def start_governance(
    root: Path, scope_name: str, *, profile: str | None = None
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(scope_name, label="Governance scope")
    if profile is not None and profile not in GOVERNANCE_PROFILES:
        raise GovernanceError(
            "Governance profile must be one of: "
            + ", ".join(sorted(GOVERNANCE_PROFILES))
        )
    state = load_state(root)
    scopes = _scopes(state)
    timestamp = _now()
    baseline = capture_project_files(
        root,
        ignored_paths=_excluded_project_paths(state),
    )
    if baseline["truncated"] or baseline["errors"]:
        raise GovernanceError(
            "Cannot establish a complete read-only Governance baseline"
        )
    baseline_snapshot = baseline["snapshot"]
    existing = scopes.get(scope_name)
    if existing is None:
        selected_profile = profile or "focused"
        scopes[scope_name] = {
            "profile": selected_profile,
            "required_targets": list(GOVERNANCE_PROFILES[selected_profile]),
            "status": "in_progress",
            "readiness": None,
            "drift_status": "clean",
            "findings": [],
            "clarifications": [],
            "controls": [],
            "baseline_snapshot": baseline_snapshot,
            "baseline_symlinks": baseline["symlinks"],
            "created_at": timestamp,
            "updated_at": timestamp,
        }
    elif not isinstance(existing, dict):
        raise ProjectStateError("invalid Governance scope in state.json")
    else:
        existing = _scope(state, scope_name)
        selected_profile = profile or existing["profile"]
        if existing["profile"] != selected_profile:
            if existing["findings"] or existing["clarifications"]:
                raise GovernanceError(
                    f"Cannot change Governance profile for {scope_name} after "
                    "evidence has been recorded"
                )
            existing["profile"] = selected_profile
            existing["required_targets"] = list(GOVERNANCE_PROFILES[selected_profile])
        existing["status"] = "in_progress"
        existing["readiness"] = None
        existing["drift_status"] = "clean"
        existing["baseline_snapshot"] = baseline_snapshot
        existing["baseline_symlinks"] = baseline["symlinks"]
        existing["updated_at"] = timestamp
    _refresh_project_summary(root, state)
    write_state(root, state)
    return governance_status(root, scope_name)


def record_finding(
    root: Path,
    scope_name: str,
    finding_id: str,
    *,
    category: str,
    statement: str,
    evidence: list[str],
    confidence: str,
    target: str | None = None,
    risk_level: str | None = None,
    relations: list[tuple[str, str]] | None = None,
    validation_requirements: list[str] | None = None,
    mandatory: bool = False,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(finding_id, label="Finding ID")
    if category not in CATEGORIES:
        raise GovernanceError(
            "Finding category must be one of: " + ", ".join(sorted(CATEGORIES))
        )
    if confidence not in CONFIDENCE:
        raise GovernanceError(
            "Finding confidence must be one of: " + ", ".join(sorted(CONFIDENCE))
        )
    selected_target = target or DEFAULT_TARGET[category]
    if selected_target not in CONTEXT_TARGETS:
        raise GovernanceError(
            "Finding target must be one of: " + ", ".join(sorted(CONTEXT_TARGETS))
        )
    normalized_evidence = [
        _single_line(value, label="Finding evidence") for value in evidence
    ]
    if not normalized_evidence:
        raise GovernanceError("Finding evidence cannot be empty")
    selected_risk_level = risk_level
    if category == "knowledge":
        if selected_risk_level is not None:
            raise GovernanceError("Knowledge findings cannot have a risk level")
    else:
        if mandatory:
            raise GovernanceError("Only knowledge Findings can be mandatory rules")
        selected_risk_level = selected_risk_level or "L2"
        if selected_risk_level not in RISK_LEVELS:
            raise GovernanceError(
                "Finding risk level must be one of: " + ", ".join(sorted(RISK_LEVELS))
            )
    normalized_requirements = sorted(set(validation_requirements or []))
    if not all(SLUG_RE.fullmatch(value) for value in normalized_requirements):
        raise GovernanceError("Validation requirements must be lowercase kebab-case")

    state = load_state(root)
    scope = _scope(state, scope_name)
    if any(item.get("id") == finding_id for item in scope["findings"]):
        raise GovernanceError(f"Finding already exists in {scope_name}: {finding_id}")
    normalized_relations: list[dict[str, str]] = []
    existing_findings = {item["id"] for item in scope["findings"]}
    for relation_type, related_id in relations or []:
        if relation_type not in RELATION_TYPES:
            raise GovernanceError(
                "Finding relation must be one of: " + ", ".join(sorted(RELATION_TYPES))
            )
        _validate_slug(related_id, label="Related Finding ID")
        if related_id not in existing_findings:
            raise GovernanceError(
                f"unknown related Finding in {scope_name}: {related_id}"
            )
        if any(
            relation["type"] == relation_type and relation["finding_id"] == related_id
            for relation in normalized_relations
        ):
            raise GovernanceError("Finding relations cannot be repeated")
        normalized_relations.append({"type": relation_type, "finding_id": related_id})
    timestamp = _now()
    scope["findings"].append(
        {
            "id": finding_id,
            "category": category,
            "statement": _single_line(statement, label="Finding statement"),
            "evidence": normalized_evidence,
            "evidence_fingerprints": {},
            "confidence": confidence,
            "target": selected_target,
            "risk_level": selected_risk_level,
            "relations": normalized_relations,
            "validation_requirements": normalized_requirements,
            "mandatory": mandatory,
            "outcome": None,
            "conclusion": None,
            "created_at": timestamp,
            "resolved_at": None,
        }
    )
    scope["status"] = "in_progress"
    scope["readiness"] = None
    scope["updated_at"] = timestamp
    _refresh_project_summary(root, state)
    write_state(root, state)
    return governance_status(root, scope_name)


def _finding(scope: dict[str, Any], scope_name: str, finding_id: str) -> dict[str, Any]:
    item = next(
        (candidate for candidate in scope["findings"] if candidate["id"] == finding_id),
        None,
    )
    if not isinstance(item, dict):
        raise GovernanceError(f"unknown Finding in {scope_name}: {finding_id}")
    return item


def _resolve_finding_in_state(
    scope: dict[str, Any],
    scope_name: str,
    finding_id: str,
    *,
    outcome: str,
    conclusion: str,
    timestamp: str,
) -> dict[str, Any]:
    item = _finding(scope, scope_name, finding_id)
    if item.get("outcome") is not None:
        raise GovernanceError(f"Finding is already concluded: {finding_id}")
    item["outcome"] = outcome
    item["conclusion"] = _single_line(conclusion, label="Finding conclusion")
    item["resolved_at"] = timestamp
    return item


def conclude_finding(
    root: Path,
    scope_name: str,
    finding_id: str,
    *,
    outcome: str,
    conclusion: str,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(finding_id, label="Finding ID")
    if outcome not in FINDING_OUTCOMES:
        raise GovernanceError(
            "Finding outcome must be one of: " + ", ".join(sorted(FINDING_OUTCOMES))
        )
    state = load_state(root)
    scope = _scope(state, scope_name)
    pending_item = _finding(scope, scope_name, finding_id)
    if pending_item.get("mandatory") and outcome not in {"rule", "corrected"}:
        raise GovernanceError(
            "A mandatory knowledge Finding must conclude as rule or corrected"
        )
    if any(
        relation["type"] == "supersedes"
        for relation in pending_item.get("relations", [])
    ) and outcome in {"unknown", "rejected"}:
        raise GovernanceError(
            "A superseding Finding must conclude as fact, rule, exception, or corrected"
        )
    timestamp = _now()
    item = _resolve_finding_in_state(
        scope,
        scope_name,
        finding_id,
        outcome=outcome,
        conclusion=conclusion,
        timestamp=timestamp,
    )
    scope["updated_at"] = timestamp
    affected_targets = {item["target"]}
    for relation in item.get("relations", []):
        if relation["type"] == "supersedes":
            affected_targets.add(
                _finding(scope, scope_name, relation["finding_id"])["target"]
            )
    if outcome != "rejected":
        for target in affected_targets:
            _preflight_context_target(root, target)
    _refresh_project_summary(root, state)
    if outcome != "rejected":
        for target in affected_targets:
            _write_context_target(root, state, target)
    write_state(root, state)
    return governance_status(root, scope_name)


def record_control(
    root: Path,
    scope_name: str,
    control_id: str,
    *,
    finding_id: str,
    kind: str,
    statement: str,
    status: str = "planned",
    evidence: list[str] | None = None,
    mandatory: bool = False,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(control_id, label="Control ID")
    _validate_slug(finding_id, label="Finding ID")
    if kind not in CONTROL_KINDS:
        raise GovernanceError(
            "Control kind must be one of: " + ", ".join(sorted(CONTROL_KINDS))
        )
    if status not in CONTROL_STATUSES:
        raise GovernanceError(
            "Control status must be one of: " + ", ".join(sorted(CONTROL_STATUSES))
        )
    if mandatory and status == "waived":
        raise GovernanceError("A mandatory Control cannot be waived")
    normalized_evidence = [
        _single_line(value, label="Control evidence") for value in evidence or []
    ]
    if status == "verified" and not normalized_evidence:
        raise GovernanceError("A verified Control requires evidence")

    state = load_state(root)
    scope = _scope(state, scope_name)
    finding = _finding(scope, scope_name, finding_id)
    if finding["category"] not in {"technical_risk", "business_risk"}:
        raise GovernanceError("Controls must be linked to a technical or business risk")
    if finding.get("outcome") in {None, "rejected"}:
        raise GovernanceError("Controls require an accepted risk Finding")
    if finding_id not in {item["id"] for item in _active_findings(scope)}:
        raise GovernanceError("Controls require an active, non-superseded risk Finding")
    timestamp = _now()
    existing = next(
        (item for item in scope["controls"] if item["id"] == control_id), None
    )
    value = {
        "id": control_id,
        "finding_id": finding_id,
        "kind": kind,
        "statement": _single_line(statement, label="Control statement"),
        "status": status,
        "evidence": normalized_evidence,
        "mandatory": mandatory,
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    if existing is None:
        scope["controls"].append(value)
    else:
        value["created_at"] = existing.get("created_at", timestamp)
        existing.clear()
        existing.update(value)
    scope["status"] = "in_progress"
    scope["readiness"] = None
    scope["updated_at"] = timestamp
    _preflight_context_target(root, finding["target"])
    _refresh_project_summary(root, state)
    _write_context_target(root, state, finding["target"])
    write_state(root, state)
    return governance_status(root, scope_name)


def record_clarification(
    root: Path,
    scope_name: str,
    clarification_id: str,
    *,
    category: str,
    observation: str,
    question: str,
    impact: str,
    recommendation: str | None,
    finding_id: str | None = None,
    target: str | None = None,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(clarification_id, label="Clarification ID")
    if category not in CATEGORIES:
        raise GovernanceError(
            "Clarification category must be one of: " + ", ".join(sorted(CATEGORIES))
        )
    selected_target = target or DEFAULT_TARGET[category]
    if selected_target not in CONTEXT_TARGETS:
        raise GovernanceError(
            "Clarification target must be one of: " + ", ".join(sorted(CONTEXT_TARGETS))
        )

    state = load_state(root)
    question_key = hashlib.sha256(
        " ".join(question.lower().split()).encode("utf-8")
    ).hexdigest()
    remembered = continuity(state)["question_memory"].get(question_key)
    if isinstance(remembered, dict):
        revisit_after = remembered.get("revisit_after")
        revisit_due = False
        if isinstance(revisit_after, str):
            try:
                revisit_due = datetime.fromisoformat(revisit_after).astimezone(
                    UTC
                ) <= datetime.now(UTC)
            except ValueError:
                revisit_due = False
        if not revisit_due:
            raise GovernanceError(
                "Clarification was already answered or deferred: "
                f"{remembered.get('scope')}/{remembered.get('clarification_id')}"
            )
    scope = _scope(state, scope_name)
    if finding_id is not None:
        _validate_slug(finding_id, label="Finding ID")
        finding = _finding(scope, scope_name, finding_id)
        if finding.get("outcome") is not None:
            raise GovernanceError(f"Finding is already concluded: {finding_id}")
        if finding["category"] != category:
            raise GovernanceError("Clarification category must match its Finding")
        if target is not None and target != finding["target"]:
            raise GovernanceError("Clarification target must match its Finding")
        selected_target = finding["target"]
    if any(item.get("id") == clarification_id for item in scope["clarifications"]):
        raise GovernanceError(
            f"Clarification already exists in {scope_name}: {clarification_id}"
        )
    timestamp = _now()
    scope["clarifications"].append(
        {
            "id": clarification_id,
            "finding_id": finding_id,
            "category": category,
            "target": selected_target,
            "observation": _single_line(observation, label="Clarification observation"),
            "question": _single_line(question, label="Clarification question"),
            "question_key": question_key,
            "impact": _single_line(impact, label="Clarification impact"),
            "recommendation": _single_line(
                recommendation, label="Clarification recommendation"
            )
            if recommendation
            else None,
            "answer": None,
            "outcome": None,
            "created_at": timestamp,
            "resolved_at": None,
            "revisit_after": None,
        }
    )
    scope["status"] = "in_progress"
    scope["readiness"] = None
    scope["updated_at"] = timestamp
    _refresh_project_summary(root, state)
    write_state(root, state)
    return governance_status(root, scope_name)


def resolve_clarification(
    root: Path,
    scope_name: str,
    clarification_id: str,
    *,
    outcome: str,
    answer: str,
    revisit_after: str | None = None,
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    _validate_slug(clarification_id, label="Clarification ID")
    if outcome not in OUTCOMES:
        raise GovernanceError(
            "Clarification outcome must be one of: " + ", ".join(sorted(OUTCOMES))
        )
    state = load_state(root)
    scope = _scope(state, scope_name)
    item = next(
        (
            candidate
            for candidate in scope["clarifications"]
            if candidate["id"] == clarification_id
        ),
        None,
    )
    if not isinstance(item, dict):
        raise GovernanceError(
            f"unknown Clarification in {scope_name}: {clarification_id}"
        )
    if item.get("outcome") is not None:
        raise GovernanceError(f"Clarification is already resolved: {clarification_id}")
    timestamp = _now()
    normalized_answer = _single_line(answer, label="Clarification answer")
    if revisit_after is not None:
        try:
            parsed_revisit = datetime.fromisoformat(revisit_after)
        except ValueError as exc:
            raise GovernanceError(
                "Clarification revisit time must be ISO-8601"
            ) from exc
        if parsed_revisit.tzinfo is None:
            raise GovernanceError("Clarification revisit time must include a timezone")
    item["answer"] = normalized_answer
    item["outcome"] = outcome
    item["resolved_at"] = timestamp
    item["revisit_after"] = revisit_after
    memory = continuity(state)["question_memory"]
    memory[item["question_key"]] = {
        "scope": scope_name,
        "clarification_id": clarification_id,
        "outcome": outcome,
        "answer": normalized_answer,
        "resolved_at": timestamp,
        "revisit_after": revisit_after,
    }
    finding_id = item.get("finding_id")
    if isinstance(finding_id, str):
        _resolve_finding_in_state(
            scope,
            scope_name,
            finding_id,
            outcome=outcome,
            conclusion=normalized_answer,
            timestamp=timestamp,
        )
    scope["updated_at"] = timestamp
    _preflight_context_target(root, item["target"])
    _refresh_project_summary(root, state)
    _write_context_target(root, state, item["target"])
    write_state(root, state)
    return governance_status(root, scope_name)


def complete_governance(
    root: Path, scope_name: str, *, readiness: str | None = None
) -> dict[str, Any]:
    root = root.expanduser().resolve()
    if readiness is not None and readiness not in READINESS:
        raise GovernanceError(
            "Governance readiness must be one of: " + ", ".join(sorted(READINESS))
        )
    state = load_state(root)
    scope = _scope(state, scope_name)
    current = capture_project_files(
        root,
        ignored_paths=_excluded_project_paths(state),
    )
    if (
        current["truncated"]
        or current["errors"]
        or current["snapshot"] != scope["baseline_snapshot"]
        or current["symlinks"] != scope["baseline_symlinks"]
    ):
        raise GovernanceError(
            "Project files changed during Governance; restart the scope to establish "
            "a new read-only baseline"
        )
    calculated = _calculated_readiness(scope)
    if calculated == "blocked":
        pending = [
            item["id"]
            for item in (*scope["findings"], *scope["clarifications"])
            if item.get("outcome") is None
        ]
        if pending:
            raise GovernanceError(
                "Cannot complete Governance with unresolved candidates or "
                "clarifications: " + ", ".join(pending)
            )
        blockers = _scope_payload(scope_name, scope)
        if blockers["conflicts"] or blockers["missing_dependencies"]:
            raise GovernanceError(
                "Cannot complete Governance with unresolved knowledge relations: "
                + ", ".join([*blockers["conflicts"], *blockers["missing_dependencies"]])
            )
        if blockers["missing_controls"]:
            raise GovernanceError(
                "Cannot complete Governance before high-risk Findings have Controls: "
                + ", ".join(blockers["missing_controls"])
            )
        raise GovernanceError("Cannot complete Governance while the scope is blocked")
    if calculated == "unassessed":
        missing = sorted(set(scope["required_targets"]) - _covered_targets(scope))
        if missing:
            raise GovernanceError(
                "Cannot complete Governance before required context is covered: "
                + ", ".join(missing)
            )
        raise GovernanceError(
            "Cannot complete Governance without at least one confirmed or unknown conclusion"
        )
    if readiness is not None and readiness != calculated:
        raise GovernanceError(
            f"Governance readiness is calculated as {calculated}, not {readiness}"
        )
    scope["status"] = "complete"
    scope["readiness"] = calculated
    capture_scope_evidence(root, state, scope_name)
    scope["updated_at"] = _now()
    _refresh_project_summary(root, state)
    write_state(root, state)
    return governance_status(root, scope_name)
