"""Undeclared dependencies (SPEC 5.4): new third-party imports must be declared."""

import ast
import re
import sys
import tomllib
from pathlib import Path

from claimcheck.checks._common import added_imports, is_local_top, run_in_project
from claimcheck.models import Changes, Finding, Turn

CHECK = "deps"

# packages_distributions() must describe the *project's* environment, so it runs there.
_DISTS_SCRIPT = r"""
import importlib.metadata, json
print("__CLAIMCHECK__" + json.dumps(importlib.metadata.packages_distributions()))
"""


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement_name(spec: str) -> str:
    return _canonical(re.split(r"[\s<>=!~;\[@(]", spec.strip(), maxsplit=1)[0])


def declared_dependencies(repo: Path) -> set[str] | None:
    """Canonical names from pyproject.toml and requirements*.txt; None if neither file exists."""
    found = False
    names: set[str] = set()
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        found = True
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))  # utf-8-sig: PowerShell 5.1 writes a BOM
        except (OSError, ValueError):
            data = {}
        project = data.get("project", {})
        names.add(_canonical(project.get("name", "")))
        specs = list(project.get("dependencies", []))
        for group in [*project.get("optional-dependencies", {}).values(), *data.get("dependency-groups", {}).values()]:
            specs.extend(s for s in group if isinstance(s, str))  # skip {include-group = ...}
        names.update(_requirement_name(s) for s in specs)
    for req in repo.glob("requirements*.txt"):
        found = True
        for line in req.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-"):
                names.add(_requirement_name(line))
    return names if found else None


def run(turn: Turn, changes: Changes, repo_path: str | Path) -> list[Finding]:
    repo = Path(repo_path)
    declared = declared_dependencies(repo)
    if declared is None:
        return []  # no manifest to compare against

    candidates: list[tuple[str, int, str]] = []  # (file, line, top-level module)
    for fc, node in added_imports(changes, repo):
        if isinstance(node, ast.ImportFrom) and node.level:
            continue
        modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
        for module in modules:
            top = module.split(".")[0]
            if top and top not in sys.stdlib_module_names and not is_local_top(repo, fc.path, top):
                candidates.append((fc.path, node.lineno, top))
    if not candidates:
        return []

    mapping = run_in_project(repo, _DISTS_SCRIPT, None)
    mapping = mapping if isinstance(mapping, dict) else {}
    findings, seen = [], set()
    for file, line, top in candidates:
        dists = mapping.get(top) or [top]  # not installed: guess the distribution has the import's name
        if any(_canonical(d) in declared for d in dists) or (file, top) in seen:
            continue
        seen.add((file, top))
        findings.append(Finding(
            check=CHECK, severity="warning", file=file, line=line,
            message=f"'{top}' is imported but '{dists[0]}' is not declared in pyproject.toml/requirements",
            evidence=f"import {top}",
        ))
    return findings
