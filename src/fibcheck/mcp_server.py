"""MCP server (SPEC 5.7): the `verify_diff` tool, so an agent can check itself before saying "done"."""

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer  # FastMCP, renamed in mcp 2.x

from fibcheck.cli import blocks, run_check
from fibcheck.collectors.transcript import find_latest_session

mcp = MCPServer("fibcheck")


@mcp.tool()
def verify_diff(session_path: str | None = None, strict: bool = False) -> str:
    """Verify the current turn of a Claude Code session against the git diff in the working directory.

    Returns the FibCheck receipt as JSON. `blocking` is true when strict mode (argument or
    [tool.fibcheck] strict) is on and there is a false claim or an error-level finding.
    """
    try:
        cwd = Path.cwd()
        session = Path(session_path) if session_path else find_latest_session(cwd)
        if session is None:
            return json.dumps({"error": f"No Claude Code session found for {cwd}; pass session_path."})
        receipt, config, _ = run_check(cwd, session)
        return json.dumps({**receipt.model_dump(mode="json"), "blocking": blocks(receipt, config, strict)})
    except Exception as exc:  # noqa: BLE001 - failures are data; stdout belongs to the MCP protocol
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})


def main() -> None:
    mcp.run()  # stdio
