"""TmuxCliBackend - external process agents in tmux panes."""

from __future__ import annotations

import time
from typing import AsyncIterator

import libtmux

from foreman.backends.protocol import AgentHandle
from foreman.domain.models import (
    AgentState,
    AgentStateKind,
    BackendKind,
    Capabilities,
    DerivedFields,
    Task,
    Worktree,
    _now_iso,
)
from foreman.telemetry import TelemetrySource, detect_telemetry


class TmuxCliBackend:
    kind = BackendKind.TMUX_CLI
    capabilities = Capabilities(can_attach=True)

    def __init__(
        self,
        session_name: str | None = None,
        telemetry: TelemetrySource | None = None,
    ) -> None:
        self.server = libtmux.Server()
        self.session_name = session_name or self._default_session()
        self.telemetry = telemetry or detect_telemetry()

    def _default_session(self) -> str:
        sessions = self.server.sessions
        if sessions:
            return sessions[0].name
        session = self.server.new_session(session_name="foreman")
        return session.name

    def _session(self) -> libtmux.Session:
        session = self.server.find_where({"session_name": self.session_name})
        if session is None:
            session = self.server.new_session(session_name=self.session_name)
        return session

    def spawn(self, task: Task, worktree: Worktree) -> AgentHandle:
        session = self._session()
        window = session.new_window(
            window_name=task.title[:30],
            attach=False,
            start_directory=worktree.path,
        )
        pane = window.active_pane
        pane.send_keys(f"cd {worktree.path}", enter=True)
        time.sleep(0.3)
        pane.send_keys(task.cli_command, enter=True)
        time.sleep(0.5)
        if task.prompt:
            # Escape for send-keys - send prompt in chunks
            for line in task.prompt.split("\n"):
                pane.send_keys(line, enter=False)
            pane.send_keys("", enter=True)

        return AgentHandle(
            backend_kind=self.kind,
            data={
                "session": session.name,
                "window_index": window.index,
                "window_id": window.id,
                "pane_id": pane.id,
                "worktree_path": worktree.path,
            },
        )

    def send(self, handle: AgentHandle, text: str) -> None:
        pane = self._pane(handle)
        for line in text.split("\n"):
            pane.send_keys(line, enter=False)
        pane.send_keys("", enter=True)

    async def stream(self, handle: AgentHandle) -> AsyncIterator[str]:
        if False:
            yield ""

    def observe(self, handle: AgentHandle) -> AgentState:
        snap = self.telemetry.observe(handle.data)
        if not snap.process_alive:
            kind = AgentStateKind.STOPPED
        elif snap.waiting_input:
            kind = AgentStateKind.WAITING_INPUT
        elif snap.busy:
            kind = AgentStateKind.RUNNING
        else:
            kind = AgentStateKind.IDLE

        derived = DerivedFields(
            process_alive=snap.process_alive,
            tmux_target=snap.tmux_target,
        )
        return AgentState(kind=kind, derived=derived, updated_at=_now_iso())

    def attach(self, handle: AgentHandle) -> None:
        if not self.capabilities.can_attach:
            raise RuntimeError("Backend does not support attach")
        self.telemetry.attach(handle.data)

    def stop(self, handle: AgentHandle) -> None:
        pane = self._pane(handle)
        pane.send_keys("C-c", enter=False)
        time.sleep(0.2)
        pane.send_keys("exit", enter=True)

    def resume(self, persisted_id: str, task: Task, worktree: Worktree) -> AgentHandle:
        return self.spawn(task, worktree)

    def _pane(self, handle: AgentHandle) -> libtmux.Pane:
        pane_id = handle.get("pane_id")
        pane = self.server.find_where({"pane_id": pane_id})
        if pane is None:
            raise RuntimeError(f"Pane not found: {pane_id}")
        return pane
