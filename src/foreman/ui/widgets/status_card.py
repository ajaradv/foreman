"""Status card showing honest source-of-truth fields."""

from __future__ import annotations

from textual.widgets import Static

from foreman.domain.models import Agent, Task


def _fmt(value, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    return f"{value}{suffix}"


class StatusCard(Static):
    def update_task(self, task: Task | None, agent: Agent | None) -> None:
        if not task:
            self.update("No task selected")
            return
        lines = [
            f"[bold]{task.title}[/bold]",
            f"Status: {task.status.value}",
            f"Role: {task.role.value}",
            f"Backend: {task.backend_kind.value}",
        ]
        if agent:
            d = agent.state.derived
            lines.extend([
                "",
                f"Agent: {agent.id[:8]}… ({agent.state.kind.value})",
                f"Branch: {_fmt(d.branch)} [git]",
                f"Ahead/Behind: {_fmt(d.ahead)}/{_fmt(d.behind)} [git]",
                f"Commits: {_fmt(d.commit_count)} [git]",
                f"Files changed: {_fmt(d.files_changed)} [git]",
                f"PR: {_fmt(d.pr_number)} {_fmt(d.pr_url)} [gh]",
                f"Tests: {_fmt(d.tests_passed)}/{_fmt(d.tests_total)} [orchestrator]",
                f"Tokens: {_fmt(d.tokens)} [SDK/local]",
                f"Context: {_fmt(d.context_pct, '%')} [SDK/local]",
                f"Cost: ${_fmt(d.cost_usd)} [SDK/local]",
                f"Terminal: {_fmt(d.tmux_target)} [tmux]",
            ])
        self.update("\n".join(lines))
