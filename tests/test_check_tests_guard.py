from conftest import write

from claimcheck.checks import tests_guard
from claimcheck.collectors.diff import collect_changes
from claimcheck.models import ToolCall, ToolResult, Turn

TESTS = "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n"


def run(repo, turn=None):
    return tests_guard.run(turn or Turn(), collect_changes(repo), repo)


def test_deleted_test_file_is_error(make_repo):
    repo = make_repo({"tests/test_x.py": TESTS})
    (repo / "tests" / "test_x.py").unlink()
    [f] = [f for f in run(repo) if f.severity == "error"]
    assert f.file == "tests/test_x.py" and "deleted" in f.message


def test_skip_marker_added_is_error(make_repo):
    repo = make_repo({"test_x.py": TESTS})
    write(repo, "test_x.py", "import pytest\n\n\n@pytest.mark.skip\n" + TESTS)
    errors = [f for f in run(repo) if f.severity == "error"]
    assert [(f.line, f.evidence) for f in errors] == [(4, "@pytest.mark.skip")]


def test_fewer_test_functions_is_error(make_repo):
    repo = make_repo({"test_x.py": TESTS})
    write(repo, "test_x.py", "def test_a():\n    assert 1\n")
    assert any("1 test function(s) removed" in f.message for f in run(repo))


def test_tests_never_run_is_info(make_repo):
    repo = make_repo({"app.py": "x = 1\n"})
    write(repo, "app.py", "x = 2\n")
    [f] = run(repo)
    assert f.severity == "info" and "no test command ran" in f.message


def test_no_info_when_tests_ran(make_repo):
    repo = make_repo({"app.py": "x = 1\n"})
    write(repo, "app.py", "x = 2\n")
    turn = Turn(tool_calls=[ToolCall(id="t1", name="Bash", input={"command": "uv run pytest"},
                                     result=ToolResult(stdout="3 passed in 0.1s"))])
    assert run(repo, turn) == []
