"""Coding-agent command installation formats."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Integration:
    key: str
    display_name: str
    command_root: Path
    skills: bool
    invocation_pattern: str
    openai_metadata: bool = False

    def command_path(self, command: str) -> Path:
        if self.skills:
            return self.command_root / f"devora-{command}" / "SKILL.md"
        return self.command_root / f"devora.{command}.md"

    def invocation(self, command: str) -> str:
        return self.invocation_pattern.format(command=command)

    def metadata_path(self, command: str) -> Path | None:
        if not self.openai_metadata:
            return None
        return self.command_root / f"devora-{command}" / "agents" / "openai.yaml"


INTEGRATIONS: dict[str, Integration] = {
    "codex": Integration(
        key="codex",
        display_name="Codex",
        command_root=Path(".agents/skills"),
        skills=True,
        invocation_pattern="$devora-{command}",
        openai_metadata=True,
    ),
    "claude": Integration(
        key="claude",
        display_name="Claude Code",
        command_root=Path(".claude/skills"),
        skills=True,
        invocation_pattern="/devora-{command}",
    ),
    "generic": Integration(
        key="generic",
        display_name="Generic Markdown",
        command_root=Path(".devora/commands"),
        skills=False,
        invocation_pattern="/devora.{command}",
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
