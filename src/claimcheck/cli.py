"""ClaimCheck command-line interface."""

from pathlib import Path
from typing import Annotated

import typer

from claimcheck import __version__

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
    typer.echo("check: not implemented yet")
    typer.echo(f"  session: {session}")
    typer.echo(f"  prompt_index: {prompt_index}")
    typer.echo(f"  strict: {strict}")
    typer.echo(f"  json: {json_output}")
    typer.echo(f"  no_llm: {no_llm}")
    raise typer.Exit(EXIT_OK)
