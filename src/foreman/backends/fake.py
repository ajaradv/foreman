"""Fake backend for tests."""

from __future__ import annotations

from typing import AsyncIterator

from foreman.backends.protocol import AgentHandle
from foreman.domain.models import (
    AgentState,
    AgentStateKind,
    BackendKind,
    Capabilities,
    Task,
    Worktree,
)


class FakeBackend:
    kind = BackendKind.TMUX_CLI
    capabilities = Capabilities(can_attach=True)

    def __init__(self) -> None:
        self.handles: dict[str, AgentHandle] = {}
        self.states: dict[str, AgentStateKind] = {}

    def spawn(self, task: Task, worktree: Worktree) -> AgentHandle:
        handle = AgentHandle(
            backend_kind=self.kind,
            data={"pane_id": f"fake-{task.id}", "session": "test"},
        )
        self.handles[task.id] = handle
        self.states[task.id] = AgentStateKind.RUNNING
        return handle

    def send(self, handle: AgentHandle, text: str) -> None:
        pass

    async def stream(self, handle: AgentHandle) -> AsyncIterator[str]:
        if False:
            yield ""

    def observe(self, handle: AgentHandle) -> AgentState:
        pane = handle.get("pane_id", "")
        kind = self.states.get(pane.replace("fake-", ""), AgentStateKind.IDLE)
        return AgentState(kind=kind)

    def attach(self, handle: AgentHandle) -> None:
        pass

    def stop(self, handle: AgentHandle) -> None:
        pane = handle.get("pane_id", "")
        self.states[pane.replace("fake-", "")] = AgentStateKind.STOPPED

    def resume(self, persisted_id: str, task: Task, worktree: Worktree) -> AgentHandle:
        return self.spawn(task, worktree)
