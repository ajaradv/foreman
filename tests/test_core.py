import json
import tempfile
from pathlib import Path

import pytest

from foreman.domain.models import Project, Task, TaskStatus, Role, BackendKind, new_id
from foreman.domain.store import ForemanStore
from foreman.commands.base import CommandLog, CreateTaskCommand
from foreman.events.bus import EventBus
from foreman.backends.fake import FakeBackend
from foreman.router.model_router import ModelRouter, RoutingPolicy
from foreman.models.protocol import ModelRegistry, StubModelBackend
from foreman.memory.store import MemoryStore


def test_project_task_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("FOREMAN_STATE_DIR", str(tmp_path))
    store = ForemanStore()
    p = Project(id="p1", name="demo", repo_root="/tmp/repo")
    store.add_project(p)
    t = Task(id="t1", project_id="p1", title="Fix bug", prompt="fix it")
    store.upsert_task(t)
    loaded = ForemanStore.load()
    assert loaded.get_project("p1").name == "demo"
    assert loaded.get_task("t1").title == "Fix bug"


def test_command_log_append(tmp_path, monkeypatch):
    log_path = tmp_path / "commands.jsonl"
    log = CommandLog(path=log_path)
    from foreman.commands.base import CommandResult, CreateProjectCommand

    cmd = CreateProjectCommand(name_str="x", repo_root="/tmp")
    log.append(cmd, CommandResult(ok=True, data={"project_id": "p1"}))
    entries = log.read_all()
    assert len(entries) == 1
    assert entries[0]["command"]["name"] == "CreateProject"


def test_event_bus():
    bus = EventBus()
    seen = []
    bus.subscribe("TaskCreated", lambda e: seen.append(e.type))
    bus.publish("TaskCreated", {"task_id": "t1"})
    assert seen == ["TaskCreated"]


def test_fake_backend_spawn_observe():
    backend = FakeBackend()
    from foreman.domain.models import Worktree

    task = Task(id="t1", project_id="p1", title="t", prompt="p")
    wt = Worktree(id="w1", path="/tmp", branch="main")
    handle = backend.spawn(task, wt)
    state = backend.observe(handle)
    assert state.kind.value == "running"


def test_model_router_prefers_local_for_planner():
    reg = ModelRegistry()
    reg.register(StubModelBackend())
    from foreman.backends.local_llm import OllamaModelBackend

    reg.register(OllamaModelBackend())
    router = ModelRouter(reg, RoutingPolicy())
    task = Task(
        id="t1",
        project_id="p1",
        title="plan",
        prompt="plan",
        role=Role.PLANNER,
    )
    decision = router.route(task)
    assert decision.model_name == "ollama"


def test_memory_store_git_index(tmp_path):
    store = MemoryStore(base=tmp_path)
    # use tabby-nord repo if available
    repo = Path(__file__).resolve().parents[2].parent / "tabby-nord"
    if not (repo / ".git").exists():
        pytest.skip("tabby-nord not found")
    count = store.index_git_history(str(repo), "wt1", limit=5)
    assert count >= 0
    results = store.search("wt1", "git")
    assert results
