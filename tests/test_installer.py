from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import pytest

import devora_cli.project as project_module
from devora_cli.governance import (
    complete_governance,
    conclude_finding,
    record_finding,
    start_governance,
)
from devora_cli.installer import (
    _quote_yaml,
    _render_command,
    _strip_frontmatter,
    install,
    uninstall,
)
from devora_cli.integrations import get_integration
from devora_cli.project import (
    PROJECT_SCHEMA_VERSION,
    ProjectStateConflictError,
    ProjectStateError,
    close_change,
    complete_stage,
    ensure_artifacts,
    load_state,
    payload,
    restore_previous_state,
    setup_stage,
    start_change,
    write_state,
)


def test_fresh_install_creates_only_the_v2_project_layout(tmp_path: Path) -> None:
    result = install(tmp_path, get_integration("codex"), artifact_language="zh-CN")

    assert result.artifact_language == "zh-CN"
    expected_context = {
        "architecture.md",
        "decisions.md",
        "engineering.md",
        "product.md",
        "risks.md",
        "rules.md",
    }
    assert (tmp_path / ".devora/project.md").is_file()
    assert {
        path.name for path in (tmp_path / ".devora/context").iterdir()
    } == expected_context
    assert (tmp_path / ".devora/skills/.gitkeep").is_file()
    assert (tmp_path / ".devora/changes/history/.gitkeep").is_file()
    assert (tmp_path / ".devora/state.json").is_file()
    for removed_name in (
        "custom",
        "roles",
        "scripts",
        "templates",
        "integrations",
        "init-options.json",
    ):
        assert not (tmp_path / ".devora" / removed_name).exists()

    state = load_state(tmp_path)
    assert state["integration"] == "codex"
    assert state["active_change"] is None
    assert set(state["install"]) == {"core", "codex"}
    assert state["state_revision"] == 1


def test_rc4_schema_is_backed_up_and_migrated_on_first_load(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    state_path = tmp_path / ".devora/state.json"
    legacy = json.loads(state_path.read_text(encoding="utf-8"))
    legacy["schema_version"] = 5
    legacy.pop("state_revision")
    legacy_content = (json.dumps(legacy, ensure_ascii=False, indent=2) + "\n").encode()
    state_path.write_bytes(legacy_content)

    migrated = load_state(tmp_path)

    assert migrated["schema_version"] == PROJECT_SCHEMA_VERSION
    assert migrated["state_revision"] == 1
    assert json.loads(state_path.read_text(encoding="utf-8")) == migrated
    backup = tmp_path / ".devora/backups/state.previous.json"
    assert backup.read_bytes() == legacy_content


def test_stale_state_update_is_rejected_and_previous_revision_is_backed_up(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("generic"))
    first = load_state(tmp_path)
    stale = load_state(tmp_path)
    first["artifact_language"] = "en"

    write_state(tmp_path, first)

    assert first["state_revision"] == 2
    previous = json.loads(
        (tmp_path / ".devora/backups/state.previous.json").read_text(encoding="utf-8")
    )
    assert previous["state_revision"] == 1
    stale["artifact_language"] = "zh-CN"
    with pytest.raises(ProjectStateConflictError, match="reload the project"):
        write_state(tmp_path, stale)
    persisted = load_state(tmp_path)
    assert persisted["artifact_language"] == "en"
    assert persisted["state_revision"] == 2


def test_state_file_lock_rejects_a_competing_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path, get_integration("generic"))
    locked = threading.Event()
    release = threading.Event()

    def hold_lock() -> None:
        with project_module._state_lock(tmp_path):
            locked.set()
            release.wait(timeout=5)

    holder = threading.Thread(target=hold_lock)
    holder.start()
    assert locked.wait(timeout=2)
    monkeypatch.setattr(project_module, "STATE_LOCK_TIMEOUT_SECONDS", 0.1)
    state = load_state(tmp_path)
    state["artifact_language"] = "en"
    try:
        with pytest.raises(ProjectStateError, match="timed out waiting"):
            write_state(tmp_path, state)
    finally:
        release.set()
        holder.join(timeout=2)
    assert not holder.is_alive()

    write_state(tmp_path, state)
    assert load_state(tmp_path)["artifact_language"] == "en"


def test_invalid_state_can_be_restored_from_the_previous_valid_revision(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("generic"))
    state = load_state(tmp_path)
    state["artifact_language"] = "en"
    write_state(tmp_path, state)
    state_path = tmp_path / ".devora/state.json"
    state_path.write_text("{broken", encoding="utf-8")

    result = restore_previous_state(tmp_path)

    assert result["recovered"] is True
    restored = load_state(tmp_path)
    assert restored["artifact_language"] == "auto"
    assert restored["state_revision"] == 3
    assert list((tmp_path / ".devora/backups").glob("state.failed-*.json"))
    with pytest.raises(ProjectStateError, match="recovery is not required"):
        restore_previous_state(tmp_path)


@pytest.mark.parametrize(
    "integration_key,root_command",
    [
        ("codex", ".agents/skills/devora/SKILL.md"),
        ("claude", ".claude/skills/devora/SKILL.md"),
        ("opencode", ".opencode/commands/devora.md"),
        ("cursor", ".cursor/commands/devora.md"),
        ("generic", ".devora/commands/devora.md"),
    ],
)
def test_all_integrations_install_four_global_cli_adapters(
    tmp_path: Path, integration_key: str, root_command: str
) -> None:
    root = tmp_path / integration_key
    integration = get_integration(integration_key)
    install(root, integration)

    assert (root / root_command).is_file()
    for command in ("run", "design", "build", "review"):
        content = (root / integration.command_path(command)).read_text(encoding="utf-8")
        assert "__DEVORA_" not in content
        assert "devora status" in content or "devora change" in content
        assert ".devora/scripts" not in content


def test_project_context_is_never_overwritten(tmp_path: Path) -> None:
    integration = get_integration("codex")
    install(tmp_path, integration)
    product = tmp_path / ".devora/context/product.md"
    product.write_text("# Confirmed product knowledge\n", encoding="utf-8")

    normal = install(tmp_path, integration)
    forced = install(tmp_path, integration, force=True)

    assert product.relative_to(tmp_path) in normal.preserved
    assert product.read_text(encoding="utf-8") == "# Confirmed product knowledge\n"
    assert product.relative_to(tmp_path) in forced.preserved


def test_minimal_change_creates_only_change_record(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))

    value = start_change(tmp_path, "refund-order")
    change = Path(value["CHANGE_DIR"])

    assert {item.name for item in change.iterdir()} == {"change.md"}
    assert value["next_action"] == "develop_or_close"
    assert start_change(tmp_path, "refund-order")["CHANGE_DIR"] == str(change)
    with pytest.raises(ProjectStateError, match="already active"):
        start_change(tmp_path, "another-request")


def test_complex_project_change_is_grouped_by_module_and_history(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("generic"))

    value = start_change(tmp_path, "refund-control", module="payments")
    change = Path(value["CHANGE_DIR"])
    assert change == tmp_path / ".devora/changes/payments/refund-control"
    assert value["active_change"]["module"] == "payments"
    assert "**Module**: payments" in (change / "change.md").read_text(encoding="utf-8")
    assert start_change(tmp_path, "refund-control", module="payments")[
        "CHANGE_DIR"
    ] == str(change)

    closed = close_change(tmp_path, "completed")["closed_change"]
    assert closed["module"] == "payments"
    assert closed["record"].startswith(".devora/changes/history/payments/")
    assert (tmp_path / closed["record"]).is_file()
    assert not (tmp_path / ".devora/changes/payments").exists()


def test_change_can_require_completed_local_governance_scope(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    start_governance(tmp_path, "payments")
    with pytest.raises(ProjectStateError, match="not ready for development"):
        start_change(
            tmp_path,
            "refund-control",
            module="payments",
            governance_scopes=["payments"],
        )

    record_finding(
        tmp_path,
        "payments",
        "refund-ownership",
        category="knowledge",
        statement="The payments module owns refunds.",
        evidence=["src/payments/refund.py"],
        confidence="observed",
        target="architecture",
    )
    conclude_finding(
        tmp_path,
        "payments",
        "refund-ownership",
        outcome="fact",
        conclusion="The payments module owns refund execution.",
    )
    complete_governance(tmp_path, "payments")

    value = start_change(
        tmp_path,
        "refund-control",
        module="payments",
        governance_scopes=["payments"],
    )
    assert value["active_change"]["governance_scopes"] == {"payments": "ready"}
    assert "**Governance scopes**: payments (ready)" in Path(
        value["CHANGE_FILE"]
    ).read_text(encoding="utf-8")

    start_governance(tmp_path, "payments")
    blocked = payload(tmp_path, load_state(tmp_path))
    assert blocked["governance_blockers"] == ["payments"]
    assert blocked["next_action"] == "govern"
    with pytest.raises(ProjectStateError, match="not ready for development"):
        close_change(tmp_path, "completed")
    complete_governance(tmp_path, "payments")
    assert close_change(tmp_path, "completed")["active_change"] is None


def test_change_module_must_be_a_safe_slug(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    with pytest.raises(ProjectStateError, match="module must be lowercase"):
        start_change(tmp_path, "safe-change", module="Payment API")
    with pytest.raises(ProjectStateError, match="cannot be history"):
        start_change(tmp_path, "safe-change", module="history")


def test_optional_change_artifacts_are_created_on_demand(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    value = start_change(tmp_path, "risky-payment")
    change = Path(value["CHANGE_DIR"])

    ensure_artifacts(tmp_path, {"tasks", "evidence"})
    assert (change / "tasks.md").is_file()
    assert (change / "evidence").is_dir()
    assert not (change / "review.md").exists()
    assert not (change / "handoff").exists()


def test_tracked_change_enforces_order_and_explicit_approval(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    start_change(tmp_path, "payment-control")

    with pytest.raises(ProjectStateError, match="Design must be complete"):
        setup_stage(tmp_path, "build")
    setup_stage(tmp_path, "design")
    complete_stage(tmp_path, "design")
    build = setup_stage(tmp_path, "build")
    assert Path(build["TASKS_FILE"]).is_file()
    complete_stage(tmp_path, "build")
    review = setup_stage(tmp_path, "review")
    assert Path(review["REVIEW_FILE"]).is_file()
    complete_stage(tmp_path, "review", result="awaiting_human")
    with pytest.raises(ProjectStateError, match="explicit Review approval"):
        close_change(tmp_path, "approved")

    # Review can be resumed after an awaiting-human result, but approval is explicit.
    setup_stage(tmp_path, "review")
    complete_stage(tmp_path, "review", result="approved")
    closed = close_change(tmp_path, "approved")
    assert closed["active_change"] is None
    record = tmp_path / closed["closed_change"]["record"]
    assert record.is_file()
    assert 'result: "approved"' in record.read_text(encoding="utf-8")


def test_quick_change_compacts_history_and_preserves_details(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    value = start_change(tmp_path, "small-fix")
    change = Path(value["CHANGE_DIR"])
    ensure_artifacts(tmp_path, {"evidence"})
    (change / "evidence/result.txt").write_text("passed\n", encoding="utf-8")

    value = close_change(tmp_path, "completed")

    entry = value["closed_change"]
    assert not change.exists()
    assert (tmp_path / entry["record"]).is_file()
    assert (tmp_path / entry["details"] / "evidence/result.txt").is_file()
    assert load_state(tmp_path)["active_change"] is None


def test_invalid_names_and_symlinked_change_content_are_rejected(
    tmp_path: Path,
) -> None:
    install(tmp_path, get_integration("generic"))
    with pytest.raises(ProjectStateError, match="lowercase kebab-case"):
        start_change(tmp_path, "Bad Name")
    with pytest.raises(ProjectStateError, match="reserved"):
        start_change(tmp_path, "history")

    value = start_change(tmp_path, "safe-change")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    link = Path(value["CHANGE_DIR"]) / "link"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ProjectStateError, match="symlinked Change content"):
        close_change(tmp_path, "completed")


def test_rerun_switch_and_uninstall_preserve_modified_adapters(
    tmp_path: Path,
) -> None:
    codex = get_integration("codex")
    install(tmp_path, codex)
    result = install(tmp_path, codex)
    assert result.unchanged

    design = tmp_path / codex.command_path("design")
    design.write_text("customized\n", encoding="utf-8")
    result = install(tmp_path, get_integration("cursor"))
    assert design.relative_to(tmp_path) in result.preserved
    assert design.is_file()
    assert (tmp_path / ".cursor/commands/devora.md").is_file()

    removed = uninstall(tmp_path, get_integration("cursor"))
    assert removed.removed
    assert not (tmp_path / ".cursor/commands/devora.md").exists()
    assert load_state(tmp_path)["integration"] is None


def test_install_state_rejects_unsafe_paths_and_hashes(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    path = tmp_path / ".devora/state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["install"]["core"]["files"]["../outside"] = "0" * 64
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe installation path"):
        install(tmp_path, get_integration("generic"))


def test_change_state_cannot_redirect_deletion_outside_changes(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    start_change(tmp_path, "safe-change")
    path = tmp_path / ".devora/state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["active_change"]["path"] = "src"
    path.write_text(json.dumps(state), encoding="utf-8")

    with pytest.raises(ProjectStateError, match="invalid active Change identity"):
        load_state(tmp_path)


def test_change_state_rejects_unsafe_authorized_paths(tmp_path: Path) -> None:
    install(tmp_path, get_integration("generic"))
    start_change(tmp_path, "safe-change", allowed_paths=["src"])
    path = tmp_path / ".devora/state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["active_change"]["allowed_paths"] = ["../outside"]
    path.write_text(json.dumps(state), encoding="utf-8")

    with pytest.raises(ProjectStateError, match="invalid active Change identity"):
        load_state(tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink privileges")
def test_install_rejects_symlinked_managed_directory(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".devora").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes project root|symlinked"):
        install(tmp_path, get_integration("generic"))


def test_frontmatter_and_yaml_rendering_are_robust(tmp_path: Path) -> None:
    source = tmp_path / "example.md"
    source.write_text(
        '---\ndescription: "left --- right 中文"\n---\n\nBody $ARGUMENTS\n',
        encoding="utf-8",
    )
    metadata, body = _strip_frontmatter(
        source.read_text(encoding="utf-8"), source=source
    )
    rendered = _render_command(source, get_integration("opencode"))
    assert metadata["description"] == "left --- right 中文"
    assert body == "Body $ARGUMENTS\n"
    assert 'description: "left --- right 中文"' in rendered
    assert json.loads(_quote_yaml('line 1\n"line 2"\t')) == 'line 1\n"line 2"\t'


@pytest.mark.parametrize(
    "marker",
    [
        ".devora/init-options.json",
        ".devora/change.json",
        ".devora/integrations/old.manifest.json",
        ".devora/custom/rules.md",
        ".devora/roles/backend.md",
        ".devora/scripts/run.py",
        ".devora/templates/change.md",
    ],
)
def test_pre_v2_projects_require_a_clean_initialization(
    tmp_path: Path, marker: str
) -> None:
    path = tmp_path / marker
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="automatic migration is not supported"):
        install(tmp_path, get_integration("codex"))
