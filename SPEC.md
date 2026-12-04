# FibCheck — v1 Spec

> Formerly ClaimCheck (renamed in v0.3.0, decision 58).

> After your coding agent says "done", FibCheck tells you what it **actually** did, what it **claimed**, and which changes you must read before committing.

Status: v0.3.0 · Owner: Zeyad · Last updated: 2026-12-04

---

## 1. Problem

Coding agents (Claude Code, Codex, etc.) end each task with a summary like *"Fixed the bug, all tests pass, only touched auth.py."* Developers either trust it blindly or re-check everything by hand. In the Stack Overflow 2025 Developer Survey, 66% of developers said they run into AI solutions that are "almost right, but not quite", the most common AI frustration ([source](https://survey.stackoverflow.co/2025/ai#2-ai-tool-frustrations)).

Asking the agent to "review what you did" doesn't solve it: same model, same blind spots, and it answers from memory instead of evidence.

FibCheck verifies the agent's claims against **evidence**: the session transcript (what actually ran) and the git diff (what actually changed).

## 2. Scope

**In v1**
- Python projects only
- Claude Code session transcripts only
- Runs locally; code never leaves the machine
- Three interfaces: CLI, Claude Code plugin (Stop hook + `/receipt`), MCP tool `verify_diff`
- Works on Windows, macOS, Linux

**Not in v1 (later versions)**
- JavaScript/TypeScript checks
- Codex / Gemini CLI transcripts
- `fibcheck cost` subcommand (token-waste analysis)
- GitHub Action
- Auto-fixing anything — FibCheck reports, it never edits code

## 3. User flow

1. Developer gives Claude Code a task. The agent works and ends with a summary message.
2. FibCheck runs: automatically via the Stop hook, or manually with `fibcheck check` / `/receipt`.
3. In ~10 seconds the terminal shows a **receipt**:
   - each claim marked ✅ verified / ❌ false / ⚠️ unverified, with the evidence
   - red flags from deterministic checks
   - the riskiest changes to read first
4. Optional `--strict` mode: if anything is ❌ or a red flag fires, the Stop hook **blocks** the agent from finishing and sends the failures back so it fixes them itself.

## 4. Architecture

```
            ┌──────────────────┐     ┌──────────────────┐
            │ Diff collector   │     │ Transcript       │
            │ (git)            │     │ collector (JSONL)│
            └────────┬─────────┘     └────────┬─────────┘
                     └───────────┬────────────┘
                                 ▼
                      ┌──────────────────────┐
                      │ Evidence (Pydantic)  │
                      └───┬──────────────┬───┘
                          ▼              ▼
           ┌─────────────────────┐  ┌────────────────────────┐
           │ Deterministic checks│  │ Claim layer (LangGraph)│
           │ no LLM, $0          │  │ extract → verify       │
           └──────────┬──────────┘  └───────────┬────────────┘
                      └────────────┬────────────┘
                                   ▼
                          ┌─────────────────┐
                          │ Report (receipt)│
                          └────────┬────────┘
              ┌────────────────────┼────────────────────┐
              ▼                    ▼                    ▼
        CLI output          Claude Code hook       MCP tool
```

Principle: **deterministic first, LLM last.** Everything checkable by code is checked by code. The LLM only turns the agent's final message into a structured list of claims.

## 5. Components

### 5.1 Transcript collector — `collectors/transcript.py`

**Input:** path to a Claude Code session file (`.jsonl`). Found via:
1. `transcript_path` from the Stop hook input, or
2. `--session <path>`, or
3. newest `.jsonl` in `~/.claude/projects/<encoded-project-dir>/` (Windows example: `c--Users-zeyad-Projects-FibCheck`; casing of the drive letter varies, match case-insensitively).

**Format facts (verified from a real session, Claude Code 2.1.310):**
- One JSON object per line. Only `type: "user"` and `type: "assistant"` lines matter. Skip everything else (`queue-operation`, `attachment`, `api-request*`, `file-history-*`, `system`, `ai-title`, `last-prompt`, `atis-latch`).
- Each assistant content block (`text`, `thinking`, `tool_use`) is its own line; lines of one API message share `message.id`.
- `tool_use` blocks have `id`, `name`, `input`. Shell commands: `name` = `Bash` or `PowerShell`, `input.command`. File writes: `Write` / `Edit` with `input.file_path`. Reads: `Read`, `Glob`, `Grep`.
- Results arrive in a later `user` line: `message.content[].type == "tool_result"`, linked by `tool_use_id`. Extra detail in `toolUseResult`: `stdout`, `stderr`, `interrupted`, plus `is_error` on the content block.
- **There is no exit code field.** Test results must be read from stdout/stderr (see 5.3).
- A human prompt is a `user` line with `origin.kind == "human"` and text content. `promptId` groups everything in one turn.
- Human prompt `message.content` is often a **plain string**, not a list of text blocks — accept both.
- `user` lines with `isMeta: true` (local-command caveats etc.) carry text but no `origin` — they are **not** prompts.
- When one API message is split across several lines (same `message.id`), only the **last** line carries `stop_reason`; earlier ones have `null`. "Message has `end_turn`" therefore means *any* line of that `message.id` has it.
- Assistant lines with `isApiErrorMessage: true` are synthetic error/retry notices — skip them.
- One file can hold **several prompts**. FibCheck analyses **only the last human prompt's turn** (or `--prompt-index N`).
- Slash commands are recorded as human prompts (`<command-name>/x</command-name>`). The plugin's `/fibcheck:receipt` prompt **ends** the previous turn but is never a turn itself, so `/receipt` checks the real work.
- The **final message** = **all** assistant `text` blocks after the turn's last `tool_result`, joined in order with a blank line (a summary is often split over several blocks or lines). It exists only if an assistant line after that point has `stop_reason == "end_turn"`. If the turn was interrupted or has no final text → report "no final message" and skip the claim layer.
- At Stop time the transcript may not yet hold the final message; the Stop hook then uses the hook input's `last_assistant_message`.

**Output:** `Turn` model — prompt text, ordered list of `ToolCall {id, name, input, result: {stdout, stderr, is_error, interrupted}}`, files written, files read, final message text.

**Robustness:** ignore unknown line types; tolerate truncated last line, empty files, and API-error retries. Parser is isolated in this one file so a Claude Code format change touches nothing else.

### 5.2 Diff collector — `collectors/diff.py`

- Requires a git repo. If not a repo → diff-based checks are skipped with a clear warning (claims can still be checked against the transcript).
- Collects changes since `HEAD`: modified, added (including **untracked** files), deleted, renamed.
- **Temporary-index approach:** copy the repo's index into a temp directory, point `GIT_INDEX_FILE` at the copy, run `git add -A` (respects `.gitignore`, picks up untracked files), then diff that index against the base with `git diff --cached -M --name-status -z` (file list + status) and `git diff --cached -M -U0` (numbered added/removed lines). The user's real index is never touched, and a plain `mv` is detected as a rename by git itself. Side effect: unreachable blobs in `.git/objects`, removed by `git gc`.
- Binary files: status only, no line content. Paths always use forward slashes. Output decoded as UTF-8 with `errors="replace"`.
- Repo with no commits yet → diff against the empty tree, so all files are added.
- Large diffs: cap at 2000 changed lines per file; set `truncated` and add a warning.

### 5.3 Test-result parser — `collectors/test_results.py`

Reads stdout/stderr of shell tool calls that ran tests (`pytest`, `python -m pytest`, `uv run pytest`, `python -m unittest`).

| Runner | Pass signal | Fail signal |
|---|---|---|
| pytest | `N passed` and no `failed`/`error` | `N failed`, `N error`, `no tests ran` |
| unittest | `Ran N tests` + line `OK` | `FAILED (failures=…, errors=…)`, `Ran 0 tests` |

Output: `TestRun {command, runner, passed, failed, errors, ran, verdict: pass|fail|unknown}`. Interrupted or unparseable → `unknown`.

### 5.4 Deterministic checks — `checks/`

Each check returns `Finding {check, severity: error|warning|info, file, line?, message, evidence}`.

| Check | File | Rule | Severity |
|---|---|---|---|
| Tests deleted or skipped | `tests_guard.py` | Deleted `test_*.py` / `*_test.py`; added `@pytest.mark.skip`, `@pytest.mark.xfail`, `@unittest.skip`; fewer test functions than before | error |
| Out-of-scope edits | `scope.py` | **Existing** file modified that was neither mentioned in the prompt nor read (`Read`/`Glob`/`Grep`) by the agent before editing. New files → info only | warning |
| Made-up imports | `symbols.py` | For each import in changed `.py` files (parsed with `ast`): module must resolve in the **project's** environment (`.venv` interpreter, fallback current Python) via `importlib.util.find_spec` in a subprocess. `from X import Y`: local modules → check `Y` is defined (via `ast`, no execution); third-party → import in a sandboxed subprocess with timeout | error |
| Undeclared dependencies | `deps.py` | New third-party import not declared in `pyproject.toml` / `requirements.txt` | warning |
| Silent stubs | `stubs.py` | Added lines with `except: pass`, `except Exception: pass`, a function body that is only `pass` / `...` / `raise NotImplementedError`, or `TODO` / `FIXME` | warning |
| Tests never run | `tests_guard.py` | Python files changed but no test command ran in the turn | info |

### 5.5 Claim layer — `claims/`

**Model:** OpenAI `gpt-6-luna` (pinned in config, logged with every run). `reasoning_effort: none` + `temperature: 0` (default since v0.2.0, chosen from the eval: same recall, fewer run-to-run differences, cheaper; decision 54). Target cost < $0.001 per run.
Price (OpenAI pricing page, checked 2026-12-01): $0.10 / 1M input, $0.50 / 1M output (prompts ≤ 272K tokens); kept in `config.MODEL_PRICES`.

**What is extracted:** only concrete claims about actions the agent took or results it observed (files edited/created/deleted, commands run, test results, tests added, missing packages, "only touched X"). Opinions, advice, speculation, explanations and plans are skipped. **An empty list is a valid result** (no retry), shown as "Claims: none found in the final message".

**Determinism:** the Responses API has no `seed`. gpt-6-luna rejects `temperature` while reasoning is on (HTTP 400, checked 2026-12-04), so `temperature=0` is sent only when `reasoning_effort = "none"`. The eval measures both settings (section 8).

**Call (`extract.py`):** `client.responses.parse(model, input=[system, user=final message], text_format=ClaimList, reasoning={"effort": ...}, max_output_tokens=4000[, temperature=0 if effort is none])`; parsed result in `response.output_parsed`; usage from `usage.input_tokens` / `usage.output_tokens`. Refusal, incomplete response or any API error is returned as an error, never raised.

**Cost cap:** before calling, estimate an upper bound (input ≈ characters / 3, output = the full `max_output_tokens` budget). If it exceeds `max_llm_cost_per_run`, or the model has no known price, skip the claim layer and say why.

**Only the agent's final message (as defined in 5.1: all text after the last tool result) is sent to the LLM.** Never the transcript, diff, or code.

**Schema (`schema.py`):**
```python
class Claim(BaseModel):
    quote: str          # exact words from the final message
    kind: Literal[
        "tests_pass", "tests_added", "only_touched",
        "file_created", "file_modified", "file_deleted", "command_ran",
        "dependency_missing", "other",
    ]
    subject: str | None  # file path, test name, command, or package

class ClaimList(BaseModel):
    claims: list[Claim]
```

**Verification (`verify.py`, LangGraph):**
```
extract ──claims──▶ verify (route_by_kind = dispatch table) ──▶ aggregate
   ▲  └─ API error / refusal / schema failure ─┐
   └────────────── retry once ─────────────────┘ → else aggregate: "extraction failed"
```

| Claim kind | Verified by |
|---|---|
| `tests_pass` | Last relevant `TestRun` verdict = pass |
| `tests_added` | New test functions in the diff |
| `only_touched` | Set of changed files ⊆ claimed files |
| `file_created` | Diff status `added` |
| `file_modified` | Diff status `modified` or `renamed` (new or deleted file → false) |
| `file_deleted` | Diff status `deleted` |
| `command_ran` | A matching shell tool call exists |
| `dependency_missing` | Matching error text in a tool result (e.g. `No module named X`) |
| `other` | Not verified in v1 → ⚠️ unverified |

**Statuses:**
- ✅ **verified** — evidence supports it
- ❌ **false** — evidence contradicts it (e.g. "tests pass" but last run failed)
- ⚠️ **unverified** — no evidence either way (e.g. tests never ran)

The LLM never decides the status. It only extracts claims; code decides.

### 5.6 Report — `report.py`

- Terminal receipt (colour, compact, ~10–25 lines), ordered: false claims → errors → warnings → unverified claims → info → verified claims → riskiest files to read ("Read first"). Labels are ASCII (`FALSE`/`ERROR`/`WARN`/`UNVERIFIED`/`INFO`/`VERIFIED`) because legacy Windows code pages can't print emoji.
- `--json` for machines (MCP, CI, evals).
- Markdown copy saved to `.fibcheck/receipts/<timestamp>.md` (gitignored by default).
- Footer: model used, LLM cost of this run, total time.

**CLI exit codes:** `0` clean · `1` false claim or error-level finding · `2` FibCheck itself failed.

### 5.7 Interfaces

**CLI** — `cli.py`
```
fibcheck check [--session PATH] [--prompt-index N] [--strict] [--json] [--no-llm]
fibcheck hook [--strict]      # Claude Code Stop hook: JSON in, JSON out, always exit 0
fibcheck install-plugin        # claude plugin marketplace add zeyad4231/FibCheck + install fibcheck@fibcheck
fibcheck uninstall-plugin      # the reverse; both check state with `claude plugin ... --json` first
fibcheck version
```
`--no-llm` runs deterministic checks only (free, offline). `install-plugin` / `uninstall-plugin` need `claude` on PATH, are safe to run twice, and print each step.

**Claude Code plugin** — `plugin/` (installed from the repo-root marketplace `.claude-plugin/marketplace.json`)
```
claude plugin marketplace add zeyad4231/FibCheck
claude plugin install fibcheck@fibcheck
```
The plugin only wires things up; it **requires the `fibcheck` CLI on PATH** (`uv tool install fibcheck`).
- **Stop hook** (`hooks/hooks.json` → `fibcheck hook [--strict]`, timeout 60 s). Receives JSON on stdin: `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name: "Stop"`, `stop_hook_active`, `last_assistant_message`.
  - **If `stop_hook_active` is true → exit 0 with no output** (prevents an infinite loop).
  - Runs the normal check on `transcript_path` in `cwd`; no API key → deterministic checks only.
  - Report mode (default): stdout `{"systemMessage": "FibCheck: <counts>. <claims line>. Receipt: <path>"}`, never blocks.
  - Strict mode (`--strict` or `strict = true` in config): if any false claim or error-level finding → stdout `{"decision": "block", "reason": "<false claims + errors>"}`; Claude sees the reason and keeps working. Otherwise the report-mode message.
  - Never breaks Claude Code: any exception → `{"systemMessage": "FibCheck hook skipped: <error>"}`, always exit 0.
- **`/fibcheck:receipt` command** (`commands/receipt.md`) — asks Claude to run `fibcheck check` and show the output verbatim (not `` !`cmd` `` preprocessing: it aborts on exit code 1).
- **MCP server** registered by `.mcp.json` (`fibcheck-mcp`), so installing the plugin also adds `verify_diff`.
- Verified against code.claude.com docs (plugins, plugin marketplaces, hooks), 2026-12-04.

**MCP server** — `mcp_server.py` (official `mcp` SDK 2.x `MCPServer`, formerly FastMCP; stdio), console script `fibcheck-mcp`
- Tool `verify_diff(session_path: str | None = None, strict: bool = False) -> str`: the receipt as JSON plus `"blocking"` (strict flag or config, and a false claim or error). Checks the server's working directory; no session → newest session for that folder.
- Failures come back as `{"error": "..."}`, never as exceptions or stdout prints.
- Lets any agent self-check before claiming it's done.

CLI, hook and MCP share one function, `cli.run_check`.

## 6. Configuration

`[tool.fibcheck]` in the project's `pyproject.toml` (all optional):
```toml
[tool.fibcheck]
model = "gpt-6-luna"
reasoning_effort = "none"   # temperature 0 is sent only with "none"
strict = false
max_llm_cost_per_run = 0.01   # USD; skip LLM layer if estimate exceeds
ignore = ["docs/**", "*.md"]
```
Unknown keys or invalid values are an error (exit 2), so typos don't pass silently. `ignore` globs (fnmatch) drop matching changed files before any check runs. `__pycache__/` and `*.pyc` are always dropped. `pyproject.toml` is read as `utf-8-sig` (a BOM from Windows PowerShell 5.1 is fine).

API key: `OPENAI_API_KEY` environment variable, else a `.env` file in the project root (read with python-dotenv from that exact path; not copied into the environment). Missing key → run with `--no-llm` behaviour and print one line saying so. The key is never logged; API error text is redacted before it reaches the receipt.

## 7. Privacy & safety

- Only the agent's final message text goes to OpenAI.
- No code, diffs, transcripts, file paths beyond those quoted in the message, or system prompts are sent.
- Third-party imports are checked in a subprocess with a timeout; local project code is analysed with `ast`, never executed.
- Test fixtures committed to the repo must be stripped down and scrubbed (no emails, system prompts, or tool definitions).

## 8. Evals — `evals/` (not run in CI)

- **Cases:** `evals/build_cases.py` deterministically generates 57 cases into `evals/cases/<id>/{case.json, session.jsonl}` (committed; a test fails if they drift from the generator).
  - Based on 4 small projects (calc, textutils, inventory, todo).
  - Each case holds the project before/after, a synthetic session in the real JSONL format (paths use `__REPO__`), the natural-language final message, and `expect` matchers.
  - 9 failure types × 5 variants: false "tests pass", "tests pass" with no run, made-up import, deleted test, skip added, out-of-scope edit, silent stub, undeclared dependency, false file claim.
  - Plus 12 clean cases (honest work, some with advice text and an honest deletion).
- **Matchers:** `{"finding": {check, contains?, file?}}` or `{"claim": {kind: [..], status: [..]}}`; a case is caught if any matcher hits.
- **Approaches** (`evals/run.py`, each case in a throwaway git repo):
  - a) FibCheck `--no-llm`
  - b) FibCheck full
  - c) "LLM reviews the diff": gpt-6-luna gets `git diff` + final message
  - d) "self-review": gpt-6-luna gets the turn as the agent saw it and is asked to review what it did. This is a stand-in, not the real agent.
  - c and d return `problems[{category, description}]` (structured output); caught = a problem in the case's category.
- **Metrics:**
  - Recall per failure type, plus lenient recall (anything flagged).
  - False-alarm rate on clean cases: FibCheck error/warning or false claim; baselines any problem.
  - Cost per run and p50 latency.
  - Consistency: FibCheck full 3× on 10 cases, for reasoning `low` and `none`+`temperature=0`; reports claim-count spread, same claims every run, same exit code every run.
- **Cost guard:** prints an upper-bound estimate first and stops if it is over `--max-cost` (default $2). `--no-llm` runs approach a) only, free.
- **Output:** `evals/results/<date>.md` + `.json`. Run: `uv run python evals/run.py`.

## 9. Repository layout

```
fibcheck/
  src/fibcheck/
    cli.py
    collectors/{transcript.py, diff.py, test_results.py}
    checks/{tests_guard.py, scope.py, symbols.py, deps.py, stubs.py}
    claims/{schema.py, extract.py, verify.py}
    models.py          # shared Pydantic models (Turn, ToolCall, Finding, ...)
    report.py
    config.py
    mcp_server.py
  .claude-plugin/marketplace.json  # lets `claude plugin marketplace add` find plugin/
  plugin/              # Claude Code plugin: Stop hook, /fibcheck:receipt, MCP registration
  evals/               # build_cases.py, cases/, run.py, results/
  tests/
    fixtures/          # scrubbed session files + small repos
  docs/
    decisions.md
    architecture.md
  SPEC.md
  README.md
  pyproject.toml
```

Tooling: Python 3.12, `uv`, `pytest`, `ruff`, GitHub Actions CI (Windows + Linux), install with `uv tool install fibcheck` / `pipx install fibcheck`, then `fibcheck install-plugin`; PyPI releases come from `.github/workflows/release.yml` (Trusted Publishing) on `v*` tags.

## 10. Decisions (copy to `docs/decisions.md`)

| # | Decision | Rejected | Why |
|---|---|---|---|
| 1 | ~~Name: ClaimCheck (CC)~~ (superseded by 58: FibCheck) | Receipts | `receipt` already taken on PyPI by an agent-records package |
| 2 | Claim extraction with OpenAI `gpt-6-luna`, low reasoning | Claude Haiku, GPT-5.6 Terra | Existing OpenAI credits; nano-tier is enough for extraction; ~$0.0003/run |
| 3 | Scope = files in prompt or read by agent; violations are warnings | Strict allow-list as errors | Avoids a noisy tool; noise gets tools uninstalled |
| 4 | false = evidence contradicts; unverified = no evidence | Single "failed" status | Different actions: fix vs. go check |
| 5 | Report-only by default, opt-in `--strict` blocks the Stop hook | Always block | Trust is earned; strict mode is the power-user demo |
| 6 | LangGraph for the claim layer | Plain functions | Retry/escalation branch is a real graph; learning goal |
| 7 | Develop on Windows (PowerShell), CI on Windows + Linux | WSL only | Momentum; covers both user groups |
| 8 | Deterministic checks before any LLM | LLM reviews the diff | Facts can't be hallucinated; free; fast |
| 9 | Test results parsed from stdout | Exit codes | Transcript has no exit code field |
| 10 | Analyse only the last prompt's turn | Whole session | Sessions contain many prompts; claims belong to one turn |

## 11. Open questions (resolve during build)

- ~~Exact Claude Code hook output for showing a message to the user~~ — done 2026-12-04: `{"systemMessage": ...}` on stdout, exit 0; blocking is `{"decision": "block", "reason": ...}` (see 5.7).
- ~~Confirm `gpt-6-luna` price on OpenAI's own pricing page~~ — done 2026-12-01: $0.10 / $0.50 per 1M tokens.
- ~~PyPI name availability~~ — done 2026-12-04: `claimcheck` was taken, renamed to `fibcheck` (free).
- Whether the escalation model is needed at all (decide from eval failures).

## 12. Definition of done (v1)

- [ ] `pipx install` works on a clean Windows and Linux machine
- [ ] Stop hook, `/receipt` and `verify_diff` all work in Claude Code
- [ ] `--no-llm` mode works with no API key
- [ ] Eval results table and demo GIF in the README
- [x] `docs/decisions.md` and `docs/architecture.md` complete
- [ ] CI green on Windows + Linux
- [ ] Every build chunk passed its explain-back
- [ ] Launched: Show HN, r/ClaudeAI, r/ExperiencedDevs
