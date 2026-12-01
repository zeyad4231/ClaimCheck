"""Tests deleted or skipped, and tests never run (SPEC 5.4)."""

import re
from pathlib import Path

from claimcheck.checks._common import is_test_file
from claimcheck.collectors.test_results import parse_test_runs
from claimcheck.models import Changes, Finding, Turn

CHECK = "tests_guard"
_SKIP = re.compile(r"@pytest\.mark\.(skip|skipif|xfail)\b|@unittest\.(skip|skipIf|skipUnless|expectedFailure)\b")
_TEST_DEF = re.compile(r"^\s*(async\s+)?def test\w*\s*\(")


def run(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    findings: list[Finding] = []
    for fc in changes.files:
        was_test = is_test_file(fc.old_path or fc.path)
        if was_test and (fc.status == "deleted" or not is_test_file(fc.path)):
            findings.append(Finding(check=CHECK, severity="error", file=fc.old_path or fc.path,
                                    message="Test file deleted", evidence=f"status: {fc.status}"))
            continue
        if not fc.path.endswith(".py"):
            continue
        for line, text in fc.added_lines:
            if m := _SKIP.search(text):
                findings.append(Finding(check=CHECK, severity="error", file=fc.path, line=line,
                                        message=f"Test skip/xfail marker added ({m[0]})", evidence=text.strip()))
        removed = sum(bool(_TEST_DEF.match(t)) for _, t in fc.removed_lines)
        added = sum(bool(_TEST_DEF.match(t)) for _, t in fc.added_lines)
        if removed > added:
            findings.append(Finding(check=CHECK, severity="error", file=fc.path,
                                    message=f"{removed - added} test function(s) removed",
                                    evidence=f"{removed} test def(s) removed, {added} added"))

    py_changed = [f.path for f in changes.files if f.path.endswith(".py")]
    if py_changed and not parse_test_runs(turn):
        findings.append(Finding(check=CHECK, severity="info",
                                message="Python files changed but no test command ran in this turn",
                                evidence=", ".join(py_changed[:5]) + (" ..." if len(py_changed) > 5 else "")))
    return findings
