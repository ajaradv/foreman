"""CursorSdkBackend - programmatic agent runs via cursor-sdk."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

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


class CursorSdkBackend:
    kind = BackendKind.CURSOR_SDK
    capabilities = Capabilities(
        can_attach=False,
        streams_tokens=True,
        reports_cost=True,
    )

    def __init__(self) -> None:
        self._runs: dict[str, dict[str, Any]] = {}

    def spawn(self, task: Task, worktree: Worktree) -> AgentHandle:
        run_id = f"cursor-{task.id}"
        self._runs[run_id] = {
            "task_id": task.id,
            "worktree": worktree.path,
            "prompt": task.prompt,
            "status": "pending",
            "tokens": None,
            "context_pct": None,
            "cost_usd": None,
            "agent_id": None,
            "messages": [],
        }
        asyncio.get_event_loop().create_task(self._start_run(run_id, task, worktree))
        return AgentHandle(
            backend_kind=self.kind,
            data={"run_id": run_id, "worktree_path": worktree.path},
        )

    async def _start_run(self, run_id: str, task: Task, worktree: Worktree) -> None:
        run = self._runs.get(run_id)
        if not run:
            return
        try:
            from cursor_sdk import Agent

            agent = await Agent.create(
                prompt=task.prompt,
                local=worktree.path,
            )
            run["agent_id"] = agent.id
            run["status"] = "running"
            result = await agent.run()
            run["status"] = result.status
            if hasattr(result, "usage"):
                usage = result.usage
                run["tokens"] = getattr(usage, "total_tokens", None)
                run["cost_usd"] = getattr(usage, "cost_usd", None)
            for msg in result.messages:
                run["messages"].append(str(msg))
        except Exception as exc:
            run["status"] = "error"
            run["error"] = str(exc)

    def send(self, handle: AgentHandle, text: str) -> None:
        run_id = handle.get("run_id")
        run = self._runs.get(run_id, {})
        asyncio.get_event_loop().create_task(self._send(run, text))

    async def _send(self, run: dict[str, Any], text: str) -> None:
        agent_id = run.get("agent_id")
        if not agent_id:
            return
        try:
            from cursor_sdk import Agent

            agent = await Agent.resume(agent_id)
            await agent.send(text)
            result = await agent.run()
            run["status"] = result.status
            run["messages"].append(text)
        except Exception as exc:
            run["status"] = "error"
            run["error"] = str(exc)

    async def stream(self, handle: AgentHandle) -> AsyncIterator[str]:
        run_id = handle.get("run_id")
        run = self._runs.get(run_id, {})
        for msg in run.get("messages", []):
            yield msg

    def observe(self, handle: AgentHandle) -> AgentState:
        run_id = handle.get("run_id")
        run = self._runs.get(run_id, {})
        status = run.get("status", "pending")
        kind_map = {
            "pending": AgentStateKind.IDLE,
            "running": AgentStateKind.RUNNING,
            "waiting": AgentStateKind.WAITING_INPUT,
            "error": AgentStateKind.ERROR,
            "completed": AgentStateKind.IDLE,
            "stopped": AgentStateKind.STOPPED,
        }
        kind = kind_map.get(status, AgentStateKind.RUNNING)
        derived = DerivedFields(
            tokens=run.get("tokens"),
            context_pct=run.get("context_pct"),
            cost_usd=run.get("cost_usd"),
            process_alive=status in ("pending", "running", "waiting"),
        )
        return AgentState(
            kind=kind,
            message=run.get("error", ""),
            derived=derived,
            updated_at=_now_iso(),
        )

    def attach(self, handle: AgentHandle) -> None:
        raise RuntimeError("Cursor SDK backend does not support TTY attach; use log view")

    def stop(self, handle: AgentHandle) -> None:
        run_id = handle.get("run_id")
        run = self._runs.get(run_id)
        if run:
            run["status"] = "stopped"

    def resume(self, persisted_id: str, task: Task, worktree: Worktree) -> AgentHandle:
        run_id = f"cursor-{task.id}"
        self._runs[run_id] = {
            "task_id": task.id,
            "worktree": worktree.path,
            "prompt": task.prompt,
            "status": "pending",
            "agent_id": persisted_id,
            "messages": [],
        }
        asyncio.get_event_loop().create_task(self._resume_run(run_id, persisted_id))
        return AgentHandle(
            backend_kind=self.kind,
            data={"run_id": run_id, "worktree_path": worktree.path, "agent_id": persisted_id},
        )

    async def _resume_run(self, run_id: str, agent_id: str) -> None:
        run = self._runs.get(run_id)
        if not run:
            return
        try:
            from cursor_sdk import Agent

            agent = await Agent.resume(agent_id)
            run["status"] = "running"
            result = await agent.run()
            run["status"] = result.status
        except Exception as exc:
            run["status"] = "error"
            run["error"] = str(exc)
