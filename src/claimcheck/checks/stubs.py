"""Silent stubs (SPEC 5.4): swallowed exceptions, empty function bodies, TODO/FIXME on added lines."""

import ast
import re
from pathlib import Path

from claimcheck.checks._common import added_line_numbers, changed_py_files, parse_file
from claimcheck.models import Changes, Finding, Turn

CHECK = "stubs"
_TODO = re.compile(r"\b(TODO|FIXME)\b")
_EXEMPT_DECORATORS = {"abstractmethod", "overload"}


def _is_stub_body(body: list[ast.stmt]) -> bool:
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]  # docstring
    if len(body) != 1:
        return False
    stmt = body[0]
    if isinstance(stmt, ast.Pass):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
        return True
    if isinstance(stmt, ast.Raise) and stmt.exc is not None:
        exc = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
        return isinstance(exc, ast.Name) and exc.id == "NotImplementedError"
    return False


def _decorator_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    return {ast.unparse(d).split("(")[0].rsplit(".", 1)[-1] for d in node.decorator_list}


def run(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    repo = Path(repo_path)
    findings: list[Finding] = []
    for fc in changed_py_files(changes):
        added = added_line_numbers(fc)
        for line, text in fc.added_lines:
            if _TODO.search(text):
                findings.append(Finding(check=CHECK, severity="warning", file=fc.path, line=line,
                                        message="TODO/FIXME added", evidence=text.strip()))
        tree = parse_file(repo / fc.path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ExceptHandler)
                and node.lineno in added
                and len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
                and (node.type is None or ast.unparse(node.type) in {"Exception", "BaseException"})
            ):
                findings.append(Finding(check=CHECK, severity="warning", file=fc.path, line=node.lineno,
                                        message="Exception silently swallowed",
                                        evidence=f"except {ast.unparse(node.type)}: pass" if node.type else "except: pass"))
            elif (
                isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
                and node.lineno in added
                and _is_stub_body(node.body)
                and not _decorator_names(node) & _EXEMPT_DECORATORS
            ):
                findings.append(Finding(check=CHECK, severity="warning", file=fc.path, line=node.lineno,
                                        message=f"Function '{node.name}' is only a stub",
                                        evidence=ast.unparse(node.body[-1])))
    return findings
