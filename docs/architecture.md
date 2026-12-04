# Architecture

ClaimCheck turns two kinds of evidence into one receipt. The evidence is what ran (the Claude Code session transcript) and what changed (the git working tree). Rule: **the AI translates, code judges.** The LLM only turns the agent's final message into a list of claims, and code decides every status. Full behaviour: [SPEC.md](../SPEC.md); reasons behind each choice: [decisions.md](decisions.md).

```mermaid
flowchart LR
    S[(Session transcript<br/>.jsonl)] --> TC[Transcript collector]
    G[(git working tree)] --> DC[Diff collector]
    TC --> TR[Test-result parser]
    TC --> CHK
    DC --> CHK
    TR --> CHK
    CHK["Deterministic checks<br/>tests deleted/skipped, scope,<br/>made-up imports, deps, stubs"]
    TC -- final message --> EX["Claim layer<br/>LLM extracts claims"]
    EX --> VF["Code verifies each claim<br/>against diff + transcript"]
    DC --> VF
    TR --> VF
    CHK --> R[Receipt]
    VF --> R
    R --> CLI[CLI]
    R --> HOOK[Claude Code Stop hook]
    R --> MCP[MCP tool verify_diff]
```

## Modules

**`collectors/transcript.py`** reads a Claude Code session `.jsonl` and returns one `Turn`. By default that is the last human prompt; the `/claimcheck:receipt` command is never treated as a prompt. A `Turn` holds the prompt, every tool call paired with its result, the files written and read, and the final message. The final message is all assistant text after the turn's last tool result. All knowledge of the transcript format lives in this one file, so a format change touches nothing else. It tolerates truncated lines, unknown line types and API-error retries.

**`collectors/diff.py`** collects every change since `HEAD`: modified, added (including untracked), deleted and renamed. It copies the git index into a temporary file and runs `git add -A` against the copy, so `.gitignore` applies and the user's real index is never touched. Paths use forward slashes. Binary files keep only their status, and each file is capped at 2000 changed lines. A folder that isn't a git repo, or a repo without commits, is handled rather than treated as an error.

**`collectors/test_results.py`** finds pytest/unittest commands among the shell tool calls. It reads their stdout/stderr into `TestRun` verdicts (`pass` / `fail` / `unknown`), because the transcript has no exit codes.

**`checks/`** holds five independent modules. Each has the same signature, `run(turn, changes, repo) -> list[Finding]`:
- `tests_guard`: deleted test files, added skip/xfail markers, removed test functions, and "Python changed but no tests ran".
- `scope`: existing files edited without being mentioned in the prompt or read first.
- `symbols`: imports that don't resolve in the project's own interpreter. Local modules are checked with `ast` and never executed.
- `deps`: third-party imports not declared in `pyproject.toml` or `requirements*.txt`.
- `stubs`: `pass`/`...`/`NotImplementedError` bodies, swallowed exceptions, and TODO/FIXME.

Only added lines are inspected, so pre-existing code isn't blamed on the agent.

**`claims/`** is the only part that calls an LLM.
- `extract.py` sends **only the final message** to OpenAI `gpt-6-luna`. It uses structured outputs (`ClaimList`), reasoning `none` and temperature 0, and returns concrete claims only. An empty list is a valid answer.
- `verify.py` is a small LangGraph: extract, retry once on an API or schema failure, verify, aggregate. A dispatch table of plain functions gives each claim kind its status from the diff, the tool calls and the test runs.
- A cost cap based on an upper-bound estimate runs before any call.

**`report.py`** builds the `Receipt` model. It renders the receipt as coloured terminal text (false claims, then errors, warnings, unverified, info, verified, then "Read first"), as JSON, and as a markdown copy in `.claimcheck/receipts/`. It also provides the one-line summary and the strict-mode block reason used by the hook.

**`config.py`** reads `[tool.claimcheck]` from the checked project's `pyproject.toml` (BOM-safe; unknown keys are rejected). It also reads the API key from the environment or the project's own `.env`, and holds model prices.

**`cli.py`** provides `claimcheck check`, `claimcheck hook` and `claimcheck version`. One shared function, `run_check`, serves the CLI, the Stop hook and the MCP server, so all three produce the same receipt. `hook` reads the Stop-hook JSON from stdin and prints either a `systemMessage` or, in strict mode, a `block` decision. It always exits 0, so a broken hook never breaks Claude Code.

**`mcp_server.py`** is an MCP server built on the official `mcp` SDK (`MCPServer`, formerly FastMCP) over stdio, installed as `claimcheck-mcp`. Its one tool, `verify_diff`, returns the receipt as JSON plus a `blocking` flag, and reports errors as JSON instead of raising.

**`plugin/`** is the Claude Code plugin, made of three small files. `hooks/hooks.json` runs `claimcheck hook` on Stop. `commands/receipt.md` adds `/claimcheck:receipt`. `.mcp.json` registers `claimcheck-mcp`. The repo-root `.claude-plugin/marketplace.json` makes it installable with `claude plugin install claimcheck@claimcheck`. The plugin bundles no code; it calls the CLI on PATH.

**`evals/`** holds the eval suite, which never runs in CI. `build_cases.py` generates 57 seeded cases. `run.py` compares ClaimCheck (with and without the LLM) against "LLM reviews the diff" and "self-review", and writes the tables to `evals/results/`.
