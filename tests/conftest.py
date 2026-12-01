import subprocess
from pathlib import Path

import pytest

from claimcheck.config import load_api_key

REPO_ROOT = Path(__file__).parent.parent


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="run tests that call the real OpenAI API")


def pytest_collection_modifyitems(config, items):
    has_key = load_api_key(REPO_ROOT) is not None
    for item in items:
        if "live" in item.keywords and not (config.getoption("--live") and has_key):
            item.add_marker(pytest.mark.skip(reason="live test: needs --live and OPENAI_API_KEY"))


@pytest.fixture(autouse=True)
def no_api_key(request, monkeypatch):
    """Offline by default: no test can reach OpenAI unless it is marked live."""
    if "live" not in request.keywords:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)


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
