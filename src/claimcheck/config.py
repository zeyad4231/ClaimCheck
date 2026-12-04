"""Configuration (SPEC 6): [tool.claimcheck] in the checked project's pyproject.toml, plus the API key."""

import os
import tomllib
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict

# USD per 1M tokens (input, output), standard tier, prompts <= 272K tokens.
# Source: developers.openai.com/api/docs/pricing, checked 2026-12-01.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
}

# Always left out of every check, before [tool.claimcheck] ignore: build artefacts, never the agent's work.
DEFAULT_IGNORE = ["__pycache__/*", "*/__pycache__/*", "*.pyc"]


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in [tool.claimcheck] should fail loudly

    model: str = "gpt-6-luna"
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "none"  # + temperature 0; chosen from the eval (decision 54)
    strict: bool = False
    max_llm_cost_per_run: float = 0.01  # USD; skip the LLM if the estimate is higher
    ignore: list[str] = []  # glob patterns of changed files to leave out of all checks


def load_config(repo: Path) -> Config:
    """Read [tool.claimcheck]; missing file or section -> defaults. Invalid values raise."""
    pyproject = repo / "pyproject.toml"
    if not pyproject.is_file():
        return Config()
    data = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))  # utf-8-sig: PowerShell 5.1 writes a BOM
    return Config.model_validate(data.get("tool", {}).get("claimcheck", {}))


def load_api_key(repo: Path) -> str | None:
    """OPENAI_API_KEY from the environment, else from <repo>/.env. Never logged or printed."""
    key = os.environ.get("OPENAI_API_KEY")
    if not key and (repo / ".env").is_file():
        key = dotenv_values(repo / ".env").get("OPENAI_API_KEY")  # this file only; no parent search
    return key or None
