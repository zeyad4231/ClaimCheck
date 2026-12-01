import subprocess
from pathlib import Path

import pytest


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *args],
        cwd=repo, check=True, capture_output=True,
    )


@pytest.fixture
def make_repo(tmp_path):
    """make_repo({path: text}) -> committed git repo in tmp_path; edit files afterwards to create changes."""
    def make(files: dict[str, str]) -> Path:
        git(tmp_path, "init", "-q")
        for rel, text in files.items():
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_text(text, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "--allow-empty", "-m", "init")
        return tmp_path
    return make


def write(repo: Path, rel: str, text: str) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(text, encoding="utf-8")
