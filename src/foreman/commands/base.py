"""Command objects and append-only command log."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, TYPE_CHECKING
from uuid import uuid4

from foreman.paths import command_log_file

if TYPE_CHECKING:
    from foreman.services.orchestrator import Orchestrator


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class CommandResult:
    ok: bool
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Command(ABC):
    id: str = field(default_factory=lambda: uuid4().hex[:12])
    timestamp: str = field(default_factory=_ts)

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    def to_dict(self) -> dict[str, Any]:
        base = {"id": self.id, "name": self.name, "timestamp": self.timestamp}
        base.update(self._payload())
        return base

    @abstractmethod
    def _payload(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        ...


@dataclass
class CreateProjectCommand(Command):
    name_str: str = ""
    repo_root: str = ""
    default_branch: str = "main"

    @property
    def name(self) -> str:
        return "CreateProject"

    def _payload(self) -> dict[str, Any]:
        return {
            "project_name": self.name_str,
            "repo_root": self.repo_root,
            "default_branch": self.default_branch,
        }

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        project = orchestrator.create_project(
            self.name_str, self.repo_root, self.default_branch
        )
        return CommandResult(ok=True, data={"project_id": project.id})


@dataclass
class CreateTaskCommand(Command):
    project_id: str = ""
    title: str = ""
    prompt: str = ""
    role: str = "backend"
    cli_command: str = "claude"
    backend_kind: str = "tmux_cli"

    @property
    def name(self) -> str:
        return "CreateTask"

    def _payload(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "prompt": self.prompt,
            "role": self.role,
            "cli_command": self.cli_command,
            "backend_kind": self.backend_kind,
        }

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        task = orchestrator.create_task(
            project_id=self.project_id,
            title=self.title,
            prompt=self.prompt,
            role=self.role,
            cli_command=self.cli_command,
            backend_kind=self.backend_kind,
        )
        return CommandResult(ok=True, data={"task_id": task.id})


@dataclass
class SpawnAgentCommand(Command):
    task_id: str = ""

    @property
    def name(self) -> str:
        return "SpawnAgent"

    def _payload(self) -> dict[str, Any]:
        return {"task_id": self.task_id}

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        agent = orchestrator.spawn_agent_for_task(self.task_id)
        return CommandResult(ok=True, data={"agent_id": agent.id})


@dataclass
class AttachCommand(Command):
    agent_id: str = ""

    @property
    def name(self) -> str:
        return "Attach"

    def _payload(self) -> dict[str, Any]:
        return {"agent_id": self.agent_id}

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        orchestrator.attach_agent(self.agent_id)
        return CommandResult(ok=True)


@dataclass
class StopAgentCommand(Command):
    agent_id: str = ""

    @property
    def name(self) -> str:
        return "StopAgent"

    def _payload(self) -> dict[str, Any]:
        return {"agent_id": self.agent_id}

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        orchestrator.stop_agent(self.agent_id)
        return CommandResult(ok=True)


@dataclass
class RunTestsCommand(Command):
    task_id: str = ""

    @property
    def name(self) -> str:
        return "RunTests"

    def _payload(self) -> dict[str, Any]:
        return {"task_id": self.task_id}

    def execute(self, orchestrator: Orchestrator) -> CommandResult:
        result = orchestrator.run_tests(self.task_id)
        return CommandResult(ok=result.get("ok", False), data=result)


class CommandLog:
    def __init__(self, path=None) -> None:
        self.path = path or command_log_file()

    def append(self, command: Command, result: CommandResult) -> None:
        entry = {
            "command": command.to_dict(),
            "result": asdict(result),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        entries = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return entries
