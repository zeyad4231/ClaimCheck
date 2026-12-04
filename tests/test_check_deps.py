from conftest import write

from claimcheck.checks import deps
from claimcheck.collectors.diff import collect_changes
from claimcheck.models import Turn

PYPROJECT = """\
[project]
name = "demo"
dependencies = ["typer>=0.9"]

[dependency-groups]
dev = ["pytest>=8"]
"""


def test_undeclared_third_party_import(make_repo):
    repo = make_repo({"pyproject.toml": PYPROJECT, "demo/__init__.py": ""})
    write(repo, "demo/app.py", "import json\nimport typer\nimport pytest\nimport pydantic\nfrom demo import app\n")
    found = [(f.line, f.severity, f.evidence) for f in deps.run(Turn(), collect_changes(repo), repo)]
    assert found == [(4, "warning", "import pydantic")]  # stdlib, declared, dev group and local are fine


def test_requirements_txt_counts(make_repo):
    repo = make_repo({"requirements.txt": "pydantic==2.*  # models\n"})
    write(repo, "app.py", "import pydantic\n")
    assert deps.run(Turn(), collect_changes(repo), repo) == []


def test_no_manifest_skips_check(make_repo):
    repo = make_repo({})
    write(repo, "app.py", "import pydantic\n")
    assert deps.run(Turn(), collect_changes(repo), repo) == []


def test_manifests_with_bom(tmp_path):
    (tmp_path / "pyproject.toml").write_bytes(b'\xef\xbb\xbf[project]\nname = "x"\ndependencies = ["requests"]\n')
    (tmp_path / "requirements.txt").write_bytes(b"\xef\xbb\xbfrich\n")
    assert {"requests", "rich"} <= deps.declared_dependencies(tmp_path)
