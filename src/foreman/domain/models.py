"""Task-first domain model for foreman."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    uid = uuid4().hex[:12]
    return f"{prefix}{uid}" if prefix else uid


class Role(str, Enum):
    PLANNER = "planner"
    BACKEND = "backend"
    FRONTEND = "frontend"
    REVIEWER = "reviewer"
    QA = "qa"
    RESEARCH = "research"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_INPUT = "waiting_input"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    ARCHIVED = "archived"


class AgentStateKind(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    WAITING_INPUT = "waiting_input"
    BLOCKED = "blocked"
    SLEEPING = "sleeping"
    ERROR = "error"
    STOPPED = "stopped"


class BackendKind(str, Enum):
    TMUX_CLI = "tmux_cli"
    CURSOR_SDK = "cursor_sdk"
    LOCAL_LLM = "local_llm"


@dataclass
class Capabilities:
    can_attach: bool = False
    streams_tokens: bool = False
    reports_cost: bool = False
    owns_agent_loop: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "can_attach": self.can_attach,
            "streams_tokens": self.streams_tokens,
            "reports_cost": self.reports_cost,
            "owns_agent_loop": self.owns_agent_loop,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Capabilities:
        return cls(
            can_attach=bool(data.get("can_attach", False)),
            streams_tokens=bool(data.get("streams_tokens", False)),
            reports_cost=bool(data.get("reports_cost", False)),
            owns_agent_loop=bool(data.get("owns_agent_loop", False)),
        )


@dataclass
class Worktree:
    id: str
    path: str
    branch: str
    base_branch: str = "main"
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "branch": self.branch,
            "base_branch": self.base_branch,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Worktree:
        return cls(
            id=data["id"],
            path=data["path"],
            branch=data["branch"],
            base_branch=data.get("base_branch", "main"),
            created_at=data.get("created_at", _now_iso()),
        )


@dataclass
class DerivedFields:
    """Read-only fields with explicit source-of-truth."""

    branch: str | None = None
    ahead: int | None = None
    behind: int | None = None
    commit_count: int | None = None
    files_changed: int | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    tests_passed: int | None = None
    tests_total: int | None = None
    tokens: int | None = None
    context_pct: float | None = None
    cost_usd: float | None = None
    process_alive: bool | None = None
    tmux_target: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DerivedFields:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class AgentState:
    kind: AgentStateKind = AgentStateKind.IDLE
    message: str = ""
    derived: DerivedFields = field(default_factory=DerivedFields)
    updated_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "message": self.message,
            "derived": self.derived.to_dict(),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentState:
        return cls(
            kind=AgentStateKind(data.get("kind", AgentStateKind.IDLE.value)),
            message=data.get("message", ""),
            derived=DerivedFields.from_dict(data.get("derived", {})),
            updated_at=data.get("updated_at", _now_iso()),
        )


@dataclass
class Agent:
    """Ephemeral runtime bound to a role."""

    id: str
    task_id: str
    role: Role
    backend_kind: BackendKind
    handle: dict[str, Any] = field(default_factory=dict)
    capabilities: Capabilities = field(default_factory=Capabilities)
    state: AgentState = field(default_factory=AgentState)
    persisted_id: str | None = None
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "role": self.role.value,
            "backend_kind": self.backend_kind.value,
            "handle": self.handle,
            "capabilities": self.capabilities.to_dict(),
            "state": self.state.to_dict(),
            "persisted_id": self.persisted_id,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Agent:
        return cls(
            id=data["id"],
            task_id=data["task_id"],
            role=Role(data["role"]),
            backend_kind=BackendKind(data["backend_kind"]),
            handle=data.get("handle", {}),
            capabilities=Capabilities.from_dict(data.get("capabilities", {})),
            state=AgentState.from_dict(data.get("state", {})),
            persisted_id=data.get("persisted_id"),
            created_at=data.get("created_at", _now_iso()),
        )


@dataclass
class Task:
    """Primary durable object."""

    id: str
    project_id: str
    title: str
    prompt: str
    status: TaskStatus = TaskStatus.PENDING
    role: Role = Role.BACKEND
    worktree_id: str | None = None
    assigned_agent_id: str | None = None
    backend_kind: BackendKind = BackendKind.TMUX_CLI
    cli_command: str = "claude"
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "title": self.title,
            "prompt": self.prompt,
            "status": self.status.value,
            "role": self.role.value,
            "worktree_id": self.worktree_id,
            "assigned_agent_id": self.assigned_agent_id,
            "backend_kind": self.backend_kind.value,
            "cli_command": self.cli_command,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        return cls(
            id=data["id"],
            project_id=data["project_id"],
            title=data["title"],
            prompt=data["prompt"],
            status=TaskStatus(data.get("status", TaskStatus.PENDING.value)),
            role=Role(data.get("role", Role.BACKEND.value)),
            worktree_id=data.get("worktree_id"),
            assigned_agent_id=data.get("assigned_agent_id"),
            backend_kind=BackendKind(data.get("backend_kind", BackendKind.TMUX_CLI.value)),
            cli_command=data.get("cli_command", "claude"),
            created_at=data.get("created_at", _now_iso()),
            updated_at=data.get("updated_at", _now_iso()),
        )


@dataclass
class Project:
    id: str
    name: str
    repo_root: str
    default_branch: str = "main"
    worktree_base: str | None = None
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "repo_root": self.repo_root,
            "default_branch": self.default_branch,
            "worktree_base": self.worktree_base,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Project:
        return Project(
            id=data["id"],
            name=data["name"],
            repo_root=data["repo_root"],
            default_branch=data.get("default_branch", "main"),
            worktree_base=data.get("worktree_base"),
            created_at=data.get("created_at", _now_iso()),
        )


SCHEMA_VERSION = 1
