# foreman

AI development control plane — orchestrate coding agents across git worktrees.

## Requirements

- Python 3.11+
- git, tmux
- Optional: `gh`, `tabby`, CLI agents (`claude`, `opencode`, `codex`), Cursor SDK credentials

## Install

```bash
cd ~/Projects/foreman
uv sync --dev
uv pip install -e .
```

## Run

```bash
foreman
# or
uv run foreman
```

## State

`~/.local/state/foreman/` — `projects.json`, `tasks.json`, `agents.json`, `commands.jsonl`

Override with `FOREMAN_STATE_DIR`.

## Keybindings

| Key | Action |
|-----|--------|
| Ctrl+P | Command palette |
| n | New task |
| s | Spawn agent |
| a | Attach to agent pane |
| r | Refresh |
| q | Quit |

## Architecture

- **Task-first** domain: Project → Task → Role → Agent → Worktree → transport
- **AgentBackend** protocol: tmux CLI, Cursor SDK, local LLM (phase 2)
- **TelemetrySource**: native-first; Tabby optional accelerator
- **Event bus** + **command log** for audit/replay
- **Honest data model**: fields show source (`git`, `gh`, `tmux`, `SDK`, `orchestrator`)

## Agent hooks

Point agent notification hooks at foreman instead of Tabby:

```bash
foreman-hook busy 1
foreman-hook input 1
```

## Tabby integration (optional)

When `tabby` is on PATH, foreman auto-detects `@tabby_*` indicators and uses `tabby hook focus-pane` for attach.

## Tests

```bash
uv run pytest
```
