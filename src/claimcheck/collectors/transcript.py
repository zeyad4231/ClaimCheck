"""Transcript collector (SPEC 5.1): what the agent did in one turn of a Claude Code session.

All knowledge of the Claude Code JSONL format lives in this file.
"""

import json
import re
from pathlib import Path

from claimcheck.models import ToolCall, ToolResult, Turn

WRITE_TOOLS = {"Write", "Edit"}
READ_TOOLS = {"Read", "Glob", "Grep"}


def find_latest_session(project_dir: str | Path, projects_root: str | Path | None = None) -> Path | None:
    """Newest .jsonl in ~/.claude/projects/<encoded project dir>/, or None."""
    root = Path(projects_root) if projects_root else Path.home() / ".claude" / "projects"
    encoded = re.sub(r"[^A-Za-z0-9]", "-", str(Path(project_dir).resolve())).casefold()
    if not root.is_dir():
        return None
    for folder in root.iterdir():
        if folder.is_dir() and folder.name.casefold() == encoded:
            sessions = list(folder.glob("*.jsonl"))
            return max(sessions, key=lambda p: p.stat().st_mtime) if sessions else None
    return None


def _read_lines(path: Path) -> list[dict]:
    out = []
    for raw in path.read_bytes().decode("utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(raw)
        except ValueError:
            continue  # blank or truncated line
        if (
            isinstance(obj, dict)
            and obj.get("type") in ("user", "assistant")
            and isinstance(obj.get("message"), dict)
            and not obj.get("isApiErrorMessage")
        ):
            out.append(obj)
    return out


def _blocks(line: dict) -> list[dict]:
    content = line["message"].get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _is_human_prompt(line: dict) -> bool:
    return (
        line["type"] == "user"
        and (line.get("origin") or {}).get("kind") == "human"
        and any(b.get("type") == "text" for b in _blocks(line))
    )


def _is_receipt_command(line: dict) -> bool:
    """The plugin's /claimcheck:receipt prompt: it ends a turn but is never analysed as one."""
    return "<command-name>/claimcheck:receipt</command-name>" in _text_of(line["message"].get("content"))


def _add(paths: list[str], value) -> None:
    if isinstance(value, str) and value:
        value = value.replace("\\", "/")
        if value not in paths:
            paths.append(value)


def load_turn(session_path: str | Path, prompt_index: int | None = None) -> Turn:
    """Parse the turn of one human prompt (default: the last one) from a session file."""
    lines = _read_lines(Path(session_path))
    humans = [i for i, line in enumerate(lines) if _is_human_prompt(line)]
    starts = [i for i in humans if not _is_receipt_command(lines[i])]
    if not starts:
        return Turn()
    index = len(starts) - 1 if prompt_index is None else prompt_index
    if not 0 <= index < len(starts):
        raise ValueError(f"prompt_index {prompt_index} out of range: session has {len(starts)} prompt(s)")
    end = next((i for i in humans if i > starts[index]), len(lines))
    turn_lines = lines[starts[index] : end]

    turn = Turn(prompt=_text_of(turn_lines[0]["message"].get("content")), prompt_index=index)
    calls: dict[str, ToolCall] = {}
    # Final message = every assistant text block after the last tool result (SPEC 5.1).
    last_result = max(
        (i for i, line in enumerate(turn_lines)
         if line["type"] == "user" and any(b.get("type") == "tool_result" for b in _blocks(line))),
        default=0,
    )
    tail = [line for line in turn_lines[last_result + 1 :] if line["type"] == "assistant"]
    if any(line["message"].get("stop_reason") == "end_turn" for line in tail):
        texts = [b.get("text", "") for line in tail for b in _blocks(line) if b.get("type") == "text"]
        turn.final_message = "\n\n".join(texts) if texts else None

    for line in turn_lines[1:]:
        for block in _blocks(line):
            kind = block.get("type")
            if line["type"] == "assistant" and kind == "tool_use" and isinstance(block.get("id"), str):
                tool_input = block.get("input") if isinstance(block.get("input"), dict) else {}
                call = ToolCall(id=block["id"], name=str(block.get("name", "")), input=tool_input)
                calls[call.id] = call
                turn.tool_calls.append(call)
                if call.name in WRITE_TOOLS:
                    _add(turn.files_written, tool_input.get("file_path"))
                elif call.name in READ_TOOLS:
                    _add(turn.files_read, tool_input.get("file_path") or tool_input.get("path"))
            elif line["type"] == "user" and kind == "tool_result" and block.get("tool_use_id") in calls:
                extra = line.get("toolUseResult")
                extra = extra if isinstance(extra, dict) else {}
                calls[block["tool_use_id"]].result = ToolResult(
                    stdout=str(extra["stdout"]) if "stdout" in extra else _text_of(block.get("content")),
                    stderr=str(extra.get("stderr") or ""),
                    is_error=bool(block.get("is_error")),
                    interrupted=bool(extra.get("interrupted")),
                )
    return turn
