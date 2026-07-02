import subprocess
from pathlib import Path

import pytest

from foreman.worktree.manager import WorktreeManager, WorktreeError


def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=path, check=True)
    (path / "README.md").write_text("hi\n")
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True)


def test_worktree_create_remove(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    mgr = WorktreeManager(str(repo), worktree_base=str(tmp_path / "wt"))
    wt = mgr.create("my feature")
    assert Path(wt.path).exists()
    status = mgr.git_status(wt.path)
    assert status["branch"].startswith("feature/")
    mgr.remove(wt, force=True)
