"""MemoryStore - git history / log index (phase 3)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from foreman.paths import state_dir


@dataclass
class MemoryEntry:
    worktree_id: str
    kind: str
    content: str
    metadata: dict = field(default_factory=dict)


class MemoryStore:
    """Per-worktree agent memory + optional RAG scaffolding."""

    def __init__(self, base: Path | None = None) -> None:
        self.base = base or state_dir() / "memory"
        self.base.mkdir(parents=True, exist_ok=True)
        self._entries: dict[str, list[MemoryEntry]] = {}

    def _path(self, worktree_id: str) -> Path:
        return self.base / f"{worktree_id}.json"

    def load(self, worktree_id: str) -> list[MemoryEntry]:
        path = self._path(worktree_id)
        if not path.exists():
            return []
        data = json.loads(path.read_text())
        return [
            MemoryEntry(
                worktree_id=worktree_id,
                kind=e["kind"],
                content=e["content"],
                metadata=e.get("metadata", {}),
            )
            for e in data
        ]

    def save(self, worktree_id: str, entries: list[MemoryEntry]) -> None:
        path = self._path(worktree_id)
        data = [
            {"kind": e.kind, "content": e.content, "metadata": e.metadata}
            for e in entries
        ]
        path.write_text(json.dumps(data, indent=2))

    def index_git_history(self, worktree_path: str, worktree_id: str, limit: int = 50) -> int:
        result = subprocess.run(
            ["git", "log", f"-{limit}", "--oneline"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
            check=False,
        )
        entries = self.load(worktree_id)
        entries.append(
            MemoryEntry(
                worktree_id=worktree_id,
                kind="git_log",
                content=result.stdout,
                metadata={"limit": limit},
            )
        )
        self.save(worktree_id, entries)
        return len(result.stdout.splitlines())

    def search(self, worktree_id: str, query: str) -> list[MemoryEntry]:
        entries = self.load(worktree_id)
        q = query.lower()
        return [e for e in entries if q in e.content.lower()]
