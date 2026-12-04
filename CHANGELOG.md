# Changelog

All notable changes to ClaimCheck. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

## [0.2.0] - 2026-12-04

### Added
- **Claude Code plugin** (`plugin/`, installable via `claude plugin marketplace add zeyad4231/ClaimCheck`):
  - Stop hook that shows a one-line receipt after every turn.
  - `/claimcheck:receipt` command.
  - Registers the MCP server.
- **Strict mode** (`strict = true` or `claimcheck hook --strict`): the Stop hook blocks Claude from finishing on a false claim or error-level finding and sends it the problems to fix.
- `claimcheck hook`: Stop-hook entry point. JSON in, JSON out, always exits 0, never breaks Claude Code.
- **MCP server** `claimcheck-mcp` with the tool `verify_diff(session_path, strict)`, which returns the receipt as JSON.
- Claim kind `file_deleted`.
- **Eval suite** (`evals/`): 57 generated cases comparing ClaimCheck with "LLM reviews the diff" and "self-review"; results in `evals/results/`.
- `docs/architecture.md` and this changelog.

### Changed
- Default `reasoning_effort` is now `"none"`, sent with `temperature: 0`. In the eval it kept 100% recall with 0 false alarms, gave more consistent claims across runs, and cost less. `"low"` is still available.
- Claim extraction returns only concrete claims about actions taken or results observed. Advice, opinions and explanations are skipped, and an empty claim list is a valid result (no retry).
- The final message is now all assistant text after the turn's last tool result, not only the last text block.
- `file_modified` is verified only for modified or renamed files.
- The plugin manifest has no pinned version, so plugin updates follow git commits.
- README rewritten.

### Fixed
- A deletion claim ("I deleted test_calc.py with git rm") was marked FALSE as `file_modified`.
- `pyproject.toml` / `requirements*.txt` saved with a UTF-8 BOM (Windows PowerShell 5.1) broke config loading and the dependency check.
- `__pycache__/` and `*.pyc` files were reported as changes.

## [0.1.1] - 2026-12-01

### Added
- `claimcheck check` CLI: transcript and git-diff collectors, test-result parser, five deterministic checks (tests deleted/skipped, out-of-scope edits, made-up imports, undeclared dependencies, silent stubs), and a terminal/JSON/markdown receipt.
- Claim layer: OpenAI structured-output extraction, LangGraph verify graph with one retry, cost cap, `--no-llm` mode.
- `[tool.claimcheck]` configuration, API key from the environment or the project's `.env`.

[0.2.0]: https://github.com/zeyad4231/ClaimCheck/releases/tag/v0.2.0
