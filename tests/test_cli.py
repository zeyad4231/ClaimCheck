import re
from importlib.metadata import version

from typer.testing import CliRunner

from claimcheck.cli import app

runner = CliRunner()
ANSI = re.compile(r"\x1b\[[0-9;]*m")
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"}


def test_version_prints_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == version("claimcheck")


def test_check_runs_and_exits_zero():
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0
    assert "not implemented yet" in result.output


def test_check_help_lists_all_options():
    result = runner.invoke(app, ["check", "--help"], env=PLAIN_ENV)
    assert result.exit_code == 0
    output = ANSI.sub("", result.output)
    for option in ["--session", "--prompt-index", "--strict", "--json", "--no-llm"]:
        assert option in output
