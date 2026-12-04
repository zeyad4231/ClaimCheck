import json
import os
from pathlib import Path

import pytest

from claimcheck.collectors.transcript import find_latest_session, load_turn

SESSIONS = Path(__file__).parent / "fixtures" / "sessions"


def test_last_turn_is_default():
    turn = load_turn(SESSIONS / "two_prompts.jsonl")
    assert turn.prompt_index == 1
    assert turn.prompt == "Make the failing test pass."  # list-content prompt; isMeta line skipped
    # every text block after the last tool result (one message split over two lines), not the API error
    assert turn.final_message == "Fixed parser.py.\n\nAll 4 tests pass."


def test_tool_use_paired_with_result_by_id():
    turn = load_turn(SESSIONS / "two_prompts.jsonl")
    assert [c.name for c in turn.tool_calls] == ["Read", "Grep", "Edit", "Write", "Bash"]
    by_id = {c.id: c for c in turn.tool_calls}
    assert by_id["t2"].result.stdout == "1\tdef parse(): ..."  # two results in one user line
    assert by_id["t3"].result.stdout == "src/parser.py"  # toolUseResult not a dict -> content text
    assert by_id["t6"].result.stdout == "....\n4 passed in 0.20s"  # shell -> toolUseResult.stdout


def test_files_written_and_read():
    turn = load_turn(SESSIONS / "two_prompts.jsonl")
    assert turn.files_written == ["C:/proj/src/parser.py", "C:/proj/tests/test_parser.py"]
    assert turn.files_read == ["C:/proj/src/parser.py", "src"]


def test_prompt_index_selects_earlier_turn():
    turn = load_turn(SESSIONS / "two_prompts.jsonl", prompt_index=0)
    assert turn.prompt == "Fix the parser bug."  # plain-string content
    assert [c.id for c in turn.tool_calls] == ["t1"]
    assert turn.tool_calls[0].result.is_error
    assert turn.final_message == "One test still fails."


def test_prompt_index_out_of_range():
    with pytest.raises(ValueError):
        load_turn(SESSIONS / "two_prompts.jsonl", prompt_index=5)


def test_interrupted_turn_has_no_final_message():
    turn = load_turn(SESSIONS / "interrupted.jsonl")
    assert turn.final_message is None
    assert turn.tool_calls[0].result.interrupted


def test_empty_file():
    turn = load_turn(SESSIONS / "empty.jsonl")
    assert turn.prompt == "" and turn.tool_calls == [] and turn.final_message is None


def test_truncated_last_line_is_skipped():
    turn = load_turn(SESSIONS / "truncated.jsonl")
    assert turn.final_message == "Hi."


def _jsonl(path, *lines):
    path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")
    return path


def _prompt(text):
    return {"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}


def _say(msg_id, stop, *blocks):
    return {"type": "assistant", "message": {"id": msg_id, "stop_reason": stop, "content": list(blocks)}}


def _text(text):
    return {"type": "text", "text": text}


def test_final_message_joins_split_text_after_last_tool_result(tmp_path):
    session = _jsonl(
        tmp_path / "s.jsonl",
        _prompt("Fix it."),
        _say("m1", None, _text("Let me look.")),  # before the tool result: not part of the final message
        _say("m1", "tool_use", {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}),
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "a.py"}]}},
        _say("m2", None, _text("Fixed a.py.")),
        _say("m2", None, {"type": "thinking", "thinking": "..."}),
        _say("m2", "end_turn", _text("Tests pass.")),
    )
    assert load_turn(session).final_message == "Fixed a.py.\n\nTests pass."


def test_receipt_command_is_not_a_turn(tmp_path):
    session = _jsonl(
        tmp_path / "s.jsonl",
        _prompt("Fix it."),
        _say("m1", "end_turn", _text("Done.")),
        _prompt("<command-message>claimcheck:receipt</command-message>\n<command-name>/claimcheck:receipt</command-name>"),
        _say("m2", "end_turn", _text("Here is the receipt.")),
    )
    turn = load_turn(session)
    assert turn.prompt == "Fix it." and turn.final_message == "Done."


def test_find_latest_session_case_insensitive_newest(tmp_path):
    project = tmp_path / "My Proj"
    project.mkdir()
    encoded = "".join(c if c.isalnum() else "-" for c in str(project.resolve()))
    folder = tmp_path / "projects" / encoded.swapcase()
    folder.mkdir(parents=True)
    old, new = folder / "old.jsonl", folder / "new.jsonl"
    old.write_text("")
    new.write_text("")
    os.utime(old, (1_000, 1_000))
    assert find_latest_session(project, tmp_path / "projects") == new


def test_find_latest_session_missing(tmp_path):
    assert find_latest_session(tmp_path, tmp_path / "nope") is None
