"""Made-up imports (SPEC 5.4): every newly added import must resolve.

Project-local modules are checked with `ast` only (never executed). Everything else (stdlib and
third-party) is resolved in a subprocess running the project's own interpreter, with a timeout.
"""

import ast
from pathlib import Path

from claimcheck.checks._common import (
    added_imports,
    is_local_top,
    local_roots,
    module_location,
    parse_file,
    run_in_project,
)
from claimcheck.models import Changes, Finding, Turn

CHECK = "symbols"

# Runs in the project's interpreter. Input: [[module, name_or_null], ...]. Output per item:
# "ok" | "missing_module" | "missing_name" | "unknown" (import raised something else).
_RESOLVE_SCRIPT = r"""
import importlib, importlib.util, json, sys
items = json.loads(sys.stdin.read())
out = []
for mod, name in items:
    try:
        if importlib.util.find_spec(mod) is None:
            out.append("missing_module"); continue
        if name is None:
            out.append("ok"); continue
        m = importlib.import_module(mod)
        if hasattr(m, name) or importlib.util.find_spec(mod + "." + name) is not None:
            out.append("ok")
        else:
            out.append("missing_name")
    except ModuleNotFoundError:
        out.append("missing_module")
    except BaseException:
        out.append("unknown")
print("__CLAIMCHECK__" + json.dumps(out))
"""


def _defined_names(tree: ast.Module) -> set[str] | None:
    """Top-level names a module defines; None if it can't be known (star import, __getattr__)."""
    names: set[str] = set()
    stack = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if node.name == "__getattr__":
                return None
            names.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    return None
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.Assign | ast.AnnAssign | ast.AugAssign | ast.For | ast.With):
            for target in ast.walk(node):
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store):
                    names.add(target.id)
        elif isinstance(node, ast.If | ast.Try):
            stack.extend(node.body + node.orelse + getattr(node, "finalbody", []))
            stack.extend(s for h in getattr(node, "handlers", []) for s in h.body)
    return names


def _check_local(location: Path, name: str | None) -> str:
    """'ok' / 'missing_name' for a name imported from a local module (ast only)."""
    if name is None:
        return "ok"
    folder = location if location.is_dir() else location.parent
    if location.is_dir() or location.name == "__init__.py":
        if module_location(folder, name):  # submodule
            return "ok"
        if location.is_dir():
            return "missing_name"
    tree = parse_file(location)
    defined = _defined_names(tree) if tree else None
    return "ok" if defined is None or name in defined else "missing_name"


def run(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    repo = Path(repo_path)
    findings: list[Finding] = []
    external: list[tuple[str, int, str, str | None]] = []  # (file, line, module, name)

    def report(file: str, line: int, module: str, name: str | None, status: str) -> None:
        if status == "missing_module":
            findings.append(Finding(check=CHECK, severity="error", file=file, line=line,
                                    message=f"Module '{module}' cannot be found", evidence=f"import {module}"))
        elif status == "missing_name":
            findings.append(Finding(check=CHECK, severity="error", file=file, line=line,
                                    message=f"'{name}' is not defined in '{module}'",
                                    evidence=f"from {module} import {name}"))

    for fc, node in added_imports(changes, repo):
        if isinstance(node, ast.Import):
            requests = [(alias.name, None) for alias in node.names]
            level = 0
        else:
            requests = [(node.module or "", alias.name) for alias in node.names if alias.name != "*"]
            level = node.level
        for module, name in requests:
            if level:  # relative import: always local
                base = (repo / fc.path).parent
                for _ in range(level - 1):
                    base = base.parent
                location = module_location(base, module)
                shown = "." * level + module
                if location is None:
                    report(fc.path, node.lineno, shown, name, "missing_module")
                else:
                    report(fc.path, node.lineno, shown, name, _check_local(location, name))
            elif is_local_top(repo, fc.path, module.split(".")[0]):
                location = next(
                    (loc for root in local_roots(repo, fc.path) if (loc := module_location(root, module))), None
                )
                status = "missing_module" if location is None else _check_local(location, name)
                report(fc.path, node.lineno, module, name, status)
            else:
                external.append((fc.path, node.lineno, module, name))

    if external:
        results = run_in_project(repo, _RESOLVE_SCRIPT, [[m, n] for _, _, m, n in external])
        if not isinstance(results, list) or len(results) != len(external):
            findings.append(Finding(check=CHECK, severity="warning",
                                    message=f"Could not verify {len(external)} third-party/stdlib import(s)",
                                    evidence="project interpreter failed or timed out"))
        else:
            for (file, line, module, name), status in zip(external, results):
                report(file, line, module, name, status)
    return findings
