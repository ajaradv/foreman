"""Command palette widget."""

from __future__ import annotations

from textual.widgets import Input, ListView, ListItem, Label
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual import on


class CommandPalette(ModalScreen[str | None]):
    BINDINGS = [("escape", "dismiss", "Close")]

    COMMANDS = [
        ("create project", "create_project"),
        ("create task", "create_task"),
        ("spawn agent", "spawn_agent"),
        ("attach", "attach"),
        ("run tests", "run_tests"),
        ("stop agent", "stop_agent"),
        ("refresh", "refresh"),
        ("quit", "quit"),
    ]

    def compose(self):
        yield Vertical(
            Label("Command palette (Ctrl+P)"),
            Input(placeholder="Type a command...", id="palette-input"),
            ListView(id="palette-list"),
            id="palette-root",
        )

    def on_mount(self) -> None:
        self.query_one("#palette-input", Input).focus()
        self._refresh_list("")

    @on(Input.Changed, "#palette-input")
    def on_input_changed(self, event: Input.Changed) -> None:
        self._refresh_list(event.value)

    def _refresh_list(self, query: str) -> None:
        list_view = self.query_one("#palette-list", ListView)
        list_view.remove_children()
        q = query.lower().strip()
        for label, action in self.COMMANDS:
            if not q or q in label:
                list_view.mount(ListItem(Label(label), id=f"cmd-{action}"))

    @on(ListView.Selected, "#palette-list")
    def on_selected(self, event: ListView.Selected) -> None:
        item_id = event.item.id or ""
        action = item_id.replace("cmd-", "")
        self.dismiss(action)

    @on(Input.Submitted, "#palette-input")
    def on_submitted(self, event: Input.Submitted) -> None:
        q = event.value.lower().strip()
        for label, action in self.COMMANDS:
            if q in label or label.startswith(q):
                self.dismiss(action)
                return
        self.dismiss(None)
