from conftest import write

from claimcheck.checks import symbols
from claimcheck.collectors.diff import collect_changes
from claimcheck.models import Turn

NEW_CODE = """\
import json
import notarealmodule_xyz
from json import nope_xyz
from os import path
from pkg.util import helper, missing_helper
from pkg import util, ghost_module
from .util import helper as h2
from .nothere import thing
import pkg.nowhere

try:
    import optional_dep_xyz
except ImportError:
    optional_dep_xyz = None
"""


def test_imports_resolved(make_repo):
    repo = make_repo({
        "pkg/__init__.py": "",
        "pkg/util.py": "def helper():\n    return 1\n",
        "pkg/main.py": "import json\nimport alsofake_preexisting\n",
    })
    write(repo, "pkg/main.py", NEW_CODE)
    found = {(f.line, f.severity, f.message) for f in symbols.run(Turn(), collect_changes(repo), repo)}
    assert found == {
        (2, "error", "Module 'notarealmodule_xyz' cannot be found"),
        (3, "error", "'nope_xyz' is not defined in 'json'"),
        (5, "error", "'missing_helper' is not defined in 'pkg.util'"),
        (6, "error", "'ghost_module' is not defined in 'pkg'"),
        (8, "error", "Module '.nothere' cannot be found"),
        (9, "error", "Module 'pkg.nowhere' cannot be found"),
    }  # pre-existing bad import (not an added line) and the try/except import are not reported


def test_local_code_is_never_executed(make_repo):
    repo = make_repo({"boom.py": "raise SystemExit('executed!')\nVALUE = 1\n"})
    write(repo, "app.py", "from boom import VALUE\n")
    assert symbols.run(Turn(), collect_changes(repo), repo) == []
