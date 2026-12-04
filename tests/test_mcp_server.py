import json

from test_cli_check import SESSION, dirty_repo

from claimcheck.mcp_server import verify_diff


def test_verify_diff_returns_receipt_json(make_repo, monkeypatch):
    dirty_repo(make_repo, monkeypatch)
    data = json.loads(verify_diff(str(SESSION)))
    assert data["exit_code"] == 1 and data["blocking"] is False
    assert {f["check"] for f in data["findings"]} == {"tests_guard", "scope", "stubs"}
    assert json.loads(verify_diff(str(SESSION), strict=True))["blocking"] is True


def test_verify_diff_errors_are_json(make_repo, monkeypatch, tmp_path):
    dirty_repo(make_repo, monkeypatch)
    assert "error" in json.loads(verify_diff(str(tmp_path / "missing.jsonl")))
