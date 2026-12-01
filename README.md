# ClaimCheck

Coding agents (Claude Code, Codex, etc.) end each task with a summary like *"Fixed the bug, all tests pass, only touched auth.py."* Developers either trust it blindly or re-check everything by hand, and asking the agent to "review what you did" doesn't help: same model, same blind spots, answering from memory instead of evidence. ClaimCheck verifies the agent's claims against **evidence**: the session transcript (what actually ran) and the git diff (what actually changed).

> Status: early development. See [SPEC.md](SPEC.md) and [docs/decisions.md](docs/decisions.md).

## Dev setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync                    # create .venv and install deps
uv run pytest              # run tests
uv run ruff check          # lint
uv run claimcheck --help   # try the CLI
```
