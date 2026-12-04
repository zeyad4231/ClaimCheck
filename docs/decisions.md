# Decisions

| # | Decision | Rejected | Why |
|---|---|---|---|
| 1 | Name: ClaimCheck (CC) | Receipts | `receipt` already taken on PyPI by an agent-records package |
| 2 | Claim extraction with OpenAI `gpt-6-luna`, low reasoning | Claude Haiku, GPT-5.6 Terra | Existing OpenAI credits; nano-tier is enough for extraction; ~$0.0003/run |
| 3 | Scope = files in prompt or read by agent; violations are warnings | Strict allow-list as errors | Avoids a noisy tool; noise gets tools uninstalled |
| 4 | false = evidence contradicts; unverified = no evidence | Single "failed" status | Different actions: fix vs. go check |
| 5 | Report-only by default, opt-in `--strict` blocks the Stop hook | Always block | Trust is earned; strict mode is the power-user demo |
| 6 | LangGraph for the claim layer | Plain functions | Retry/escalation branch is a real graph; learning goal |
| 7 | Develop on Windows (PowerShell), CI on Windows + Linux | WSL only | Momentum; covers both user groups |
| 8 | Deterministic checks before any LLM | LLM reviews the diff | Facts can't be hallucinated; free; fast |
| 9 | Test results parsed from stdout | Exit codes | Transcript has no exit code field |
| 10 | Analyse only the last prompt's turn | Whole session | Sessions contain many prompts; claims belong to one turn |
| 11 | CLI framework: Typer | argparse, click | Type hints define the options, same style as FastAPI/Pydantic |
| 12 | Call the `git` CLI via `subprocess` | GitPython | No extra dependency; git is already required; output is stable and scriptable |
| 13 | Untracked files count as "added" and `.gitignore` is respected, by running `git add -A` into a throwaway copy of the index and diffing that against `HEAD` | `git status --porcelain` plus reading untracked files by hand | One code path for tracked and untracked files; git applies its own ignore rules and binary/rename detection; the user's real index is never touched |
| 14 | Renames reported as status `renamed` with `old_path` (git `-M` detection, works for a plain `mv`) | Report a rename as delete + add | A move is one change; delete + add would inflate scope and test-deletion findings |
| 15 | Paths always use forward slashes | OS-native separators | Same output on Windows and Linux; matches git and transcript paths |
| 16 | Binary files: record status and `is_binary`, no line content | Decode bytes as text | Binary "lines" are noise and can be huge; status is enough for scope checks |
| 17 | Cap at 2000 changed lines per file: `truncated=True` plus a warning | No cap / drop the file | Keeps runs fast on generated or vendored files while still reporting the skip |
| 18 | Not a git repo → empty `Changes` with a warning; no commits yet → every file is "added" (diff against the empty tree) | Exit with an error | Transcript-based claims can still be checked; a fresh repo is a normal first-day state |
| 19 | Every check is a module with `run(turn, changes, repo_path) -> list[Finding]`, listed in `checks.ALL_CHECKS` | Plugin registry / check classes | Five checks don't need a framework; one signature keeps them swappable and testable |
| 20 | Import, stub and skip-marker checks look only at **added lines** | Whole changed file | Pre-existing code isn't the agent's doing; flagging it is noise |
| 21 | Imports inside `try/except ImportError` or `if TYPE_CHECKING:` are skipped | Flag them | Optional imports are deliberate |
| 22 | Non-local imports resolved in one batched subprocess: project's `.venv` interpreter (fallback `sys.executable`), `-I`, cwd = temp dir, 30 s timeout. Local modules checked with `ast` only | Resolve in ClaimCheck's own process | Must reflect the project's environment, not ClaimCheck's; project code is never executed |
| 23 | Import → distribution map from `packages_distributions()` run in the project interpreter; no `pyproject.toml`/`requirements*.txt` → deps check skipped | Use ClaimCheck's own environment; flag everything | ClaimCheck may be installed with pipx, its env says nothing about the project; without a manifest every import would be a false alarm |
| 24 | Scope "read" = `Read` of the file, or `Glob`/`Grep` whose `path` is the file or a parent folder, **before** the first `Write`/`Edit` of it. Searches without a `path` don't count | Any search counts as reading everything | A repo-wide grep would put every file in scope |
| 25 | Receipts saved to `.claimcheck/receipts/`, with a self-ignoring `.claimcheck/.gitignore` (`*`) | Edit the user's `.gitignore` | Never touch user files; otherwise receipts show up as new files in the next diff |
| 26 | Temp index copied with `shutil.copy2` (keeps mtime) | `shutil.copyfile` | A fresh index mtime disables git's racy-entry check: same-size edits made in the same second as the index write were missed (flaky in tests) |
| 27 | Terminal receipt uses ASCII labels (`ERROR`/`WARN`/`INFO`) plus colour | Emoji ✅ ❌ ⚠️ from SPEC 5.6 | Legacy Windows code pages can crash on emoji; revisit when the claim layer lands |
| 28 | No session found, unreadable session or bad `--prompt-index` → exit 2 | Run diff checks without a transcript | Scope and tests-run checks would flag everything without a turn |
| 29 | Claim extraction via OpenAI Responses API `responses.parse(text_format=ClaimList)` | Chat Completions `response_format`, hand-written JSON schema | Current documented SDK path; the SDK builds the strict schema from Pydantic and returns `output_parsed` |
| 30 | Model prices live in `config.MODEL_PRICES` (gpt-6-luna $0.10 / $0.50 per 1M, checked 2026-12-01); a model without a price skips the claim layer | Fetch prices at runtime; run without a cap | No network call for pricing; the cost cap can't be enforced without a price |
| 31 | Cost estimate is an upper bound: input ≈ chars / 3, output = full `max_output_tokens` (4000) | Average-case estimate | The cap must never be exceeded by surprise; even the worst case is ~$0.002 |
| 32 | `.env` read only from the project root with `dotenv_values`, not loaded into `os.environ`; env var wins | `load_dotenv()` with parent-folder search | Don't pick up some other project's key; don't leak the key to subprocesses (symbols/deps checks) |
| 33 | API errors, refusals and truncated responses count as failed extractions and get the same one retry | Retry only on schema failure | One code path; transient API errors are the most common failure |
| 34 | `route_by_kind` is a dispatch table inside one `verify` node | One graph node per claim kind | Verifiers are plain synchronous functions; seven nodes would add wiring, not behaviour |
| 35 | ~~Empty claim list after the retry is reported as "no checkable claims found"~~ (superseded by 48) | Treat empty as success | SPEC said empty → retry |
| 36 | `[tool.claimcheck]` rejects unknown keys (`extra="forbid"`) → exit 2 | Ignore unknown keys | A typo like `strct = true` would otherwise silently do nothing |
| 37 | Live API test needs both `--live` and a key; every other test runs with `OPENAI_API_KEY` removed | Network in normal test runs | CI stays free, offline and deterministic |
| 38 | Final message = every assistant text block after the turn's last tool result, joined in order | Only the last text block | Summaries are split across blocks/lines (the fixture already was); claims in the first half were silently dropped |
| 39 | Stop hook: report mode prints `systemMessage`; strict prints `decision: block` with only false claims and errors; any exception → `systemMessage` warning, exit 0 | Exit code 2 + stderr; crash on bad input | Documented JSON path; warnings don't block; a checker must never break the agent it checks |
| 40 | Hook falls back to `last_assistant_message` when the transcript has no final message yet | Transcript only | Docs say the transcript may lag at Stop time; without it the claim layer would be skipped |
| 41 | `/claimcheck:receipt` prompt ends a turn but is never analysed as one | Analyse it as the last turn | Slash commands are recorded as human prompts; `/receipt` would otherwise check an empty turn |
| 42 | `/receipt` asks Claude to run `claimcheck check` | `` !`claimcheck check` `` preprocessing | `!` aborts on a non-zero exit, and exit 1 is our normal "problems found" result |
| 43 | Plugin calls the CLI on PATH (`claimcheck hook`, `claimcheck-mcp`) | Bundle Python/scripts in the plugin | One install, one version; the plugin stays three small JSON/MD files |
| 44 | One `cli.run_check` shared by CLI, hook and MCP; MCP returns errors as `{"error"}` JSON with a `blocking` field | Separate code paths | Same receipt everywhere; stdout belongs to the MCP protocol |
| 45 | Read `pyproject.toml` and `requirements*.txt` as `utf-8-sig` | Plain `utf-8` | Windows PowerShell 5.1 `Set-Content -Encoding utf8` writes a BOM; `tomllib` then fails at line 1 and the hook skipped (found in a live plugin test); the deps check silently treated every dependency as undeclared |
| 46 | `__pycache__/` and `*.pyc` are always ignored (`config.DEFAULT_IGNORE`, applied before user `ignore`) | Rely on the project's `.gitignore` | Many small repos have no `.gitignore`; compiled files are never the agent's work and showed up as scope noise |
| 47 | New claim kind `file_deleted` (verified by diff status `deleted`); `file_modified` accepts only `modified`/`renamed` | Fold deletions into `file_modified` | Live bug: "I deleted test_calc.py with git rm" became `file_modified` and was marked FALSE; a new file is not a modification either |
| 48 | Extract only concrete claims about actions taken or results observed; an empty list is a valid answer (no retry) | Extract every factual statement; retry on empty | Live case: a reasoning-only message produced 7 unverified claims (noise). Retrying on empty doubles cost and pushes the model to invent claims |
| 49 | `temperature=0` only when `reasoning_effort = "none"`; no seed; default stays `low` | Always send temperature; switch default to `none` unasked | Responses API has no `seed`; gpt-6-luna returns 400 for `temperature` with reasoning on (live check 2026-12-04). The eval measures both, so the default can be chosen from data |
| 50 | Eval cases generated by code, stored as JSON + session files, materialized into a temp git repo per run | Commit real repos with nested `.git` | Reviewable, deterministic, no nested repos; a test keeps committed cases in sync with the generator |
| 51 | A case counts as caught if any of its matchers hits (finding or claim status) | One exact expected output per case | Several signals can legitimately catch the same failure (e.g. scope warning or false `only_touched`) |
| 52 | Baselines use the same model, effort and structured output as ClaimCheck; self-review is a stand-in, not the original agent | Use the real coding agent for self-review | Same price tier and output format makes the comparison about method, not model; the real agent's context can't be replayed |
| 53 | Evals live outside `tests/`, never run in CI; print an upper-bound cost and stop over $2 | Run in CI | They cost money and need a key; CI stays free and offline (decision 37) |
| 54 | Default `reasoning_effort = "none"` + `temperature 0` (was `low`) | Keep `low` | Eval rerun 2026-12-04 (`evals/results/2026-12-04-none.md`): recall 45/45 and 0/12 false alarms (same as `low`); same claims in 3 runs 8/10 cases vs 5/10; cost/run $0.00007 vs $0.00011; p50 2.2 s vs 3.1 s. Cost: unverified claims on clean cases rose 4 → 8 |
| 55 | Plugin manifest has no `version`; the version lives in `pyproject.toml` only | Pin `version` in `plugin.json` | A pinned version only updates when bumped by hand ("already at the latest version"); without it Claude Code tracks the git commit |
| 56 | Install from GitHub (`uv tool install git+https://github.com/zeyad4231/ClaimCheck`) until a PyPI release | `uv tool install claimcheck` in docs | Not on PyPI yet (open question); a command that fails on first try loses users |
| 57 | README cites only a statistic verified on the primary source (Stack Overflow survey page) | Keep the 48% "Stack Overflow 2026" figure | It could not be verified; an unsourced number undermines a tool about verifying claims |
