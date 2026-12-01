"""Deterministic checks (SPEC 5.4). Each module exposes run(turn, changes, repo_path) -> list[Finding]."""

from pathlib import Path

from claimcheck.checks import deps, scope, stubs, symbols, tests_guard
from claimcheck.models import Changes, Finding, Turn

ALL_CHECKS = (tests_guard, scope, symbols, deps, stubs)


def run_all(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    return [finding for check in ALL_CHECKS for finding in check.run(turn, changes, repo_path)]
