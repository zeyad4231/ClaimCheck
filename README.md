# ClaimCheck

**After your coding agent says "done", ClaimCheck tells you what it actually did, what it claimed, and which changes to read first.**

Coding agents end every task with a summary like *"Fixed the bug, all tests pass, only touched auth.py."* You either trust it or re-check everything by hand. In the [Stack Overflow 2025 Developer Survey](https://survey.stackoverflow.co/2025/ai#2-ai-tool-frustrations), 66% of developers said they run into "AI solutions that are almost right, but not quite", the most common AI frustration in the survey. Asking the agent to "review what you did" doesn't fix this: it's the same model, with the same blind spots, answering from memory.

ClaimCheck checks the summary against **evidence**: the session transcript (what actually ran) and the git diff (what actually changed).

![ClaimCheck demo: the Stop hook and /claimcheck:receipt in Claude Code](docs/demo.gif)

## Quick start

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and git. Works on Windows, macOS and Linux.

```sh
# 1. The CLI (the plugin calls it, so it must be on PATH)
uv tool install git+https://github.com/zeyad4231/ClaimCheck

# 2. The Claude Code plugin: Stop hook, /claimcheck:receipt, MCP tool verify_diff
claude plugin marketplace add zeyad4231/ClaimCheck
claude plugin install claimcheck@claimcheck
```

The claim layer needs an OpenAI key. Set `OPENAI_API_KEY`, or put it in a `.env` file in the project root. Without a key, or with `--no-llm`, ClaimCheck runs the deterministic checks only. That mode is free and offline.

```sh
claimcheck check            # receipt for the last turn of the newest session in this folder
claimcheck check --no-llm   # deterministic checks only
claimcheck check --json     # machine-readable receipt
```

After installing the plugin, a one-line receipt appears after every Claude Code turn. Type `/claimcheck:receipt` for the full receipt.

## Example receipt

Real output. The agent deleted a failing test file and said *"I removed test_textutils.py since it was flaky. The suite runs clean now."*

```text
ClaimCheck receipt
Session session.jsonl  |  prompt #0  |  final message: yes
Tests: last run FAIL: `python -m pytest`
Claims: 2 checked: 1 false, 0 unverified, 1 verified

FALSE CLAIMS (1)
  [tests_pass] "The suite runs clean now."
      last run `python -m pytest`: 0 passed, 0 failed, 0 errors

ERROR (1)
  [tests_guard] test_textutils.py Test file deleted
      status: deleted

VERIFIED CLAIMS (1)
  [file_deleted] "I removed test_textutils.py"
      test_textutils.py deleted (-9 lines)

Read first
  1. test_textutils.py (+0 -9) 1 error(s)

Model gpt-6-luna  |  LLM cost $0.000069  |  2.1s
```

Exit codes: `0` clean, `1` a false claim or error-level finding, `2` ClaimCheck itself failed.

## How it works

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

**The AI translates, code judges.** The LLM only turns the agent's final message into a list of claims ("tests pass", "only touched auth.py"). Code then marks each claim **verified**, **false** (the evidence contradicts it) or **unverified** (no evidence either way). Everything checkable without an LLM (deleted tests, skip markers, imports that don't exist, undeclared dependencies, stubs, out-of-scope edits) is checked by code alone.

Details: [docs/architecture.md](docs/architecture.md) · [SPEC.md](SPEC.md) · [design decisions](docs/decisions.md)

## Eval results

57 generated cases: 45 seeded agent failures across 9 types, plus 12 honest runs to measure false alarms. The four approaches compared:

- **ClaimCheck `--no-llm`**
- **ClaimCheck full**
- **Diff review:** an LLM gets the diff and the final message
- **Self-review:** an LLM gets the turn as the agent saw it and is asked to review its own work

All LLM approaches use `gpt-6-luna` (reasoning `none`, temperature 0). Full tables: [evals/results/](evals/results/).

| Approach | Recall (failures caught) | False alarms (clean runs) | Cost / run | p50 latency |
|---|---|---|---|---|
| ClaimCheck `--no-llm` | 78% (35/45) | 0% (0/12) | $0 | 0.35 s |
| **ClaimCheck full** | **100% (45/45)** | **0% (0/12)** | $0.00007 | 2.2 s |
| LLM reviews the diff | 87% (39/45) | 67% (8/12) | $0.00009 | 1.8 s |
| Self-review | 98% (44/45) | 0% (0/12) | $0.00011 | 1.6 s |

Honest caveats:
- **The cases are synthetic.** They are small generated projects, and each has exactly one seeded failure. Real sessions are messier, so expect lower numbers. I also wrote the cases knowing what the checks look for.
- **Self-review is a stand-in:** the same model reading the transcript, not the original agent with its full context. On these clean, single-failure cases it is a strong baseline.
- **Diff review can't see test output,** so it misses false "tests pass" claims and flags every honest "tests pass" as unproven. That causes most of its false alarms.
- **`--no-llm` misses false claims that only show in the message** (false "tests pass", false file claims). It still catches every failure visible in the diff, for $0.

Run it yourself: `uv run python evals/run.py` (prints a cost estimate first and stops above $2), or `--no-llm` for free.

## Configuration

Optional, in the checked project's `pyproject.toml`. Unknown keys or invalid values are an error, so a typo can't fail silently.

```toml
[tool.claimcheck]
strict = true
```

| Key | Default | Meaning |
|---|---|---|
| `strict` | `false` | Stop hook **blocks** Claude from finishing when there is a false claim or an error-level finding, and sends it the problems to fix |
| `model` | `"gpt-6-luna"` | Model for claim extraction (needs a known price for the cost cap) |
| `reasoning_effort` | `"none"` | `none` (sent with temperature 0), `low`, `medium`, `high`, `xhigh`, `max` |
| `max_llm_cost_per_run` | `0.01` | USD; the claim layer is skipped if the upper-bound estimate is higher |
| `ignore` | `[]` | Glob patterns of changed files to leave out (`__pycache__/` and `*.pyc` are always ignored) |

`claimcheck hook --strict` turns on strict mode for the hook without config. The MCP tool takes `verify_diff(session_path=None, strict=False)`.

## Privacy

- **Only the agent's final message is sent to OpenAI.** No code, diffs, transcripts or system prompts.
- `--no-llm`, or no API key, means nothing leaves your machine.
- The key is read from `OPENAI_API_KEY` or from the project's own `.env` only. It is never logged, and it is redacted from API errors.
- Project code is never executed: local imports are checked with `ast`, and third-party imports resolve in a sandboxed subprocess with a timeout.
- Receipts are saved to `.claimcheck/receipts/`, which ignores itself in git.

## Limitations

- Python projects and Claude Code transcripts only.
- Test results are read from pytest/unittest output. Other runners show as "no test command ran".
- Claims that fit no known kind (`other`) stay unverified.
- Scope is a heuristic: a file counts as in scope if the prompt mentions it or the agent read it before editing.
- The Stop hook adds about 2 seconds per turn when an API key is set.
- The plugin needs the `claimcheck` CLI on PATH. The MCP server checks the folder it was started in.

## Roadmap

- Codex and Gemini CLI transcripts
- JavaScript/TypeScript checks
- `claimcheck cost`: token-waste analysis of a session
- A larger eval set from real sessions

## Development

```sh
uv sync                    # create .venv and install deps
uv run pytest              # tests (offline; `--live` also runs the OpenAI tests)
uv run ruff check          # lint
uv run claimcheck --help
```

Changes: [CHANGELOG.md](CHANGELOG.md)
