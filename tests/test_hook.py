import json

from test_cli_check import SESSION, dirty_repo
from typer.testing import CliRunner

from claimcheck.cli import app

runner = CliRunner()


def run_hook(payload, *args):
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    result = runner.invoke(app, ["hook", *args], input=stdin)
    assert result.exit_code == 0  # the hook never fails Claude Code
    return json.loads(result.stdout) if result.stdout.strip() else None


def payload(repo, transcript=SESSION):
    return {"session_id": "s", "transcript_path": str(transcript), "cwd": str(repo),
            "hook_event_name": "Stop", "stop_hook_active": False}


def test_stop_hook_active_exits_silently(make_repo, monkeypatch):
    repo = dirty_repo(make_repo, monkeypatch)
    assert run_hook({**payload(repo), "stop_hook_active": True}, "--strict") is None


def test_report_mode_shows_summary_never_blocks(make_repo, monkeypatch):
    repo = dirty_repo(make_repo, monkeypatch)
    out = run_hook(payload(repo))
    assert "decision" not in out
    assert out["systemMessage"].startswith("ClaimCheck: 1 error(s), 3 warning(s).")
    assert ".claimcheck" in out["systemMessage"]


def test_strict_flag_blocks_with_reason(make_repo, monkeypatch):
    repo = dirty_repo(make_repo, monkeypatch)
    out = run_hook(payload(repo), "--strict")
    assert out["decision"] == "block"
    assert "Test file deleted" in out["reason"] and "TODO" not in out["reason"]  # errors only, no warnings


def test_strict_from_config_blocks(make_repo, monkeypatch):
    repo = dirty_repo(make_repo, monkeypatch)
    (repo / "pyproject.toml").write_text("[tool.claimcheck]\nstrict = true\n", encoding="utf-8")
    assert run_hook(payload(repo))["decision"] == "block"


def test_strict_clean_run_does_not_block(make_repo, monkeypatch):
    repo = make_repo({"app.py": "x = 1\n"})
    monkeypatch.chdir(repo)
    out = run_hook(payload(repo), "--strict")
    assert "decision" not in out and "no problems found" in out["systemMessage"]


def test_last_assistant_message_used_when_transcript_lags(make_repo, monkeypatch, tmp_path):
    repo = make_repo({"app.py": "x = 1\n"})
    lagging = tmp_path / "lag.jsonl"
    lagging.write_text(json.dumps({"type": "user", "origin": {"kind": "human"}, "message": {"content": "Hi"}}))
    seen = []
    monkeypatch.setattr("claimcheck.cli.build_receipt", lambda s, turn, *a, **k: seen.append(turn.final_message))
    run_hook({**payload(repo, lagging), "last_assistant_message": "Done, tests pass."})
    assert seen == ["Done, tests pass."]


def test_broken_input_never_crashes(make_repo, monkeypatch, tmp_path):
    repo = dirty_repo(make_repo, monkeypatch)
    for bad in [payload(repo, tmp_path / "missing.jsonl"), "{not json", {"cwd": str(repo)}]:
        assert run_hook(bad)["systemMessage"].startswith("ClaimCheck hook skipped:")
