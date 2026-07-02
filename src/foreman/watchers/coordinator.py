"""Event-emitting watchers coordinating git/gh/tmux telemetry."""

from __future__ import annotations

import asyncio
from typing import Callable

from foreman.events import EventBus
from foreman.events.types import AGENT_STATE_CHANGED, GIT_STATUS_UPDATED, STORE_UPDATED
from foreman.services.orchestrator import Orchestrator


class WatcherCoordinator:
    def __init__(
        self,
        orchestrator: Orchestrator,
        interval: float = 3.0,
        on_tick: Callable[[], None] | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.interval = interval
        self.on_tick = on_tick
        self._task: asyncio.Task | None = None
        self._running = False

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._running = True
            self._task = asyncio.create_task(self._loop())

    def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while self._running:
            try:
                self.tick()
            except Exception:
                pass
            await asyncio.sleep(self.interval)

    def tick(self) -> None:
        for agent in self.orchestrator.store.agents.values():
            self.orchestrator.refresh_agent_state(agent.id)
        for task in self.orchestrator.store.tasks.values():
            if task.worktree_id:
                self.orchestrator.refresh_git_status(task.id)
                self.orchestrator.gh_pr_status(task.id)
        self.orchestrator.bus.publish(STORE_UPDATED, {})
        if self.on_tick:
            self.on_tick()
