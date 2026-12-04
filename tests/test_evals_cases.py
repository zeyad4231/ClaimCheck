"""The eval case generator (evals/build_cases.py): shape, coverage, and committed cases up to date."""

import importlib.util
import json
from pathlib import Path

from claimcheck.collectors.transcript import load_turn

EVALS = Path(__file__).parent.parent / "evals"
_spec = importlib.util.spec_from_file_location("build_cases", EVALS / "build_cases.py")
build_cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_cases)


def test_cases_cover_every_type(tmp_path):
    cases = build_cases.build()
    types = [c["type"] for c in cases]
    assert 40 <= len(cases) <= 60 and types.count("clean") >= 12
    assert set(types) == {*build_cases.TYPES, "clean"}
    assert all(c["expect"] for c in cases if c["type"] != "clean")


def test_sessions_parse_and_end_with_the_final_message(tmp_path):
    build_cases.write(build_cases.build(), tmp_path)
    for folder in tmp_path.iterdir():
        case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
        turn = load_turn(folder / "session.jsonl")
        assert turn.prompt == case["prompt"] and turn.final_message == case["final_message"], folder.name


def test_committed_cases_are_up_to_date(tmp_path):
    build_cases.write(build_cases.build(), tmp_path)
    fresh = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    committed = {p.relative_to(build_cases.CASES_DIR): p.read_bytes()
                 for p in build_cases.CASES_DIR.rglob("*") if p.is_file()}
    assert fresh == committed, "run: uv run python evals/build_cases.py"
