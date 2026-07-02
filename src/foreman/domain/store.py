"""Versioned JSON persistence store."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foreman.domain.models import (
    SCHEMA_VERSION,
    Agent,
    Project,
    Task,
    Worktree,
    _now_iso,
)
from foreman.paths import agents_file, projects_file, tasks_file


@dataclass
class ForemanStore:
    schema_version: int = SCHEMA_VERSION
    projects: dict[str, Project] = field(default_factory=dict)
    tasks: dict[str, Task] = field(default_factory=dict)
    agents: dict[str, Agent] = field(default_factory=dict)
    worktrees: dict[str, Worktree] = field(default_factory=dict)

    # --- project accessors ---

    def list_projects(self) -> list[Project]:
        return sorted(self.projects.values(), key=lambda p: p.name.lower())

    def get_project(self, project_id: str) -> Project | None:
        return self.projects.get(project_id)

    def add_project(self, project: Project) -> None:
        self.projects[project.id] = project
        self.save()

    # --- task accessors ---

    def list_tasks(self, project_id: str | None = None) -> list[Task]:
        tasks = list(self.tasks.values())
        if project_id:
            tasks = [t for t in tasks if t.project_id == project_id]
        return sorted(tasks, key=lambda t: t.updated_at, reverse=True)

    def get_task(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    def upsert_task(self, task: Task) -> None:
        task.updated_at = _now_iso()
        self.tasks[task.id] = task
        self.save()

    # --- agent accessors ---

    def get_agent(self, agent_id: str) -> Agent | None:
        return self.agents.get(agent_id)

    def upsert_agent(self, agent: Agent) -> None:
        self.agents[agent.id] = agent
        self.save()

    def list_agents_for_task(self, task_id: str) -> list[Agent]:
        return [a for a in self.agents.values() if a.task_id == task_id]

    # --- worktree accessors ---

    def get_worktree(self, worktree_id: str) -> Worktree | None:
        return self.worktrees.get(worktree_id)

    def upsert_worktree(self, worktree: Worktree) -> None:
        self.worktrees[worktree.id] = worktree
        self.save()

    # --- persistence ---

    def save(self) -> None:
        self._write(projects_file(), {
            "schema_version": self.schema_version,
            "projects": {k: v.to_dict() for k, v in self.projects.items()},
            "worktrees": {k: v.to_dict() for k, v in self.worktrees.items()},
        })
        self._write(tasks_file(), {
            "schema_version": self.schema_version,
            "tasks": {k: v.to_dict() for k, v in self.tasks.items()},
        })
        self._write(agents_file(), {
            "schema_version": self.schema_version,
            "agents": {k: v.to_dict() for k, v in self.agents.items()},
        })

    @classmethod
    def load(cls) -> ForemanStore:
        store = cls()
        projects_data = cls._read(projects_file())
        if projects_data:
            store.schema_version = projects_data.get("schema_version", SCHEMA_VERSION)
            store.projects = {
                k: Project.from_dict(v)
                for k, v in projects_data.get("projects", {}).items()
            }
            store.worktrees = {
                k: Worktree.from_dict(v)
                for k, v in projects_data.get("worktrees", {}).items()
            }
        tasks_data = cls._read(tasks_file())
        if tasks_data:
            store.tasks = {
                k: Task.from_dict(v) for k, v in tasks_data.get("tasks", {}).items()
            }
        agents_data = cls._read(agents_file())
        if agents_data:
            store.agents = {
                k: Agent.from_dict(v) for k, v in agents_data.get("agents", {}).items()
            }
        return store

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def _write(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        tmp.replace(path)
