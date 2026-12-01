"""Diff collector (SPEC 5.2): what actually changed in the working tree since HEAD."""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from claimcheck.models import Changes, FileChange

MAX_LINES_PER_FILE = 2000
_STATUS = {"A": "added", "M": "modified", "T": "modified", "D": "deleted", "R": "renamed", "C": "added"}
_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _git(repo: Path, *args: str, env: dict | None = None, stdin: bytes = b"") -> tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=off", *args],
        check=False,  # callers inspect the return code
        input=stdin,
        capture_output=True,
        env=env,
    )
    return proc.returncode, proc.stdout.decode("utf-8", errors="replace")


def collect_changes(repo_path: str | Path) -> Changes:
    repo = Path(repo_path)
    try:
        code, out = _git(repo, "rev-parse", "--is-inside-work-tree")
    except FileNotFoundError:
        return Changes(is_git_repo=False, has_commits=False, warnings=["git is not installed; diff checks skipped."])
    if code != 0 or out.strip() != "true":
        return Changes(is_git_repo=False, has_commits=False, warnings=["Not a git repository; diff checks skipped."])

    has_commits = _git(repo, "rev-parse", "--verify", "-q", "HEAD")[0] == 0
    # No commits: diff against the empty tree (hash-object gives the right hash for SHA-1 or SHA-256 repos).
    base = "HEAD" if has_commits else _git(repo, "hash-object", "-t", "tree", "--stdin")[1].strip()
    root = _git(repo, "rev-parse", "--show-toplevel")[1].strip()
    changes = Changes(is_git_repo=True, has_commits=has_commits, root=root)

    # Stage everything into a throwaway copy of the index, so untracked files and plain `mv`
    # renames show up in git's own diff without touching the user's real index.
    # shortcut: `git add -A` writes unreachable blobs into .git/objects (gc removes them);
    # switch to per-file `git hash-object` if that ever matters.
    with tempfile.TemporaryDirectory() as tmp:
        tmp_index = Path(tmp) / "index"
        real_index = repo / _git(repo, "rev-parse", "--git-path", "index")[1].strip()
        if real_index.exists():
            # copy2 keeps the index mtime; a fresh mtime defeats git's racy-entry check and
            # same-size edits made right after the index was written would look unchanged.
            shutil.copy2(real_index, tmp_index)
        env = {**os.environ, "GIT_INDEX_FILE": str(tmp_index)}
        if _git(repo, "add", "-A", env=env)[0] != 0:
            changes.warnings.append("git add into a temporary index failed; diff checks skipped.")
            return changes
        _, names = _git(repo, "diff", "--cached", "-M", "--name-status", "-z", base, env=env)
        _, patch = _git(repo, "diff", "--cached", "-M", "--no-color", "--no-ext-diff", "-U0", base, env=env)

    tokens = names.split("\0")
    i = 0
    while i < len(tokens) and tokens[i]:
        letter = tokens[i][0]
        if letter in "RC":
            old, new = tokens[i + 1], tokens[i + 2]
            i += 3
        else:
            old, new = None, tokens[i + 1]
            i += 2
        status = _STATUS.get(letter, "modified")
        changes.files.append(
            FileChange(
                path=new.replace("\\", "/"),
                status=status,
                old_path=old.replace("\\", "/") if status == "renamed" else None,
            )
        )

    sections = re.split(r"^diff --git ", patch, flags=re.MULTILINE)[1:]
    if len(sections) != len(changes.files):
        changes.warnings.append("Could not match the patch to the file list; line content skipped.")
        return changes
    for fc, section in zip(changes.files, sections):
        _fill_lines(fc, section)
        if fc.truncated:
            changes.warnings.append(f"{fc.path}: over {MAX_LINES_PER_FILE} changed lines, truncated.")
    return changes


def _fill_lines(fc: FileChange, section: str) -> None:
    old_ln = new_ln = 0
    in_hunk = False
    for line in section.split("\n"):
        if not in_hunk:
            if line.startswith("Binary files ") or line == "GIT binary patch":
                fc.is_binary = True
                return
            if not line.startswith("@@"):
                continue
        if m := _HUNK.match(line):
            in_hunk = True
            old_ln, new_ln = int(m[1]), int(m[2])
            continue
        if line[:1] not in ("+", "-"):
            continue  # "\ No newline at end of file" or trailing empty string
        if len(fc.added_lines) + len(fc.removed_lines) >= MAX_LINES_PER_FILE:
            fc.truncated = True
            return
        text = line[1:].removesuffix("\r")
        if line[0] == "+":
            fc.added_lines.append((new_ln, text))
            new_ln += 1
        else:
            fc.removed_lines.append((old_ln, text))
            old_ln += 1
