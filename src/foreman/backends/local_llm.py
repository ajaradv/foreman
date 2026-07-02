"""LocalLLMBackend - phase 2 via OpenAI-compatible servers."""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from foreman.backends.protocol import AgentHandle
from foreman.domain.models import (
    AgentState,
    AgentStateKind,
    BackendKind,
    Capabilities,
    DerivedFields,
    Role,
    Task,
    Worktree,
    _now_iso,
)
from foreman.models.protocol import ModelMessage, ModelRegistry, StubModelBackend


class ToolRegistry:
    """Minimal tool execution for local agents."""

    def __init__(self, worktree_path: str) -> None:
        self.worktree_path = worktree_path

    def list_tools(self) -> list[str]:
        return ["run_tests", "search_code", "read_file", "apply_patch"]

    def run_tests(self) -> dict[str, Any]:
        import subprocess

        result = subprocess.run(
            ["pytest", "-q"],
            cwd=self.worktree_path,
            capture_output=True,
            text=True,
            check=False,
        )
        passed = result.returncode == 0
        return {"ok": passed, "output": result.stdout + result.stderr}

    def read_file(self, path: str) -> str:
        from pathlib import Path

        fp = Path(self.worktree_path) / path
        return fp.read_text(encoding="utf-8") if fp.exists() else ""

    def execute(self, name: str, args: dict[str, Any]) -> Any:
        if name == "run_tests":
            return self.run_tests()
        if name == "read_file":
            return self.read_file(args.get("path", ""))
        return {"error": f"unknown tool: {name}"}


class OllamaModelBackend:
    """OpenAI-compatible chat via Ollama."""

    name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434", model: str = "hermes") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def chat(self, messages: list[ModelMessage]) -> Any:
        from foreman.models.protocol import ModelResponse

        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            return ModelResponse(content=content, tokens=None, cost_usd=0.0)

    async def generate(self, prompt: str) -> Any:
        return await self.chat([ModelMessage(role="user", content=prompt)])

    async def stream(self, messages: list[ModelMessage]) -> AsyncIterator[str]:
        yield (await self.chat(messages)).content


class LocalLLMBackend:
    kind = BackendKind.LOCAL_LLM
    capabilities = Capabilities(
        can_attach=False,
        streams_tokens=True,
        reports_cost=True,
        owns_agent_loop=True,
    )

    # Roles allowed in v1 (low blast radius)
    ALLOWED_ROLES = {Role.PLANNER, Role.QA, Role.RESEARCH}

    def __init__(self, model_name: str = "stub", registry: ModelRegistry | None = None) -> None:
        self.registry = registry or ModelRegistry()
        if "stub" not in self.registry.list_names():
            self.registry.register(StubModelBackend())
        self.model_name = model_name
        self._handles: dict[str, dict[str, Any]] = {}

    def spawn(self, task: Task, worktree: Worktree) -> AgentHandle:
        if task.role not in self.ALLOWED_ROLES:
            raise RuntimeError(
                f"LocalLLM v1 only supports roles: {', '.join(r.value for r in self.ALLOWED_ROLES)}"
            )
        handle_id = f"local-{task.id}"
        tools = ToolRegistry(worktree.path)
        self._handles[handle_id] = {
            "task_id": task.id,
            "messages": [ModelMessage(role="user", content=task.prompt)],
            "status": "running",
            "tools": tools,
            "output": [],
        }
        import asyncio

        asyncio.get_event_loop().create_task(self._agent_loop(handle_id))
        return AgentHandle(
            backend_kind=self.kind,
            data={"handle_id": handle_id, "worktree_path": worktree.path},
        )

    async def _agent_loop(self, handle_id: str) -> None:
        state = self._handles.get(handle_id)
        if not state:
            return
        try:
            model = self.registry.get(self.model_name)
            response = await model.chat(state["messages"])
            state["output"].append(response.content)
            state["status"] = "completed"
            state["tokens"] = response.tokens
            state["cost_usd"] = response.cost_usd
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)

    def send(self, handle: AgentHandle, text: str) -> None:
        hid = handle.get("handle_id")
        state = self._handles.get(hid)
        if state:
            state["messages"].append(ModelMessage(role="user", content=text))

    async def stream(self, handle: AgentHandle) -> AsyncIterator[str]:
        hid = handle.get("handle_id")
        state = self._handles.get(hid, {})
        for line in state.get("output", []):
            yield line

    def observe(self, handle: AgentHandle) -> AgentState:
        hid = handle.get("handle_id")
        state = self._handles.get(hid, {})
        status = state.get("status", "pending")
        kind_map = {
            "pending": AgentStateKind.IDLE,
            "running": AgentStateKind.RUNNING,
            "completed": AgentStateKind.IDLE,
            "error": AgentStateKind.ERROR,
        }
        return AgentState(
            kind=kind_map.get(status, AgentStateKind.RUNNING),
            message=state.get("error", ""),
            derived=DerivedFields(
                tokens=state.get("tokens"),
                cost_usd=state.get("cost_usd"),
            ),
            updated_at=_now_iso(),
        )

    def attach(self, handle: AgentHandle) -> None:
        raise RuntimeError("Local LLM backend uses log view, not TTY attach")

    def stop(self, handle: AgentHandle) -> None:
        hid = handle.get("handle_id")
        state = self._handles.get(hid)
        if state:
            state["status"] = "stopped"

    def resume(self, persisted_id: str, task: Task, worktree: Worktree) -> AgentHandle:
        return self.spawn(task, worktree)
