"""XDG-style path resolution for foreman state."""

from __future__ import annotations

import os
from pathlib import Path

STATE_ENV = "FOREMAN_STATE_DIR"
CONFIG_ENV = "FOREMAN_CONFIG_DIR"


def state_dir() -> Path:
    override = os.environ.get(STATE_ENV)
    if override:
        path = Path(override)
    else:
        xdg = os.environ.get("XDG_STATE_HOME")
        base = Path(xdg) if xdg else Path.home() / ".local" / "state"
        path = base / "foreman"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_dir() -> Path:
    override = os.environ.get(CONFIG_ENV)
    if override:
        path = Path(override)
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else Path.home() / ".config"
        path = base / "foreman"
    path.mkdir(parents=True, exist_ok=True)
    return path


def projects_file() -> Path:
    return state_dir() / "projects.json"


def tasks_file() -> Path:
    return state_dir() / "tasks.json"


def agents_file() -> Path:
    return state_dir() / "agents.json"


def settings_file() -> Path:
    return state_dir() / "settings.json"


def command_log_file() -> Path:
    return state_dir() / "commands.jsonl"


def hook_state_dir() -> Path:
    path = state_dir() / "hooks"
    path.mkdir(parents=True, exist_ok=True)
    return path
