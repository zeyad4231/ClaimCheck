import os
import subprocess

import pytest

from claimcheck.collectors.diff import MAX_LINES_PER_FILE, collect_changes


def git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text("one\ntwo\nthree\n")
    (tmp_path / "keep.py").write_text("x = 1\ny = 2\nz = 3\nw = 4\n")
    (tmp_path / ".gitignore").write_text("secret.env\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def by_path(changes):
    return {f.path: f for f in changes.files}


def test_modified_with_line_numbers(repo):
    (repo / "a.py").write_text("one\nTWO\nthree\nfour\n")
    f = by_path(collect_changes(repo))["a.py"]
    assert f.status == "modified"
    assert f.removed_lines == [(2, "two")]
    assert f.added_lines == [(2, "TWO"), (4, "four")]


def test_same_size_edit_with_unchanged_mtime(repo):
    # Regression (racy git): a same-size edit whose mtime equals the index's must still be seen.
    # Copying the index without its mtime made git trust the stale stat data and miss it.
    target = repo / "a.py"
    stamp = target.stat().st_mtime_ns
    target.write_text("one\ntwo\nTHREE\n")  # same size as before
    os.utime(target, ns=(stamp, stamp))
    os.utime(repo / ".git" / "index", ns=(stamp, stamp))
    assert by_path(collect_changes(repo))["a.py"].status == "modified"


def test_untracked_file_is_added(repo):
    (repo / "pkg").mkdir()
    (repo / "pkg" / "new.py").write_text("print(1)\n")
    f = by_path(collect_changes(repo))["pkg/new.py"]  # forward slashes on every OS
    assert f.status == "added" and f.added_lines == [(1, "print(1)")]


def test_deleted(repo):
    (repo / "a.py").unlink()
    f = by_path(collect_changes(repo))["a.py"]
    assert f.status == "deleted" and f.removed_lines[0] == (1, "one")


def test_plain_move_is_renamed(repo):
    (repo / "keep.py").rename(repo / "moved.py")  # not `git mv`: the user's index is untouched
    f = by_path(collect_changes(repo))["moved.py"]
    assert f.status == "renamed" and f.old_path == "keep.py"


def test_gitignored_file_excluded(repo):
    (repo / "secret.env").write_text("TOKEN=x\n")
    assert "secret.env" not in by_path(collect_changes(repo))


def test_binary_file(repo):
    (repo / "logo.bin").write_bytes(b"\x00\x01\x02binary")
    f = by_path(collect_changes(repo))["logo.bin"]
    assert f.status == "added" and f.is_binary and f.added_lines == []


def test_truncated_large_file(repo):
    (repo / "big.py").write_text("x\n" * (MAX_LINES_PER_FILE + 1))
    changes = collect_changes(repo)
    f = by_path(changes)["big.py"]
    assert f.truncated and len(f.added_lines) == MAX_LINES_PER_FILE
    assert any("big.py" in w for w in changes.warnings)


def test_real_index_untouched(repo):
    (repo / "new.py").write_text("x\n")
    collect_changes(repo)
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    assert status.strip() == "?? new.py"


def test_no_commits_everything_added(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "staged.py").write_text("a\n")
    git(tmp_path, "add", "staged.py")
    (tmp_path / "loose.py").write_text("b\n")
    changes = collect_changes(tmp_path)
    assert changes.is_git_repo and not changes.has_commits
    assert {f.path: f.status for f in changes.files} == {"staged.py": "added", "loose.py": "added"}


def test_not_a_repo(tmp_path):
    changes = collect_changes(tmp_path)
    assert not changes.is_git_repo and changes.files == []
    assert changes.warnings
