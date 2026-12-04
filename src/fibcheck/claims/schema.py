"""Claim schema (SPEC 5.5). Claim/ClaimList are what the LLM returns; the rest is decided by code."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")  # structured outputs requires additionalProperties: false

    quote: str  # exact words from the final message
    kind: Literal[
        "tests_pass", "tests_added", "only_touched",
        "file_created", "file_modified", "file_deleted", "command_ran",
        "dependency_missing", "other",
    ]
    subject: str | None  # file path, test name, command, or package


class ClaimList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim]


class ClaimResult(BaseModel):
    claim: Claim
    status: Literal["verified", "false", "unverified"]
    evidence: str


class Extraction(BaseModel):
    """One LLM call: parsed claims or an error, plus usage."""

    claims: ClaimList | None = None
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class ClaimLayerResult(BaseModel):
    ran: bool = False  # False = skipped before any LLM call (see skipped_reason)
    skipped_reason: str | None = None
    error: str | None = None  # extraction failed after the retry
    attempts: int = 0
    results: list[ClaimResult] = []
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
