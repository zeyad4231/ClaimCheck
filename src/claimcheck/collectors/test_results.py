"""Test-result parser (SPEC 5.3): read test outcomes from shell stdout/stderr (no exit codes exist)."""

import re

from claimcheck.models import TestRun, Turn

SHELL_TOOLS = {"Bash", "PowerShell"}
_TEST_COMMAND = re.compile(r"\bpytest\b|-m\s+unittest\b")
_PYTEST_SUMMARY = re.compile(r"\b\d+ (?:passed|failed|errors?)\b|no tests ran", re.IGNORECASE)
_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests?", re.MULTILINE)
_UNITTEST_FAILED = re.compile(r"^FAILED \(([^)]*)\)", re.MULTILINE)


def _count(pattern: str, text: str) -> int:
    m = re.search(pattern, text)
    return int(m[1]) if m else 0


def parse_test_output(command: str, output: str, interrupted: bool = False) -> TestRun:
    if re.search(r"\bpytest\b", command):
        run = TestRun(command=command, runner="pytest", verdict="unknown")
        summaries = [line for line in output.splitlines() if _PYTEST_SUMMARY.search(line)]
        if interrupted or not summaries:
            return run
        last = summaries[-1]
        run.passed = _count(r"(\d+) passed", last)
        run.failed = _count(r"(\d+) failed", last)
        run.errors = _count(r"(\d+) errors?", last)
        run.ran = run.passed + run.failed + run.errors
        if run.failed or run.errors or re.search("no tests ran", last, re.IGNORECASE):
            run.verdict = "fail"
        elif run.passed:
            run.verdict = "pass"
        return run

    run = TestRun(command=command, runner="unittest", verdict="unknown")
    ran = _UNITTEST_RAN.findall(output)
    if interrupted or not ran:
        return run
    run.ran = int(ran[-1])
    if failed := _UNITTEST_FAILED.findall(output):
        run.failed = _count(r"failures=(\d+)", failed[-1])
        run.errors = _count(r"errors=(\d+)", failed[-1])
        run.verdict = "fail"
    elif run.ran == 0:
        run.verdict = "fail"
    elif re.search(r"^OK\b", output, re.MULTILINE):
        run.failed = run.errors = 0
        run.verdict = "pass"
    if run.failed is not None:
        run.passed = run.ran - run.failed - run.errors
    return run


def parse_test_runs(turn: Turn) -> list[TestRun]:
    runs = []
    for call in turn.tool_calls:
        command = call.input.get("command")
        if call.name in SHELL_TOOLS and isinstance(command, str) and _TEST_COMMAND.search(command):
            result = call.result
            output = f"{result.stdout}\n{result.stderr}" if result else ""
            runs.append(parse_test_output(command, output, interrupted=result is None or result.interrupted))
    return runs
