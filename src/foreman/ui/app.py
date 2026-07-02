"""Main Textual application."""

from __future__ import annotations

from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, Input, Label, ListView, ListItem, Static

from foreman.commands import (
    AttachCommand,
    CreateProjectCommand,
    CreateTaskCommand,
    RunTestsCommand,
    SpawnAgentCommand,
    StopAgentCommand,
)
from foreman.domain.models import new_id
from foreman.events.types import STORE_UPDATED
from foreman.services.orchestrator import Orchestrator
from foreman.ui.widgets.command_palette import CommandPalette
from foreman.ui.widgets.status_card import StatusCard
from foreman.watchers.coordinator import WatcherCoordinator


class ForemanApp(App):
    TITLE = "foreman"
    CSS = """
    #main { height: 1fr; }
    #sidebar { width: 30%; border-right: solid $primary; }
    #detail { width: 1fr; padding: 1; }
    StatusCard { height: auto; padding: 1; border: solid $accent; }
    #log { height: 1fr; border: solid $secondary; padding: 1; }
    """

    BINDINGS = [
        Binding("ctrl+p", "command_palette", "Commands"),
        Binding("n", "new_task", "New task"),
        Binding("s", "spawn_agent", "Spawn"),
        Binding("a", "attach", "Attach"),
        Binding("r", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, orchestrator: Orchestrator | None = None) -> None:
        super().__init__()
        self.orchestrator = orchestrator or Orchestrator()
        self.selected_project_id: str | None = None
        self.selected_task_id: str | None = None
        self.watcher = WatcherCoordinator(
            self.orchestrator,
            on_tick=lambda: self.call_from_thread(self.refresh_ui),
        )

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield Label("Projects")
                yield ListView(id="project-list")
                yield Label("Tasks")
                yield DataTable(id="task-table")
            with Vertical(id="detail"):
                yield StatusCard(id="status-card")
                yield Static("Logs will appear here for SDK/local backends.", id="log")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#task-table", DataTable)
        table.add_columns("Title", "Status", "Role", "Backend")
        self.orchestrator.bus.subscribe(STORE_UPDATED, lambda _: self.call_from_thread(self.refresh_ui))
        self.watcher.start()
        self.refresh_ui()
        if not self.orchestrator.store.list_projects():
            self._ensure_demo_project()

    def _ensure_demo_project(self) -> None:
        cwd = str(Path.cwd())
        if (Path(cwd) / ".git").exists():
            self.orchestrator.create_project("current", cwd)

    def _clear_list_view(self, list_view: ListView) -> None:
        """Synchronous clear - ListView.clear() is async and races with append."""
        list_view.remove_children()

    def _refresh_projects(self) -> None:
        plist = self.query_one("#project-list", ListView)
        self._clear_list_view(plist)
        projects = self.orchestrator.store.list_projects()
        for p in projects:
            plist.mount(ListItem(Label(p.name), id=p.id))
        if projects and not self.selected_project_id:
            self.selected_project_id = projects[0].id

    def _refresh_tasks(self) -> None:
        table = self.query_one("#task-table", DataTable)
        table.clear(columns=False)
        tasks = self.orchestrator.store.list_tasks(self.selected_project_id)
        for t in tasks:
            table.add_row(
                t.title,
                t.status.value,
                t.role.value,
                t.backend_kind.value,
                key=t.id,
            )
        if tasks and not self.selected_task_id:
            self.selected_task_id = tasks[0].id
            self._update_detail()
        elif not tasks:
            self.selected_task_id = None
            self._update_detail()

    def refresh_ui(self) -> None:
        self._refresh_projects()
        self._refresh_tasks()

    def _update_detail(self) -> None:
        task = self.orchestrator.store.get_task(self.selected_task_id) if self.selected_task_id else None
        agent = None
        if task and task.assigned_agent_id:
            agent = self.orchestrator.store.get_agent(task.assigned_agent_id)
        self.query_one("#status-card", StatusCard).update_task(task, agent)

    @on(ListView.Selected, "#project-list")
    def on_project_selected(self, event: ListView.Selected) -> None:
        self.selected_project_id = event.item.id or None
        self.selected_task_id = None
        self._refresh_tasks()

    @on(DataTable.RowSelected, "#task-table")
    def on_task_selected(self, event: DataTable.RowSelected) -> None:
        self.selected_task_id = event.row_key.value
        self._update_detail()

    def action_command_palette(self) -> None:
        def handle(action: str | None) -> None:
            if not action:
                return
            handlers = {
                "create_project": self.action_create_project,
                "create_task": self.action_new_task,
                "spawn_agent": self.action_spawn_agent,
                "attach": self.action_attach,
                "run_tests": self.action_run_tests,
                "stop_agent": self.action_stop_agent,
                "refresh": self.action_refresh,
                "quit": self.exit,
            }
            fn = handlers.get(action)
            if fn:
                fn()

        self.push_screen(CommandPalette(), handle)

    def action_create_project(self) -> None:
        cwd = str(Path.cwd())
        if (Path(cwd) / ".git").exists():
            self.orchestrator.run_command(
                CreateProjectCommand(name_str=Path(cwd).name, repo_root=cwd)
            )
            self.refresh_ui()

    def action_new_task(self) -> None:
        if not self.selected_project_id:
            self.notify("Select a project first")
            return
        self.orchestrator.run_command(
            CreateTaskCommand(
                project_id=self.selected_project_id,
                title=f"Task {new_id()[:6]}",
                prompt="Implement the requested feature.",
            )
        )
        tasks = self.orchestrator.store.list_tasks(self.selected_project_id)
        if tasks:
            self.orchestrator.ensure_worktree(tasks[0].id)
        self.refresh_ui()

    def action_spawn_agent(self) -> None:
        if not self.selected_task_id:
            self.notify("Select a task first")
            return
        self.orchestrator.run_command(SpawnAgentCommand(task_id=self.selected_task_id))
        self.refresh_ui()

    def action_attach(self) -> None:
        task = self.orchestrator.store.get_task(self.selected_task_id) if self.selected_task_id else None
        if task and task.assigned_agent_id:
            try:
                self.orchestrator.run_command(AttachCommand(agent_id=task.assigned_agent_id))
            except RuntimeError as exc:
                self.notify(str(exc))
        else:
            self.notify("No agent to attach")

    def action_run_tests(self) -> None:
        if self.selected_task_id:
            self.orchestrator.run_command(RunTestsCommand(task_id=self.selected_task_id))
            self._update_detail()

    def action_stop_agent(self) -> None:
        task = self.orchestrator.store.get_task(self.selected_task_id) if self.selected_task_id else None
        if task and task.assigned_agent_id:
            self.orchestrator.run_command(StopAgentCommand(agent_id=task.assigned_agent_id))
            self.refresh_ui()

    def action_refresh(self) -> None:
        self.watcher.tick()
        self.refresh_ui()

    def on_unmount(self) -> None:
        self.watcher.stop()
