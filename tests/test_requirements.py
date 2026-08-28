from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from devora_cli.installer import install
from devora_cli.integrations import get_integration
from devora_cli.project import (
    ProjectStateError,
    change_requirement_status,
    complete_stage,
    confirm_change_requirements,
    record_requirement_clarification,
    record_requirement_source,
    resolve_change_requirement,
    setup_stage,
    start_change,
)


def _start(root: Path) -> None:
    install(root, get_integration("codex"))
    start_change(root, "refund-flow", module="payments")


def test_multi_source_conflict_must_be_resolved_before_design_completes(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    prd = tmp_path / "requirements/refund.md"
    design = tmp_path / "requirements/refund.png"
    prd.parent.mkdir(parents=True)
    prd.write_text("Refund within 30 minutes.\n", encoding="utf-8")
    design.write_bytes(b"fake-png-design")

    record_requirement_source(
        tmp_path,
        "refund-prd",
        kind="file",
        location="requirements/refund.md",
        status="read",
        summary="The PRD allows cancellation within 30 minutes.",
        revision="v3",
    )
    record_requirement_source(
        tmp_path,
        "refund-ui",
        kind="image",
        location="requirements/refund.png",
        status="read",
        summary="The UI exposes a refund action after payment.",
    )
    record_requirement_clarification(
        tmp_path,
        "refund-window",
        kind="conflict",
        summary="The PRD and UI imply different refund windows.",
        source_ids=["refund-prd", "refund-ui"],
        impact="This changes asset movement and button availability.",
    )

    setup_stage(tmp_path, "design")
    with pytest.raises(ProjectStateError, match="Requirements must be confirmed"):
        complete_stage(tmp_path, "design")

    resolve_change_requirement(
        tmp_path,
        "refund-window",
        resolution="Use the PRD rule: refunds are available for 30 minutes.",
        actor="product-owner",
    )
    confirmed = confirm_change_requirements(
        tmp_path,
        summary="Paid orders may be refunded within 30 minutes.",
        acceptance_criteria=[
            "The refund action is visible during the first 30 minutes.",
            "The API rejects refund requests after 30 minutes.",
        ],
        actor="product-owner",
    )
    assert confirmed["requirements"]["ready"] is True
    assert (
        complete_stage(tmp_path, "design")["active_change"]["stages"]["design"]
        == "complete"
    )


def test_local_source_drift_blocks_build_until_source_is_read_and_reconfirmed(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    prd = tmp_path / "requirements/refund.md"
    prd.parent.mkdir(parents=True)
    prd.write_text("Refund within 30 minutes.\n", encoding="utf-8")
    record_requirement_source(
        tmp_path,
        "refund-prd",
        kind="file",
        location="requirements/refund.md",
        status="read",
        summary="Refunds are available for 30 minutes.",
    )
    confirm_change_requirements(
        tmp_path,
        summary="Refunds are available for 30 minutes.",
        acceptance_criteria=["Requests after 30 minutes are rejected."],
        actor="product-owner",
    )
    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")

    prd.write_text("Refund within 60 minutes.\n", encoding="utf-8")
    status = change_requirement_status(tmp_path)
    assert "source-drift:refund-prd" in status["blockers"]
    with pytest.raises(ProjectStateError, match="Requirements must be confirmed"):
        setup_stage(tmp_path, "build")

    refreshed = record_requirement_source(
        tmp_path,
        "refund-prd",
        kind="file",
        location="requirements/refund.md",
        status="read",
        summary="The updated PRD allows refunds for 60 minutes.",
        revision="v4",
    )
    assert refreshed["active_change"]["stages"]["design"] == "not_started"
    assert refreshed["requirements"]["status"] == "collecting"
    confirm_change_requirements(
        tmp_path,
        summary="Refunds are available for 60 minutes.",
        acceptance_criteria=["Requests after 60 minutes are rejected."],
        actor="product-owner",
    )
    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")
    assert setup_stage(tmp_path, "build")["active_change"]["stage"] == "build"


def test_unavailable_source_requires_an_explicit_accepted_limitation(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    record_requirement_source(
        tmp_path,
        "private-prd",
        kind="url",
        location="https://example.test/private-prd",
        status="unavailable",
        summary="The Agent cannot access the private PRD.",
        revision="v7",
    )
    with pytest.raises(ValueError, match="source-unavailable:private-prd"):
        confirm_change_requirements(
            tmp_path,
            summary="Proceed from the approved user description.",
            acceptance_criteria=["The explicitly described flow is implemented."],
            actor="product-owner",
        )

    record_requirement_clarification(
        tmp_path,
        "private-prd-access",
        kind="gap",
        summary="The linked PRD is inaccessible.",
        source_ids=["private-prd"],
        impact="Some secondary edge cases may remain unknown.",
    )
    resolve_change_requirement(
        tmp_path,
        "private-prd-access",
        resolution="Proceed using the product owner's written acceptance criteria.",
        actor="product-owner",
    )
    value = confirm_change_requirements(
        tmp_path,
        summary="Proceed from the approved user description.",
        acceptance_criteria=["The explicitly described flow is implemented."],
        actor="product-owner",
    )
    assert value["requirements"]["ready"] is True


def test_external_source_digest_is_retained_in_confirmed_baseline(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    digest = hashlib.sha256(b"notion snapshot").hexdigest()
    record_requirement_source(
        tmp_path,
        "notion-prd",
        kind="url",
        location="https://notion.example/refund",
        status="read",
        summary="The PRD defines the refund states.",
        revision="2026-08-28",
        digest=digest,
    )
    value = confirm_change_requirements(
        tmp_path,
        summary="Implement the confirmed refund states.",
        acceptance_criteria=["Every PRD state has an observable UI state."],
        actor="product-owner",
    )
    source = value["active_change"]["requirements"]["sources"]["notion-prd"]
    assert source["digest"] == digest
    assert value["requirements"]["baseline"]["source_signatures"]["notion-prd"]


def test_requirement_status_does_not_follow_a_replaced_source_symlink(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    source = tmp_path / "requirements/refund.md"
    source.parent.mkdir(parents=True)
    source.write_text("Safe requirement.\n", encoding="utf-8")
    record_requirement_source(
        tmp_path,
        "refund-prd",
        kind="file",
        location="requirements/refund.md",
        status="read",
        summary="The local PRD defines the safe flow.",
    )
    confirm_change_requirements(
        tmp_path,
        summary="Implement the safe flow.",
        acceptance_criteria=["The confirmed flow is observable."],
        actor="product-owner",
    )

    outside = tmp_path.parent / f"{tmp_path.name}-outside.md"
    outside.write_text("Do not read this file.\n", encoding="utf-8")
    source.unlink()
    source.symlink_to(outside)
    status = change_requirement_status(tmp_path)
    assert "source-unsafe:refund-prd" in status["blockers"]


def test_non_material_follow_up_does_not_invalidate_confirmed_baseline(
    tmp_path: Path,
) -> None:
    _start(tmp_path)
    record_requirement_source(
        tmp_path,
        "user-request",
        kind="text",
        location="human:user",
        status="read",
        summary="The user confirmed the primary behavior.",
    )
    confirm_change_requirements(
        tmp_path,
        summary="Implement the primary behavior.",
        acceptance_criteria=["The primary behavior is observable."],
        actor="user",
    )
    record_requirement_clarification(
        tmp_path,
        "copy-follow-up",
        kind="ambiguity",
        summary="A secondary label could be refined later.",
        source_ids=["user-request"],
        impact="The label does not change behavior or controls.",
        material=False,
    )
    assert change_requirement_status(tmp_path)["ready"] is True
    resolve_change_requirement(
        tmp_path,
        "copy-follow-up",
        resolution="Keep the current label for this Change.",
        actor="product-owner",
    )
    assert change_requirement_status(tmp_path)["status"] == "confirmed"
