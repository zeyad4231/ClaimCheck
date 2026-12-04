"""FibCheck command-line interface."""

import json
import shutil
import subprocess
import sys
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Annotated

import typer

from fibcheck import __version__
from fibcheck.checks import run_all
from fibcheck.claims.verify import run_claim_layer
from fibcheck.collectors.diff import collect_changes
from fibcheck.collectors.test_results import parse_test_runs
from fibcheck.collectors.transcript import find_latest_session, load_turn
from fibcheck.config import DEFAULT_IGNORE, Config, load_api_key, load_config
from fibcheck.report import (
    Receipt,
    build_receipt,
    problems_text,
    render_terminal,
    save_markdown,
    summary_line,
)

# Exit codes (SPEC 5.6)
EXIT_OK = 0  # clean
EXIT_PROBLEMS = 1  # false claim or error-level finding
EXIT_INTERNAL_ERROR = 2  # FibCheck itself failed

NO_KEY_NOTE = "OPENAI_API_KEY not set"

app = typer.Typer(
    no_args_is_help=True,
    help="FibCheck: catch your coding agent's fibs. Verifies what it claimed against what it actually did.",
)


def run_check(cwd: Path, session: Path, prompt_index: int | None = None, no_llm: bool = False,
              final_message: str | None = None) -> tuple[Receipt, Config, Path]:
    """One full check, shared by the CLI, the Stop hook and the MCP server. Raises on failure; never prints."""
    started = time.perf_counter()
    turn = load_turn(session, prompt_index)
    # Stop hook: the transcript may not hold the final message yet (SPEC 5.7)
    turn.final_message = turn.final_message or final_message or None
    changes = collect_changes(cwd)
    repo = Path(changes.root) if changes.root else cwd
    config = load_config(repo)
    ignore = [*DEFAULT_IGNORE, *config.ignore]
    changes.files = [f for f in changes.files if not any(fnmatch(f.path, pattern) for pattern in ignore)]
    test_runs = parse_test_runs(turn)
    findings = run_all(turn, changes, repo)

    claims, note = None, None
    if no_llm:
        note = "--no-llm"
    elif (api_key := load_api_key(repo)) is None:
        note = NO_KEY_NOTE
    else:
        claims = run_claim_layer(turn, changes, test_runs, config, api_key)

    receipt = build_receipt(session, turn, changes, test_runs, findings, claims, note,
                            duration_s=time.perf_counter() - started)
    return receipt, config, save_markdown(receipt, repo)


def blocks(receipt: Receipt, config: Config, strict: bool) -> bool:
    """Strict mode (flag or config) blocks on a false claim or an error-level finding."""
    return (strict or config.strict) and receipt.exit_code == EXIT_PROBLEMS


@app.command()
def version() -> None:
    """Print the FibCheck version."""
    typer.echo(__version__)


@app.command()
def check(
    session: Annotated[
        Path | None,
        typer.Option(help="Path to a Claude Code session .jsonl file."),
    ] = None,
    prompt_index: Annotated[
        int | None,
        typer.Option(help="Which human prompt's turn to analyse (default: last)."),
    ] = None,
    strict: Annotated[
        bool, typer.Option("--strict", help="Treat failures as blocking.")
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Output the receipt as JSON.")
    ] = False,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Run deterministic checks only (free, offline)."),
    ] = False,
) -> None:
    """Check the agent's last turn and print a receipt."""
    # `strict` changes nothing in the CLI: exit code 1 already signals failure; it decides blocking in the hook.
    try:
        cwd = Path.cwd()
        session = session or find_latest_session(cwd)
        if session is None:
            typer.echo("No Claude Code session found for this folder; pass --session PATH.", err=True)
            raise typer.Exit(EXIT_INTERNAL_ERROR)
        receipt, _, _ = run_check(cwd, session, prompt_index, no_llm)
    except typer.Exit:
        raise
    except Exception as exc:  # exit code 2 = FibCheck itself failed
        typer.echo(f"fibcheck failed: {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(EXIT_INTERNAL_ERROR) from exc
    if receipt.claims_note == NO_KEY_NOTE:
        typer.echo(f"{NO_KEY_NOTE}; running deterministic checks only", err=True)
    typer.echo(receipt.model_dump_json(indent=2) if json_output else render_terminal(receipt))
    raise typer.Exit(receipt.exit_code)


@app.command()
def hook(
    strict: Annotated[
        bool, typer.Option("--strict", help="Block Claude from stopping on a false claim or error.")
    ] = False,
) -> None:
    """Claude Code Stop hook: hook JSON on stdin, hook JSON on stdout. Always exits 0."""
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
        if payload.get("stop_hook_active"):
            return  # Claude is already continuing because of a block: never loop
        receipt, config, saved = run_check(
            Path(payload["cwd"]), Path(payload["transcript_path"]),
            final_message=payload.get("last_assistant_message"),
        )
        if blocks(receipt, config, strict):
            out = {"decision": "block", "reason": problems_text(receipt)}
        else:
            out = {"systemMessage": summary_line(receipt, saved)}
    except Exception as exc:  # noqa: BLE001 - a broken hook must never break Claude Code
        out = {"systemMessage": f"FibCheck hook skipped: {type(exc).__name__}: {exc}"}
    typer.echo(json.dumps(out))


# --- Claude Code plugin setup (decision 60) ------------------------------------------------------

MARKETPLACE_REPO = "zeyad4231/FibCheck"
MARKETPLACE = "fibcheck"
PLUGIN = "fibcheck@fibcheck"


def _claude(claude: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([claude, "plugin", *args], check=False, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)


def _listed(claude: str, *args: str) -> list[dict]:
    """`claude plugin ... --json` as a list; anything unreadable counts as empty."""
    result = _claude(claude, *args, "--json")
    try:
        data = json.loads(result.stdout) if result.returncode == 0 else []
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _step(claude: str, done_msg: str, *args: str) -> None:
    result = _claude(claude, *args)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        typer.echo(f"Failed: claude plugin {' '.join(args)}\n{detail}", err=True)
        raise typer.Exit(1)
    typer.echo(done_msg)


def _find_claude() -> str:
    claude = shutil.which("claude")
    if claude is None:
        typer.echo("Claude Code CLI `claude` not found on PATH. Install it first: "
                   "https://code.claude.com/docs/en/setup", err=True)
        raise typer.Exit(1)
    return claude


@app.command("install-plugin")
def install_plugin() -> None:
    """Add the FibCheck marketplace and install the Claude Code plugin (safe to run twice)."""
    claude = _find_claude()
    if any(m.get("name") == MARKETPLACE for m in _listed(claude, "marketplace", "list")):
        typer.echo(f"Marketplace '{MARKETPLACE}' already added.")
    else:
        _step(claude, f"Added marketplace '{MARKETPLACE}' ({MARKETPLACE_REPO}).",
              "marketplace", "add", MARKETPLACE_REPO)
    if any(p.get("id") == PLUGIN for p in _listed(claude, "list")):
        typer.echo(f"Plugin {PLUGIN} already installed.")
    else:
        _step(claude, f"Installed plugin {PLUGIN}.", "install", PLUGIN)
    typer.echo("Done. Restart Claude Code; a FibCheck line appears after each turn, and /fibcheck:receipt shows the full receipt.")


@app.command("uninstall-plugin")
def uninstall_plugin() -> None:
    """Uninstall the Claude Code plugin and remove the FibCheck marketplace (safe to run twice)."""
    claude = _find_claude()
    if any(p.get("id") == PLUGIN for p in _listed(claude, "list")):
        _step(claude, f"Uninstalled plugin {PLUGIN}.", "uninstall", PLUGIN)
    else:
        typer.echo(f"Plugin {PLUGIN} not installed.")
    if any(m.get("name") == MARKETPLACE for m in _listed(claude, "marketplace", "list")):
        _step(claude, f"Removed marketplace '{MARKETPLACE}'.", "marketplace", "remove", MARKETPLACE)
    else:
        typer.echo(f"Marketplace '{MARKETPLACE}' not configured.")
    typer.echo("The fibcheck CLI itself stays installed (remove it with `uv tool uninstall fibcheck` or `pipx uninstall fibcheck`).")
