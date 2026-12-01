import json
from pathlib import Path

from conftest import write
from typer.testing import CliRunner

from claimcheck.cli import app

runner = CliRunner()
SESSION = Path(__file__).parent / "fixtures" / "sessions" / "two_prompts.jsonl"
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"}


def dirty_repo(make_repo, monkeypatch):
    repo = make_repo({"app.py": "x = 1\n", "test_app.py": "def test_x():\n    assert 1\n"})
    (repo / "test_app.py").unlink()  # error: test file deleted
    write(repo, "app.py", "x = 2  # TODO\n")  # warnings: out of scope + TODO
    monkeypatch.chdir(repo)
    return repo


def test_receipt_end_to_end(make_repo, monkeypatch):
    repo = dirty_repo(make_repo, monkeypatch)
    result = runner.invoke(app, ["check", "--session", str(SESSION)], env=PLAIN_ENV)
    assert result.exit_code == 1  # error-level finding
    out = result.output
    assert "claim layer not built yet; running deterministic checks only" in out
    assert out.index("ERROR (1)") < out.index("WARN (3)") < out.index("Read first")
    assert "[tests_guard] test_app.py Test file deleted" in out
    assert "Tests: last run PASS: `uv run pytest -q` (4 passed)" in out
    [saved] = (repo / ".claimcheck" / "receipts").glob("*.md")
    assert "Test file deleted" in saved.read_text(encoding="utf-8")
    # the receipt folder ignores itself, so a second run doesn't see it as a new file
    again = json.loads(runner.invoke(app, ["check", "--no-llm", "--json", "--session", str(SESSION)]).stdout)
    assert not [f for f in again["findings"] if (f["file"] or "").startswith(".claimcheck")]


def test_json_output(make_repo, monkeypatch):
    dirty_repo(make_repo, monkeypatch)
    result = runner.invoke(app, ["check", "--no-llm", "--json", "--session", str(SESSION)])
    data = json.loads(result.stdout)
    assert result.exit_code == data["exit_code"] == 1
    assert {f["check"] for f in data["findings"]} == {"tests_guard", "scope", "stubs"}
    assert data["test_runs"][0]["verdict"] == "pass"


def test_internal_error_exit_code(make_repo, monkeypatch):
    monkeypatch.chdir(make_repo({}))
    result = runner.invoke(app, ["check", "--no-llm", "--session", "missing.jsonl"])
    assert result.exit_code == 2
    assert "claimcheck failed" in result.output


def test_bad_prompt_index_exit_code(make_repo, monkeypatch):
    monkeypatch.chdir(make_repo({}))
    result = runner.invoke(app, ["check", "--no-llm", "--session", str(SESSION), "--prompt-index", "9"])
    assert result.exit_code == 2
