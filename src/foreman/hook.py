"""foreman-hook - agents report busy/input directly to foreman."""

from __future__ import annotations

import json
import sys

from foreman.paths import hook_state_dir


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: foreman-hook <busy|input> <0|1> [pane_id]", file=sys.stderr)
        sys.exit(1)

    indicator = sys.argv[1]
    value = sys.argv[2] == "1"
    pane_id = sys.argv[3] if len(sys.argv) > 3 else _resolve_pane()

    if not pane_id:
        sys.exit(0)

    state = _load(pane_id)
    if indicator == "busy":
        state["busy"] = value
        if value:
            state["waiting_input"] = False
    elif indicator == "input":
        state["waiting_input"] = value
        if value:
            state["busy"] = False
    _save(pane_id, state)


def _resolve_pane() -> str:
    import os
    import subprocess

    pane = os.environ.get("TMUX_PANE", "")
    if pane:
        return pane
    out = subprocess.run(
        ["tmux", "display-message", "-p", "#{pane_id}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.strip()


def _load(pane_id: str) -> dict:
    path = hook_state_dir() / f"{pane_id}.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"busy": False, "waiting_input": False}


def _save(pane_id: str, state: dict) -> None:
    path = hook_state_dir() / f"{pane_id}.json"
    path.write_text(json.dumps(state))
