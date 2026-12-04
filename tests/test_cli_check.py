import json
from pathlib import Path

from conftest import write
from typer.testing import CliRunner

from claimcheck.claims.schema import Claim, ClaimList, Extraction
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
    assert "OPENAI_API_KEY not set; running deterministic checks only" in out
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


def fake_extractor(monkeypatch, claims):
    """Replace the OpenAI call with a fixed ClaimList; returns the list of messages it received."""
    seen = []

    def fake(final_message, config, api_key, client=None):
        seen.append(final_message)
        return Extraction(claims=ClaimList(claims=claims), input_tokens=500, output_tokens=100, cost_usd=0.0001)
    monkeypatch.setattr("claimcheck.claims.verify.extract_claims", fake)
    return seen


def clean_repo_with_key(make_repo, monkeypatch, pyproject=""):
    repo = make_repo({"app.py": "x = 1\n", ".gitignore": ".env\n", "pyproject.toml": pyproject})
    (repo / ".env").write_text("OPENAI_API_KEY=dummy-not-used\n")
    monkeypatch.chdir(repo)
    return repo


def test_false_claim_listed_first_and_exits_1(make_repo, monkeypatch):
    clean_repo_with_key(make_repo, monkeypatch)
    seen = fake_extractor(monkeypatch, [
        Claim(quote="All 4 tests pass.", kind="tests_pass", subject=None),
        Claim(quote="Fixed parser.py.", kind="file_modified", subject="src/parser.py"),
    ])
    session = SESSION.parent / "two_prompts.jsonl"
    result = runner.invoke(app, ["check", "--session", str(session), "--prompt-index", "0"], env=PLAIN_ENV)
    out = result.output
    assert seen == ["One test still fails."]  # only the final message reaches the extractor
    assert result.exit_code == 1  # tests_pass is contradicted by the failing run in prompt 0
    assert out.index("FALSE CLAIMS (2)") < out.index("Model gpt-6-luna")
    assert "Claims: 2 checked: 2 false, 0 unverified, 0 verified" in out
    assert "LLM cost $0.000100" in out


def test_verified_claim_exits_0(make_repo, monkeypatch):
    clean_repo_with_key(make_repo, monkeypatch)
    fake_extractor(monkeypatch, [Claim(quote="All 4 tests pass.", kind="tests_pass", subject=None)])
    result = runner.invoke(app, ["check", "--session", str(SESSION)], env=PLAIN_ENV)
    assert result.exit_code == 0
    assert "VERIFIED CLAIMS (1)" in result.output and "last run `uv run pytest -q`: 4 passed" in result.output


def test_no_llm_never_calls_extractor(make_repo, monkeypatch):
    clean_repo_with_key(make_repo, monkeypatch)
    seen = fake_extractor(monkeypatch, [])
    result = runner.invoke(app, ["check", "--no-llm", "--session", str(SESSION)], env=PLAIN_ENV)
    assert seen == [] and result.exit_code == 0
    assert "Claims: skipped (--no-llm)" in result.output and "Model none" in result.output


def test_ignore_patterns_from_config(make_repo, monkeypatch):
    repo = clean_repo_with_key(make_repo, monkeypatch, '[tool.claimcheck]\nignore = ["docs/**"]\n')
    write(repo, "docs/guide.md", "new\n")
    result = runner.invoke(app, ["check", "--no-llm", "--json", "--session", str(SESSION)])
    assert not [f for f in json.loads(result.stdout)["findings"] if f["file"] == "docs/guide.md"]


def test_pycache_ignored_by_default(make_repo, monkeypatch):
    repo = clean_repo_with_key(make_repo, monkeypatch)
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "app.cpython-312.pyc").write_bytes(b"\x00compiled")
    write(repo, "pkg/__pycache__/mod.cpython-312.pyc", "x")
    write(repo, "loose.pyc", "x")
    result = runner.invoke(app, ["check", "--no-llm", "--json", "--session", str(SESSION)])
    data = json.loads(result.stdout)
    assert data["findings"] == [] and data["read_first"] == []
