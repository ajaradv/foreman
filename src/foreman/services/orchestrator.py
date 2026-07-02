"""Central orchestrator - wires store, backends, commands, watchers."""

from __future__ import annotations

import subprocess
from pathlib import Path

from foreman.backends import (
    BackendRegistry,
    CursorSdkBackend,
    LocalLLMBackend,
    TmuxCliBackend,
)
from foreman.backends.protocol import AgentHandle
from foreman.commands.base import Command, CommandLog, CommandResult
from foreman.domain.models import (
    Agent,
    AgentStateKind,
    BackendKind,
    Project,
    Role,
    Task,
    TaskStatus,
    new_id,
)
from foreman.domain.store import ForemanStore
from foreman.events import EventBus
from foreman.events.types import (
    AGENT_SPAWNED,
    AGENT_STATE_CHANGED,
    GIT_STATUS_UPDATED,
    STORE_UPDATED,
    TASK_CREATED,
    WORKTREE_CREATED,
)
from foreman.models.protocol import ModelRegistry, StubModelBackend
from foreman.router.model_router import ModelRouter
from foreman.worktree.manager import WorktreeManager


class Orchestrator:
    def __init__(self, store: ForemanStore | None = None, bus: EventBus | None = None) -> None:
        self.store = store or ForemanStore.load()
        self.bus = bus or EventBus()
        self.command_log = CommandLog()
        self.backends = BackendRegistry()
        self.backends.register(TmuxCliBackend())
        self.backends.register(CursorSdkBackend())
        model_registry = ModelRegistry()
        model_registry.register(StubModelBackend())
        self.backends.register(LocalLLMBackend(registry=model_registry))
        self.model_router = ModelRouter(model_registry)

    def run_command(self, command: Command) -> CommandResult:
        result = command.execute(self)
        self.command_log.append(command, result)
        return result

    def create_project(
        self, name: str, repo_root: str, default_branch: str = "main"
    ) -> Project:
        project = Project(
            id=new_id("proj_"),
            name=name,
            repo_root=str(Path(repo_root).resolve()),
            default_branch=default_branch,
        )
        self.store.add_project(project)
        self.bus.publish(STORE_UPDATED, {"project_id": project.id})
        return project

    def create_task(
        self,
        project_id: str,
        title: str,
        prompt: str,
        role: str = "backend",
        cli_command: str = "claude",
        backend_kind: str = "tmux_cli",
    ) -> Task:
        task = Task(
            id=new_id("task_"),
            project_id=project_id,
            title=title,
            prompt=prompt,
            role=Role(role),
            cli_command=cli_command,
            backend_kind=BackendKind(backend_kind),
        )
        self.store.upsert_task(task)
        self.bus.publish(TASK_CREATED, {"task_id": task.id})
        return task

    def ensure_worktree(self, task_id: str) -> None:
        task = self.store.get_task(task_id)
        if not task:
            raise ValueError(f"Task not found: {task_id}")
        if task.worktree_id:
            return
        project = self.store.get_project(task.project_id)
        if not project:
            raise ValueError(f"Project not found: {task.project_id}")
        mgr = WorktreeManager(project.repo_root, project.worktree_base)
        worktree = mgr.create(task.title, base_branch=project.default_branch)
        self.store.upsert_worktree(worktree)
        task.worktree_id = worktree.id
        self.store.upsert_task(task)
        self.bus.publish(WORKTREE_CREATED, {"task_id": task.id, "worktree_id": worktree.id})

    def spawn_agent_for_task(self, task_id: str) -> Agent:
        self.ensure_worktree(task_id)
        task = self.store.get_task(task_id)
        if not task or not task.worktree_id:
            raise ValueError(f"Task/worktree missing: {task_id}")
        worktree = self.store.get_worktree(task.worktree_id)
        if not worktree:
            raise ValueError(f"Worktree missing: {task.worktree_id}")

        backend = self.backends.get(task.backend_kind)
        handle = backend.spawn(task, worktree)
        agent = Agent(
            id=new_id("agent_"),
            task_id=task.id,
            role=task.role,
            backend_kind=task.backend_kind,
            handle=handle.data,
            capabilities=backend.capabilities,
        )
        self.store.upsert_agent(agent)
        task.assigned_agent_id = agent.id
        task.status = TaskStatus.RUNNING
        self.store.upsert_task(task)
        self.bus.publish(AGENT_SPAWNED, {"agent_id": agent.id, "task_id": task.id})
        return agent

    def refresh_agent_state(self, agent_id: str) -> None:
        agent = self.store.get_agent(agent_id)
        if not agent:
            return
        backend = self.backends.get(agent.backend_kind)
        handle = AgentHandle(backend_kind=agent.backend_kind, data=agent.handle)
        state = backend.observe(handle)
        agent.state = state
        self.store.upsert_agent(agent)

        task = self.store.get_task(agent.task_id)
        if task:
            if state.kind == AgentStateKind.WAITING_INPUT:
                task.status = TaskStatus.WAITING_INPUT
            elif state.kind == AgentStateKind.RUNNING:
                task.status = TaskStatus.RUNNING
            elif state.kind in (AgentStateKind.STOPPED, AgentStateKind.ERROR):
                task.status = TaskStatus.FAILED if state.kind == AgentStateKind.ERROR else TaskStatus.COMPLETED
            self.store.upsert_task(task)
        self.bus.publish(AGENT_STATE_CHANGED, {"agent_id": agent_id})

    def refresh_git_status(self, task_id: str) -> None:
        task = self.store.get_task(task_id)
        if not task or not task.worktree_id:
            return
        worktree = self.store.get_worktree(task.worktree_id)
        project = self.store.get_project(task.project_id)
        if not worktree or not project:
            return
        mgr = WorktreeManager(project.repo_root, project.worktree_base)
        status = mgr.git_status(worktree.path)
        agent = self.store.get_agent(task.assigned_agent_id) if task.assigned_agent_id else None
        if agent:
            agent.state.derived.branch = status.get("branch")
            agent.state.derived.ahead = status.get("ahead")
            agent.state.derived.behind = status.get("behind")
            agent.state.derived.commit_count = status.get("commit_count")
            agent.state.derived.files_changed = status.get("files_changed")
            self.store.upsert_agent(agent)
        self.bus.publish(GIT_STATUS_UPDATED, {"task_id": task_id, **status})

    def attach_agent(self, agent_id: str) -> None:
        agent = self.store.get_agent(agent_id)
        if not agent:
            raise ValueError(f"Agent not found: {agent_id}")
        if not agent.capabilities.can_attach:
            raise RuntimeError("Agent backend does not support attach")
        backend = self.backends.get(agent.backend_kind)
        handle = AgentHandle(backend_kind=agent.backend_kind, data=agent.handle)
        backend.attach(handle)
        self._tabby_writeback(agent)

    def _tabby_writeback(self, agent: Agent) -> None:
        """Optional: reflect orchestrator focus in Tabby indicators."""
        import shutil
        import subprocess

        if not shutil.which("tabby"):
            return
        session = agent.handle.get("session", "")
        window_index = agent.handle.get("window_index", "")
        if session and window_index != "":
            subprocess.run(
                ["tabby", "hook", "set-indicator", "activity", "1"],
                check=False,
            )

    def stop_agent(self, agent_id: str) -> None:
        agent = self.store.get_agent(agent_id)
        if not agent:
            return
        backend = self.backends.get(agent.backend_kind)
        handle = AgentHandle(backend_kind=agent.backend_kind, data=agent.handle)
        backend.stop(handle)
        self.refresh_agent_state(agent_id)

    def run_tests(self, task_id: str) -> dict:
        task = self.store.get_task(task_id)
        if not task or not task.worktree_id:
            return {"ok": False, "error": "no worktree"}
        worktree = self.store.get_worktree(task.worktree_id)
        if not worktree:
            return {"ok": False, "error": "worktree missing"}
        result = subprocess.run(
            ["pytest", "-q"],
            cwd=worktree.path,
            capture_output=True,
            text=True,
            check=False,
        )
        passed = result.returncode == 0
        agent = self.store.get_agent(task.assigned_agent_id) if task.assigned_agent_id else None
        if agent:
            # Only set if we actually ran tests
            lines = [l for l in result.stdout.splitlines() if l.strip()]
            agent.state.derived.tests_passed = len(lines) if passed else 0
            agent.state.derived.tests_total = len(lines) if lines else None
            self.store.upsert_agent(agent)
        return {"ok": passed, "output": result.stdout + result.stderr}

    def gh_pr_status(self, task_id: str) -> None:
        task = self.store.get_task(task_id)
        if not task or not task.worktree_id:
            return
        worktree = self.store.get_worktree(task.worktree_id)
        if not worktree:
            return
        result = subprocess.run(
            ["gh", "pr", "view", "--json", "number,url"],
            cwd=worktree.path,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return
        import json

        data = json.loads(result.stdout)
        agent = self.store.get_agent(task.assigned_agent_id) if task.assigned_agent_id else None
        if agent:
            agent.state.derived.pr_number = data.get("number")
            agent.state.derived.pr_url = data.get("url")
            self.store.upsert_agent(agent)
