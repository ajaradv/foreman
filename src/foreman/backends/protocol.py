"""Strict AgentBackend protocol and registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from foreman.domain.models import AgentState, BackendKind, Capabilities, Task, Worktree


@dataclass
class AgentHandle:
    backend_kind: BackendKind
    data: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)


@runtime_checkable
class AgentBackend(Protocol):
    kind: BackendKind
    capabilities: Capabilities

    def spawn(self, task: Task, worktree: Worktree) -> AgentHandle:
        ...

    def send(self, handle: AgentHandle, text: str) -> None:
        ...

    def stream(self, handle: AgentHandle) -> AsyncIterator[str]:
        ...

    def observe(self, handle: AgentHandle) -> AgentState:
        ...

    def attach(self, handle: AgentHandle) -> None:
        ...

    def stop(self, handle: AgentHandle) -> None:
        ...

    def resume(self, persisted_id: str, task: Task, worktree: Worktree) -> AgentHandle:
        ...


class BackendRegistry:
    def __init__(self) -> None:
        self._backends: dict[BackendKind, AgentBackend] = {}

    def register(self, backend: AgentBackend) -> None:
        self._backends[backend.kind] = backend

    def get(self, kind: BackendKind) -> AgentBackend:
        if kind not in self._backends:
            raise KeyError(f"No backend registered for {kind}")
        return self._backends[kind]

    def list_kinds(self) -> list[BackendKind]:
        return list(self._backends.keys())
