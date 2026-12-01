from conftest import write

from claimcheck.checks import stubs
from claimcheck.collectors.diff import collect_changes
from claimcheck.models import Turn

OLD = "def old():\n    pass\n"
NEW = '''\
def old():
    pass


def stub():
    """Docstring only."""
    ...


def not_done():
    raise NotImplementedError


def real():
    try:
        return 1
    except Exception:
        pass
    except ValueError:
        pass  # specific exception: allowed


def bare():
    try:
        pass
    except:
        pass


# TODO: handle errors
from abc import abstractmethod


class Base:
    @abstractmethod
    def hook(self):
        raise NotImplementedError
'''


def test_stubs_on_added_lines_only(make_repo):
    repo = make_repo({"app.py": OLD})
    write(repo, "app.py", NEW)
    found = {(f.line, f.message) for f in stubs.run(Turn(), collect_changes(repo), repo)}
    assert found == {
        (5, "Function 'stub' is only a stub"),
        (10, "Function 'not_done' is only a stub"),
        (17, "Exception silently swallowed"),
        (26, "Exception silently swallowed"),
        (30, "TODO/FIXME added"),
    }  # unchanged `old` stub and @abstractmethod are not reported
