"""TelemetrySource - native-first, Tabby optional."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from foreman.paths import hook_state_dir

IDLE_COMMANDS = {
    "bash", "zsh", "sh", "fish", "dash",
    "node", "python", "python3", "ruby", "nvim", "vim",
}

AI_TOOL_COMMANDS = {
    "claude", "opencode", "codex", "cursor", "aider",
}

AI_IDLE_TIMEOUT = 10  # seconds
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def is_ai_tool(command: str) -> bool:
    base = Path(command).name
    return base in AI_TOOL_COMMANDS or bool(SEMVER_RE.match(base))


@dataclass
class TelemetrySnapshot:
    busy: bool = False
    waiting_input: bool = False
    process_alive: bool = True
    tmux_target: str | None = None


class TelemetrySource(ABC):
    @abstractmethod
    def observe(self, handle: dict[str, Any]) -> TelemetrySnapshot:
        ...

    @abstractmethod
    def attach(self, handle: dict[str, Any]) -> None:
        ...


class NativeTelemetry(TelemetrySource):
    """Pane command + child scan + activity-idle heuristic."""

    def _tmux(self, *args: str) -> str:
        result = subprocess.run(
            ["tmux", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip()

    def _pane_info(self, pane_id: str) -> dict[str, str]:
        fmt = "#{pane_id}\t#{pane_current_command}\t#{pane_pid}\t#{window_activity}"
        out = self._tmux("list-panes", "-a", "-F", fmt)
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 4 and parts[0] == pane_id:
                return {
                    "command": parts[1],
                    "pid": parts[2],
                    "activity": parts[3],
                }
        return {}

    def _hook_override(self, pane_id: str) -> TelemetrySnapshot | None:
        hook_file = hook_state_dir() / f"{pane_id}.json"
        if not hook_file.exists():
            return None
        try:
            data = json.loads(hook_file.read_text())
            return TelemetrySnapshot(
                busy=data.get("busy", False),
                waiting_input=data.get("waiting_input", False),
                process_alive=True,
                tmux_target=data.get("tmux_target"),
            )
        except (json.JSONDecodeError, OSError):
            return None

    def observe(self, handle: dict[str, Any]) -> TelemetrySnapshot:
        pane_id = handle.get("pane_id", "")
        session = handle.get("session", "")
        window_index = handle.get("window_index", "")
        tmux_target = f"{session}:{window_index}" if session else None

        hook = self._hook_override(pane_id)
        if hook:
            hook.tmux_target = tmux_target
            return hook

        info = self._pane_info(pane_id)
        if not info:
            return TelemetrySnapshot(process_alive=False, tmux_target=tmux_target)

        command = info.get("command", "")
        pid = int(info.get("pid", "0") or "0")
        activity = int(info.get("activity", "0") or "0")
        now = int(time.time())

        process_alive = pid > 0 and psutil.pid_exists(pid)
        busy = False
        waiting_input = False

        if is_ai_tool(command):
            if activity and now - activity > AI_IDLE_TIMEOUT:
                waiting_input = True
            else:
                busy = True
        elif command and command not in IDLE_COMMANDS:
            busy = True

        return TelemetrySnapshot(
            busy=busy,
            waiting_input=waiting_input,
            process_alive=process_alive,
            tmux_target=tmux_target,
        )

    def attach(self, handle: dict[str, Any]) -> None:
        session = handle.get("session", "")
        window_index = handle.get("window_index", "")
        pane_id = handle.get("pane_id", "")
        if not session:
            raise RuntimeError("No tmux session in handle")
        subprocess.run(
            ["tmux", "switch-client", "-t", session],
            check=False,
        )
        if window_index != "":
            subprocess.run(
                ["tmux", "select-window", "-t", f"{session}:{window_index}"],
                check=False,
            )
        if pane_id:
            subprocess.run(
                ["tmux", "select-pane", "-t", pane_id],
                check=False,
            )


class TabbyTelemetry(TelemetrySource):
    """Reads @tabby_* options when tabby binary is present."""

    def __init__(self, fallback: NativeTelemetry | None = None) -> None:
        self.fallback = fallback or NativeTelemetry()
        self._tabby_available = shutil.which("tabby") is not None

    @property
    def available(self) -> bool:
        return self._tabby_available

    def _window_flags(self, session: str, window_index: str) -> dict[str, bool]:
        target = f"{session}:{window_index}"
        fmt = "#{@tabby_busy}\t#{@tabby_input}"
        out = subprocess.run(
            ["tmux", "display-message", "-p", "-t", target, "-F", fmt],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        parts = out.split("\t")
        busy = parts[0] in ("1", "true") if parts else False
        waiting = parts[1] in ("1", "true") if len(parts) > 1 else False
        return {"busy": busy, "waiting_input": waiting}

    def observe(self, handle: dict[str, Any]) -> TelemetrySnapshot:
        snap = self.fallback.observe(handle)
        if not self._tabby_available:
            return snap
        session = handle.get("session", "")
        window_index = handle.get("window_index", "")
        if session and window_index != "":
            flags = self._window_flags(session, str(window_index))
            if flags["busy"] or flags["waiting_input"]:
                snap.busy = flags["busy"]
                snap.waiting_input = flags["waiting_input"]
        return snap

    def attach(self, handle: dict[str, Any]) -> None:
        if self._tabby_available:
            pane_id = handle.get("pane_id", "")
            session = handle.get("session", "")
            window_index = handle.get("window_index", "")
            target = f"{session}:{window_index}.{pane_id.split('%')[-1]}" if pane_id else ""
            if target:
                subprocess.run(["tabby", "hook", "focus-pane", target], check=False)
                return
        self.fallback.attach(handle)


def detect_telemetry() -> TelemetrySource:
    tabby = TabbyTelemetry()
    if tabby.available:
        return tabby
    return NativeTelemetry()
