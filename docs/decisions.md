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
