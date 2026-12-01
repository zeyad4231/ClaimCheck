"""Out-of-scope edits (SPEC 5.4, decision 3).

An existing file that changed is in scope if the prompt mentions it, or the agent read it
(Read file, or Glob/Grep over it or a parent folder) before its first Write/Edit of it.
"""

from pathlib import Path

from claimcheck.checks._common import path_key, repo_relative
from claimcheck.models import Changes, Finding, Turn

CHECK = "scope"
WRITE_TOOLS = {"Write", "Edit"}
READ_TOOLS = {"Read", "Glob", "Grep"}


def run(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    repo = Path(repo_path)
    prompt = path_key(turn.prompt)
    first_edit: dict[str, int] = {}
    reads: list[tuple[int, str]] = []  # (tool call index, repo-relative path key)
    for i, call in enumerate(turn.tool_calls):
        target = call.input.get("file_path") or (call.input.get("path") if call.name in READ_TOOLS else None)
        rel = repo_relative(target, repo) if isinstance(target, str) and target else None
        if rel is None:
            continue
        if call.name in WRITE_TOOLS:
            first_edit.setdefault(path_key(rel), i)
        elif call.name in READ_TOOLS:
            reads.append((i, path_key(rel)))

    findings: list[Finding] = []
    for fc in changes.files:
        key = path_key(fc.old_path or fc.path)
        if fc.status == "added":
            findings.append(Finding(check=CHECK, severity="info", file=fc.path, message="New file created"))
            continue
        name = key.rsplit("/", 1)[-1]
        if key in prompt or name in prompt:
            continue
        edited_at = first_edit.get(key, len(turn.tool_calls))
        if any(i < edited_at and (r == key or key.startswith(r + "/")) for i, r in reads):
            continue
        how = f"edited at tool call #{edited_at + 1}" if key in first_edit else "not edited via Write/Edit this turn"
        findings.append(Finding(
            check=CHECK, severity="warning", file=fc.path,
            message=f"Existing file {fc.status} without being mentioned in the prompt or read first",
            evidence=f"{how}; never read before that",
        ))
    return findings
