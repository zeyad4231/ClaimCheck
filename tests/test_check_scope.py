from conftest import write

from claimcheck.checks import scope
from claimcheck.collectors.diff import collect_changes
from claimcheck.models import ToolCall, Turn


def call(i, name, **inp):
    return ToolCall(id=f"t{i}", name=name, input=inp)


def findings(repo, turn):
    return {f.file: f.severity for f in scope.run(turn, collect_changes(repo), repo)}


def test_scope_rules(make_repo):
    repo = make_repo({f"src/{n}.py": "x = 1\n" for n in ("mentioned", "read", "grepped", "late", "sneaky")})
    for n in ("mentioned", "read", "grepped", "late", "sneaky"):
        write(repo, f"src/{n}.py", "x = 2\n")
    write(repo, "src/new.py", "y = 1\n")
    turn = Turn(
        prompt="Please fix src\\mentioned.py",
        tool_calls=[
            call(1, "Read", file_path=str(repo / "src" / "read.py")),  # absolute path, read first
            call(2, "Edit", file_path=str(repo / "src" / "read.py")),
            call(3, "Grep", pattern="x", path="src/grepped.py"),  # relative path
            call(4, "Edit", file_path="src/grepped.py"),
            call(5, "Edit", file_path=str(repo / "src" / "late.py")),
            call(6, "Read", file_path=str(repo / "src" / "late.py")),  # read only after editing
        ],
    )
    assert findings(repo, turn) == {"src/late.py": "warning", "src/sneaky.py": "warning", "src/new.py": "info"}


def test_folder_read_covers_files_inside(make_repo):
    repo = make_repo({"pkg/a.py": "x = 1\n"})
    write(repo, "pkg/a.py", "x = 2\n")
    turn = Turn(tool_calls=[call(1, "Glob", pattern="*.py", path=str(repo / "pkg"))])
    assert findings(repo, turn) == {}
