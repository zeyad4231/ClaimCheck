"""`fibcheck install-plugin` / `uninstall-plugin`: every `claude` call is mocked."""

import json
import subprocess

import pytest
from typer.testing import CliRunner

from fibcheck import cli
from fibcheck.cli import app

runner = CliRunner()


class FakeClaude:
    """Stands in for `claude plugin ...`: keeps marketplace/plugin state, records calls."""

    def __init__(self, marketplaces=(), plugins=(), fail=None):
        self.marketplaces, self.plugins, self.fail, self.calls = list(marketplaces), list(plugins), fail, []

    def __call__(self, argv, **kwargs):
        args = argv[2:]  # drop "<path>/claude", "plugin"
        self.calls.append(args)
        out = ""
        if args == ["marketplace", "list", "--json"]:
            out = json.dumps([{"name": m} for m in self.marketplaces])
        elif args == ["list", "--json"]:
            out = json.dumps([{"id": p} for p in self.plugins])
        elif args and args[0] == self.fail:
            return subprocess.CompletedProcess(argv, 1, "", "boom")
        elif args[:2] == ["marketplace", "add"]:
            self.marketplaces.append("fibcheck")
        elif args[:2] == ["marketplace", "remove"]:
            self.marketplaces.remove(args[2])
        elif args[0] == "install":
            self.plugins.append(args[1])
        elif args[0] == "uninstall":
            self.plugins.remove(args[1])
        return subprocess.CompletedProcess(argv, 0, out, "")

    @property
    def actions(self):
        return [c for c in self.calls if "--json" not in c]


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "C:/bin/claude.exe")
    state = FakeClaude()
    monkeypatch.setattr(cli.subprocess, "run", state)
    return state


def test_install_runs_both_commands_then_is_idempotent(fake):
    first = runner.invoke(app, ["install-plugin"])
    assert first.exit_code == 0
    assert fake.actions == [["marketplace", "add", "zeyad4231/FibCheck"], ["install", "fibcheck@fibcheck"]]
    assert "Added marketplace 'fibcheck'" in first.output and "Installed plugin fibcheck@fibcheck" in first.output
    second = runner.invoke(app, ["install-plugin"])
    assert second.exit_code == 0 and len(fake.actions) == 2  # nothing run again
    assert "already added" in second.output and "already installed" in second.output


def test_uninstall_reverses_and_is_idempotent(fake):
    fake.marketplaces, fake.plugins = ["fibcheck", "other"], ["fibcheck@fibcheck"]
    assert runner.invoke(app, ["uninstall-plugin"]).exit_code == 0
    assert fake.actions == [["uninstall", "fibcheck@fibcheck"], ["marketplace", "remove", "fibcheck"]]
    assert fake.marketplaces == ["other"]
    again = runner.invoke(app, ["uninstall-plugin"])
    assert again.exit_code == 0 and len(fake.actions) == 2 and "not installed" in again.output


def test_missing_claude_cli(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    result = runner.invoke(app, ["install-plugin"])
    assert result.exit_code == 1 and "`claude` not found on PATH" in result.output


def test_failed_step_stops_with_its_error(fake):
    fake.fail = "marketplace"  # `marketplace add` fails
    result = runner.invoke(app, ["install-plugin"])
    assert result.exit_code == 1 and "boom" in result.output
    assert ["install", "fibcheck@fibcheck"] not in fake.actions
