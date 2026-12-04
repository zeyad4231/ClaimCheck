"""ClaimCheck command-line interface."""

import json
import sys
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Annotated

import typer

from claimcheck import __version__
from claimcheck.checks import run_all
from claimcheck.claims.verify import run_claim_layer
from claimcheck.collectors.diff import collect_changes
from claimcheck.collectors.test_results import parse_test_runs
from claimcheck.collectors.transcript import find_latest_session, load_turn
from claimcheck.config import DEFAULT_IGNORE, Config, load_api_key, load_config
from claimcheck.report import (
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
EXIT_INTERNAL_ERROR = 2  # ClaimCheck itself failed

NO_KEY_NOTE = "OPENAI_API_KEY not set"

app = typer.Typer(
    no_args_is_help=True,
    help="Verify what your coding agent claimed against what it actually did.",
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
    """Print the ClaimCheck version."""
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
    except Exception as exc:  # exit code 2 = ClaimCheck itself failed
        typer.echo(f"claimcheck failed: {type(exc).__name__}: {exc}", err=True)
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
        out = {"systemMessage": f"ClaimCheck hook skipped: {type(exc).__name__}: {exc}"}
    typer.echo(json.dumps(out))
