"""Helpers shared by the deterministic checks."""

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from claimcheck.models import Changes, FileChange

PROJECT_TIMEOUT_S = 30
_MARKER = "__CLAIMCHECK__"


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def changed_py_files(changes: Changes) -> list[FileChange]:
    """Python files that exist after the change (added, modified, renamed)."""
    return [f for f in changes.files if f.path.endswith(".py") and f.status != "deleted" and not f.is_binary]


def added_line_numbers(fc: FileChange) -> set[int]:
    return {n for n, _ in fc.added_lines}


def parse_file(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_bytes().decode("utf-8", errors="replace"), filename=str(path))
    except (OSError, SyntaxError, ValueError):
        return None


def _same_case(s: str) -> str:
    return s.casefold() if os.name == "nt" else s


def repo_relative(path: str, repo: Path) -> str | None:
    """Turn a transcript path (absolute or relative) into a repo-relative forward-slash path."""
    p = Path(path)
    if not p.is_absolute():
        p = repo / p
    full, root = p.resolve().as_posix(), repo.resolve().as_posix().rstrip("/")
    if _same_case(full).startswith(_same_case(root) + "/"):
        return full[len(root) + 1 :]
    return None


def path_key(path: str) -> str:
    return _same_case(path.replace("\\", "/"))


def project_python(repo: Path) -> str:
    for candidate in (repo / ".venv" / "Scripts" / "python.exe", repo / ".venv" / "bin" / "python"):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def run_in_project(repo: Path, script: str, payload) -> object | None:
    """Run `script` in the project's interpreter (isolated mode, outside the repo); None on failure.

    The script reads JSON from stdin and must print _MARKER + json.dumps(result) as its last output.
    """
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.run(
                [project_python(repo), "-I", "-c", script],
                input=json.dumps(payload).encode(),
                capture_output=True,
                cwd=tmp,
                timeout=PROJECT_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
    out = proc.stdout.decode("utf-8", errors="replace")
    if _MARKER not in out:
        return None
    try:
        return json.loads(out.rsplit(_MARKER, 1)[1])
    except ValueError:
        return None


# --- imports -------------------------------------------------------------------------------


def _catches_import_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    names = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(isinstance(n, ast.Name) and n.id in {"ImportError", "ModuleNotFoundError", "Exception"} for n in names)


def optional_imports(tree: ast.Module) -> set[int]:
    """ids of import nodes guarded by try/except ImportError or `if TYPE_CHECKING:`."""
    guarded: set[int] = set()
    for node in ast.walk(tree):
        bodies = []
        if isinstance(node, ast.Try) and any(_catches_import_error(h) for h in node.handlers) or isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            bodies = node.body
        for stmt in bodies:
            guarded.update(id(n) for n in ast.walk(stmt) if isinstance(n, ast.Import | ast.ImportFrom))
    return guarded


def added_imports(changes: Changes, repo: Path) -> list[tuple[FileChange, ast.Import | ast.ImportFrom]]:
    """Import statements on added lines of changed .py files (optional/guarded imports excluded)."""
    found = []
    for fc in changed_py_files(changes):
        tree = parse_file(repo / fc.path)
        if tree is None:
            continue
        lines, guarded = added_line_numbers(fc), optional_imports(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom) and node.lineno in lines and id(node) not in guarded:
                found.append((fc, node))
    return found


def local_roots(repo: Path, file_rel: str) -> list[Path]:
    """Where a project-local absolute import can live: the file's own folder, repo root, src/."""
    return [(repo / file_rel).parent, repo, repo / "src"]


def module_location(base: Path, dotted: str) -> Path | None:
    """File (module.py / package __init__.py) or namespace-package folder for `dotted` under `base`."""
    p = base.joinpath(*dotted.split(".")) if dotted else base
    if p.with_suffix(".py").is_file():
        return p.with_suffix(".py")
    if (p / "__init__.py").is_file():
        return p / "__init__.py"
    return p if p.is_dir() else None


def is_local_top(repo: Path, file_rel: str, top: str) -> bool:
    return any(module_location(root, top) for root in local_roots(repo, file_rel))
