"""Shared Pydantic models passed between collectors, checks and the report."""

from typing import Any, Literal

from pydantic import BaseModel


class FileChange(BaseModel):
    path: str  # always forward slashes
    status: Literal["added", "modified", "deleted", "renamed"]
    old_path: str | None = None  # renames only
    added_lines: list[tuple[int, str]] = []  # (new line number, text)
    removed_lines: list[tuple[int, str]] = []  # (old line number, text)
    is_binary: bool = False
    truncated: bool = False


class Changes(BaseModel):
    is_git_repo: bool
    has_commits: bool
    root: str | None = None  # repo top-level; file paths are relative to it
    warnings: list[str] = []
    files: list[FileChange] = []


class ToolResult(BaseModel):
    stdout: str = ""
    stderr: str = ""
    is_error: bool = False
    interrupted: bool = False


class ToolCall(BaseModel):
    id: str
    name: str
    input: dict[str, Any] = {}
    result: ToolResult | None = None


class Turn(BaseModel):
    prompt: str = ""
    prompt_index: int | None = None
    tool_calls: list[ToolCall] = []
    files_written: list[str] = []
    files_read: list[str] = []
    final_message: str | None = None  # None = interrupted or no end_turn text


class Finding(BaseModel):
    check: str
    severity: Literal["error", "warning", "info"]
    file: str | None = None
    line: int | None = None
    message: str
    evidence: str = ""


class TestRun(BaseModel):
    __test__ = False  # not a pytest test class despite the name

    command: str
    runner: Literal["pytest", "unittest"]
    passed: int | None = None
    failed: int | None = None
    errors: int | None = None
    ran: int | None = None
    verdict: Literal["pass", "fail", "unknown"]
