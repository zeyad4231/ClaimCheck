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
