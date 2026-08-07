"""Coding-agent command installation formats."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Integration:
    key: str
    display_name: str
    command_root: Path
    command_format: str
    invocation_pattern: str
    filename_pattern: str = "devora-{command}.md"
    include_frontmatter: bool = True
    openai_metadata: bool = False

    def command_path(self, command: str) -> Path:
        command_name = "devora" if command == "run" else f"devora-{command}"
        if self.command_format == "skill":
            return self.command_root / command_name / "SKILL.md"
        if command == "run":
            return self.command_root / "devora.md"
        return self.command_root / self.filename_pattern.format(command=command)

    @property
    def skills(self) -> bool:
        return self.command_format == "skill"

    def invocation(self, command: str) -> str:
        if command == "run":
            return "$devora" if self.key == "codex" else "/devora"
        return self.invocation_pattern.format(command=command)

    def metadata_path(self, command: str) -> Path | None:
        if not self.openai_metadata:
            return None
        command_name = "devora" if command == "run" else f"devora-{command}"
        return self.command_root / command_name / "agents" / "openai.yaml"


INTEGRATIONS: dict[str, Integration] = {
    "codex": Integration(
        key="codex",
        display_name="Codex",
        command_root=Path(".agents/skills"),
        command_format="skill",
        invocation_pattern="$devora-{command}",
        openai_metadata=True,
    ),
    "claude": Integration(
        key="claude",
        display_name="Claude Code",
        command_root=Path(".claude/skills"),
        command_format="skill",
        invocation_pattern="/devora-{command}",
    ),
    "opencode": Integration(
        key="opencode",
        display_name="OpenCode",
        command_root=Path(".opencode/commands"),
        command_format="command",
        invocation_pattern="/devora-{command}",
    ),
    "cursor": Integration(
        key="cursor",
        display_name="Cursor",
        command_root=Path(".cursor/commands"),
        command_format="command",
        invocation_pattern="/devora-{command}",
        include_frontmatter=False,
    ),
    "generic": Integration(
        key="generic",
        display_name="Generic Markdown",
        command_root=Path(".devora/commands"),
        command_format="command",
        invocation_pattern="/devora.{command}",
        filename_pattern="devora.{command}.md",
    ),
}


def get_integration(key: str) -> Integration:
    try:
        return INTEGRATIONS[key]
    except KeyError as exc:
        supported = ", ".join(sorted(INTEGRATIONS))
        raise ValueError(
            f"Unsupported integration {key!r}. Choose one of: {supported}"
        ) from exc
