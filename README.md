# ClaimCheck

Coding agents (Claude Code, Codex, etc.) end each task with a summary like *"Fixed the bug, all tests pass, only touched auth.py."* Developers either trust it blindly or re-check everything by hand, and asking the agent to "review what you did" doesn't help: same model, same blind spots, answering from memory instead of evidence. ClaimCheck verifies the agent's claims against **evidence**: the session transcript (what actually ran) and the git diff (what actually changed).

> Status: early development. See [SPEC.md](SPEC.md) and [docs/decisions.md](docs/decisions.md).

## Claude Code plugin

The plugin adds a Stop hook (a short receipt after every turn), `/claimcheck:receipt`, and the `verify_diff` MCP tool.
**It needs the `claimcheck` CLI on your PATH**; the plugin itself only calls it.

```sh
uv tool install claimcheck            # or: pipx install claimcheck
claude plugin marketplace add zeyad4231/ClaimCheck
claude plugin install claimcheck@claimcheck
```

Strict mode (the hook blocks Claude from finishing on a false claim or error-level finding, so it fixes them):

```toml
[tool.claimcheck]
strict = true
```

## Dev setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync                    # create .venv and install deps
uv run pytest              # run tests
uv run ruff check          # lint
uv run claimcheck --help   # try the CLI
```
