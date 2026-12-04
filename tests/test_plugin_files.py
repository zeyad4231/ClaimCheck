import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
PLUGIN = ROOT / "plugin"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_marketplace_points_at_plugin():
    market = load(ROOT / ".claude-plugin" / "marketplace.json")
    manifest = load(PLUGIN / ".claude-plugin" / "plugin.json")
    [entry] = market["plugins"]
    assert market["name"] == entry["name"] == manifest["name"] == "claimcheck"  # claimcheck@claimcheck
    assert (ROOT / entry["source"] / ".claude-plugin" / "plugin.json").is_file()
    assert "PATH" in manifest["description"]


def test_stop_hook_calls_cli():
    [group] = load(PLUGIN / "hooks" / "hooks.json")["hooks"]["Stop"]
    [hook] = group["hooks"]
    assert hook["type"] == "command" and hook["command"] == "claimcheck hook"


def test_mcp_command_matches_console_script():
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    server = load(PLUGIN / ".mcp.json")["mcpServers"]["claimcheck"]
    assert scripts[server["command"]] == "claimcheck.mcp_server:main"


def test_receipt_command_has_description():
    text = (PLUGIN / "commands" / "receipt.md").read_text(encoding="utf-8")
    assert text.startswith("---\ndescription: ") and "claimcheck check" in text
