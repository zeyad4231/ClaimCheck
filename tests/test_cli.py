import re
from importlib.metadata import version
from pathlib import Path

from typer.testing import CliRunner

from claimcheck.cli import app

runner = CliRunner()
ANSI = re.compile(r"\x1b\[[0-9;]*m")
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"}


def test_version_prints_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == version("claimcheck")


def test_check_runs_and_exits_zero(make_repo, monkeypatch):
    monkeypatch.chdir(make_repo({"app.py": "x = 1\n"}))  # clean repo: nothing changed
    session = Path(__file__).parent / "fixtures" / "sessions" / "two_prompts.jsonl"
    result = runner.invoke(app, ["check", "--no-llm", "--session", str(session)], env=PLAIN_ENV)
    assert result.exit_code == 0
    assert "No findings." in result.output


def test_check_help_lists_all_options():
    result = runner.invoke(app, ["check", "--help"], env=PLAIN_ENV)
    assert result.exit_code == 0
    output = ANSI.sub("", result.output)
    for option in ["--session", "--prompt-index", "--strict", "--json", "--no-llm"]:
        assert option in output
