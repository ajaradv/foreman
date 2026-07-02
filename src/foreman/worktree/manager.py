"""Git worktree lifecycle manager."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from foreman.domain.models import Worktree, new_id


class WorktreeError(Exception):
    pass


class WorktreeManager:
    def __init__(self, repo_root: str, worktree_base: str | None = None) -> None:
        self.repo_root = Path(repo_root).resolve()
        if not (self.repo_root / ".git").exists():
            raise WorktreeError(f"Not a git repository: {self.repo_root}")
        if worktree_base:
            self.worktree_base = Path(worktree_base).resolve()
        else:
            self.worktree_base = self.repo_root.parent / f"{self.repo_root.name}-worktrees"
        self.worktree_base.mkdir(parents=True, exist_ok=True)

    def _run(self, *args: str, cwd: Path | None = None) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise WorktreeError(result.stderr.strip() or result.stdout.strip())
        return result.stdout.strip()

    def list_worktrees(self) -> list[dict[str, str]]:
        out = self._run("worktree", "list", "--porcelain")
        entries: list[dict[str, str]] = []
        current: dict[str, str] = {}
        for line in out.splitlines():
            if line.startswith("worktree "):
                if current:
                    entries.append(current)
                current = {"path": line.split(" ", 1)[1]}
            elif line.startswith("branch "):
                current["branch"] = line.split(" ", 1)[1].replace("refs/heads/", "")
            elif line == "bare":
                current["bare"] = "true"
        if current:
            entries.append(current)
        return entries

    def _sanitize_branch(self, name: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9._/-]+", "-", name.lower()).strip("-")
        return slug[:80] or "task"

    def create(
        self,
        task_title: str,
        base_branch: str = "main",
        branch_name: str | None = None,
    ) -> Worktree:
        branch = branch_name or f"feature/{self._sanitize_branch(task_title)}"
        path = self.worktree_base / branch.replace("/", "-")
        if path.exists():
            raise WorktreeError(f"Worktree path already exists: {path}")

        # Ensure base branch exists locally
        try:
            self._run("rev-parse", "--verify", base_branch)
        except WorktreeError:
            raise WorktreeError(f"Base branch not found: {base_branch}")

        self._run("worktree", "add", "-b", branch, str(path), base_branch)
        return Worktree(
            id=new_id("wt_"),
            path=str(path),
            branch=branch,
            base_branch=base_branch,
        )

    def remove(self, worktree: Worktree, force: bool = False) -> None:
        path = Path(worktree.path)
        args = ["worktree", "remove", str(path)]
        if force:
            args.append("--force")
        try:
            self._run(*args)
        except WorktreeError as exc:
            if force and path.exists():
                import shutil
                shutil.rmtree(path, ignore_errors=True)
                self._run("worktree", "prune")
            else:
                raise exc

    def git_status(self, worktree_path: str) -> dict:
        path = Path(worktree_path)
        branch = self._run("rev-parse", "--abbrev-ref", "HEAD", cwd=path)
        log_out = self._run("rev-list", "--count", "HEAD", cwd=path)
        try:
            ab = self._run(
                "rev-list", "--left-right", "--count", f"{branch}...@{{u}}", cwd=path
            )
            parts = ab.split()
            behind, ahead = int(parts[0]), int(parts[1])
        except WorktreeError:
            ahead, behind = 0, 0
        diff_stat = self._run("diff", "--stat", "HEAD", cwd=path)
        files_changed = len([l for l in diff_stat.splitlines() if "|" in l])
        return {
            "branch": branch,
            "commit_count": int(log_out),
            "ahead": ahead,
            "behind": behind,
            "files_changed": files_changed,
        }
