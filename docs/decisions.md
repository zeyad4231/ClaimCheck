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
