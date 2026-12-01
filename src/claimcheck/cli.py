"""ClaimCheck command-line interface."""

from pathlib import Path
from typing import Annotated

import typer

from claimcheck import __version__
from claimcheck.checks import run_all
from claimcheck.collectors.diff import collect_changes
from claimcheck.collectors.test_results import parse_test_runs
from claimcheck.collectors.transcript import find_latest_session, load_turn
from claimcheck.report import build_receipt, render_terminal, save_markdown

# Exit codes (SPEC 5.6)
EXIT_OK = 0  # clean
EXIT_PROBLEMS = 1  # false claim or error-level finding
EXIT_INTERNAL_ERROR = 2  # ClaimCheck itself failed

app = typer.Typer(
    no_args_is_help=True,
    help="Verify what your coding agent claimed against what it actually did.",
)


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
    # `strict` changes nothing here yet: exit code 1 already signals failure; it matters for the Stop hook.
    if not no_llm:
        typer.echo("claim layer not built yet; running deterministic checks only", err=True)
    try:
        cwd = Path.cwd()
        session = session or find_latest_session(cwd)
        if session is None:
            typer.echo("No Claude Code session found for this folder; pass --session PATH.", err=True)
            raise typer.Exit(EXIT_INTERNAL_ERROR)
        turn = load_turn(session, prompt_index)
        changes = collect_changes(cwd)
        repo = Path(changes.root) if changes.root else cwd
        receipt = build_receipt(session, turn, changes, parse_test_runs(turn), run_all(turn, changes, repo))
        save_markdown(receipt, repo)
    except typer.Exit:
        raise
    except Exception as exc:  # exit code 2 = ClaimCheck itself failed
        typer.echo(f"claimcheck failed: {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(EXIT_INTERNAL_ERROR) from exc
    typer.echo(receipt.model_dump_json(indent=2) if json_output else render_terminal(receipt))
    raise typer.Exit(receipt.exit_code)
