---
description: Show the FibCheck receipt for the last turn (what was claimed vs. what actually happened)
allowed-tools: Bash(fibcheck check:*), PowerShell(fibcheck check:*)
---

Run `fibcheck check` in the project root with your shell tool and show its output verbatim in a code block.
Exit code 1 means problems were found; that is a normal result, not a failure.
Add nothing else unless the command is not found: then tell the user the plugin needs the FibCheck CLI
on PATH and to install it with `uv tool install fibcheck` (or `pipx install fibcheck`).
