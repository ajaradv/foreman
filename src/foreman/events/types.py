"""Domain events emitted by watchers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Event:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=_ts)


# Event type constants
TASK_CREATED = "TaskCreated"
WORKTREE_CREATED = "WorktreeCreated"
AGENT_SPAWNED = "AgentSpawned"
BRANCH_CHANGED = "BranchChanged"
PR_OPENED = "PROpened"
TESTS_FINISHED = "TestsFinished"
AGENT_WAITING_INPUT = "AgentWaitingInput"
AGENT_STOPPED = "AgentStopped"
AGENT_STATE_CHANGED = "AgentStateChanged"
GIT_STATUS_UPDATED = "GitStatusUpdated"
STORE_UPDATED = "StoreUpdated"
