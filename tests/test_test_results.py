from pathlib import Path

import pytest

from claimcheck.collectors.test_results import parse_test_output, parse_test_runs
from claimcheck.collectors.transcript import load_turn

SESSIONS = Path(__file__).parent / "fixtures" / "sessions"


@pytest.mark.parametrize(
    ("output", "verdict", "passed", "failed", "errors"),
    [
        ("tests/test_a.py ...\n===== 3 passed in 0.42s =====", "pass", 3, 0, 0),
        ("FAILED tests/test_a.py::test_x\n=== 1 failed, 2 passed in 0.3s ===", "fail", 2, 1, 0),
        ("=== 2 passed, 1 error in 0.3s ===", "fail", 2, 0, 1),
        ("collected 0 items\n=== no tests ran in 0.01s ===", "fail", 0, 0, 0),
        ("ImportError while loading conftest", "unknown", None, None, None),
    ],
)
def test_pytest(output, verdict, passed, failed, errors):
    run = parse_test_output("uv run pytest", output)
    assert (run.runner, run.verdict) == ("pytest", verdict)
    assert (run.passed, run.failed, run.errors) == (passed, failed, errors)


@pytest.mark.parametrize(
    ("output", "verdict", "ran", "passed"),
    [
        ("....\n------\nRan 4 tests in 0.01s\n\nOK", "pass", 4, 4),
        ("Ran 5 tests in 0.02s\n\nFAILED (failures=1, errors=1)", "fail", 5, 3),
        ("Ran 0 tests in 0.00s\n\nNO TESTS RAN", "fail", 0, None),
        ("Traceback (most recent call last):", "unknown", None, None),
    ],
)
def test_unittest(output, verdict, ran, passed):
    run = parse_test_output("python -m unittest", output)
    assert (run.runner, run.verdict, run.ran, run.passed) == ("unittest", verdict, ran, passed)


def test_interrupted_is_unknown():
    assert parse_test_output("pytest", "3 passed in 0.1s", interrupted=True).verdict == "unknown"


def test_parse_test_runs_from_turn():
    runs = parse_test_runs(load_turn(SESSIONS / "two_prompts.jsonl", prompt_index=0))
    assert [(r.command, r.verdict) for r in runs] == [("uv run pytest", "fail")]
    runs = parse_test_runs(load_turn(SESSIONS / "two_prompts.jsonl"))
    assert [(r.command, r.verdict, r.passed) for r in runs] == [("uv run pytest -q", "pass", 4)]


def test_interrupted_turn_and_non_test_commands():
    runs = parse_test_runs(load_turn(SESSIONS / "interrupted.jsonl"))
    assert [(r.command, r.verdict) for r in runs] == [("python -m pytest", "unknown")]
