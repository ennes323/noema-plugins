"""Invocation paths; no cached HOME or import-time filesystem access."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def configured_root(value):
    path = Path(os.path.abspath(value))
    # Resolve system/ancestor aliases, but leave the root itself for symlink checks.
    return Path(os.path.realpath(path.parent)) / path.name


@dataclass(frozen=True)
class Paths:
    home: Path
    claude: Path
    codex: Path
    dist: Path

    @classmethod
    def current(cls):
        home = Path(os.path.realpath(os.environ.get("HOME", str(Path.home()))))
        claude = configured_root(os.environ.get("CLAUDE_CONFIG_DIR") or str(home / ".claude"))
        codex = configured_root(os.environ.get("CODEX_HOME") or str(home / ".codex"))
        return cls(home, claude, codex, Path(__file__).resolve().parent.parent)

    @property
    def storage(self):
        return self.home / ".noema"

    @property
    def payload(self):
        return self.dist / "instructions/noema-core"

    @property
    def known(self):
        return {"claude-rules": ("claude", self.claude / "rules/noema-core.md"),
                "claude-main": ("claude", self.claude / "CLAUDE.md"),
                "codex-agents": ("codex", self.codex / "AGENTS.md")}

    @property
    def allowed_dirs(self):
        return {self.claude, self.claude / "rules", self.codex} - {self.home}

    def report(self):
        return {"home": str(self.home), "claude_root": str(self.claude),
                "claude_rules": str(self.claude / "rules/noema-core.md"),
                "claude_main": str(self.claude / "CLAUDE.md"),
                "codex_root": str(self.codex), "codex_agents": str(self.codex / "AGENTS.md"),
                "codex_override": str(self.codex / "AGENTS.override.md"),
                "backups": str(self.storage / "backups"), "payload": str(self.payload)}
