"""CLI for claude-output-cache setup and management."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .cache import evict_by_size, evict_old_entries, get_stats
from .config import CACHE_DIR


HOOK_COMMAND = "claude-output-cache-hook"
MCP_SERVER_NAME = "output-cache"
MCP_SERVER_COMMAND = "claude-output-cache-server"


def _settings_path() -> Path:
    return Path.home() / ".claude" / "settings.json"


def _load_settings() -> dict:
    path = _settings_path()
    if path.exists():
        return json.loads(path.read_text())
    return {}


def _save_settings(settings: dict):
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n")


def _hook_installed(settings: dict) -> bool:
    for group in settings.get("hooks", {}).get("PostToolUse", []):
        for hook in group.get("hooks", []):
            if hook.get("command", "").startswith(HOOK_COMMAND):
                return True
    return False


def cmd_setup(args):
    """Install the PostToolUse hook and register the MCP server."""
    # 1. Add hook
    settings = _load_settings()
    if not _hook_installed(settings):
        if "hooks" not in settings:
            settings["hooks"] = {}
        if "PostToolUse" not in settings["hooks"]:
            settings["hooks"]["PostToolUse"] = []

        settings["hooks"]["PostToolUse"].append({
            "matcher": "Bash",
            "hooks": [{
                "type": "command",
                "command": HOOK_COMMAND,
                "async": True,
                "timeout": 30,
            }],
        })
        _save_settings(settings)
        print("Added PostToolUse hook to ~/.claude/settings.json")
    else:
        print("Hook already configured.")

    # 2. Register MCP server
    claude_bin = shutil.which("claude")
    if claude_bin:
        result = subprocess.run(
            [claude_bin, "mcp", "add", "--transport", "stdio", "--scope", "user",
             MCP_SERVER_NAME, "--", MCP_SERVER_COMMAND],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            print(f"Registered MCP server '{MCP_SERVER_NAME}'")
        else:
            print(f"Warning: could not register MCP server: {result.stderr.strip()}")
            print(f"You can register manually: claude mcp add --transport stdio --scope user {MCP_SERVER_NAME} -- {MCP_SERVER_COMMAND}")
    else:
        print("Claude CLI not found. Register the MCP server manually:")
        print(f"  claude mcp add --transport stdio --scope user {MCP_SERVER_NAME} -- {MCP_SERVER_COMMAND}")

    print("\nSetup complete! Restart Claude Code to activate.")


def cmd_status(args):
    """Show cache status."""
    stats = get_stats()
    print(f"Cache directory: {CACHE_DIR}")
    print(f"Entries:         {stats['count']}")
    print(f"Total size:      {stats['total_size_mb']:.2f} MB")
    if stats["oldest"]:
        print(f"Oldest:          {stats['oldest']}")
    if stats["newest"]:
        print(f"Newest:          {stats['newest']}")


def cmd_clean(args):
    """Force cache eviction."""
    deleted = evict_old_entries() + evict_by_size()
    print(f"Evicted {deleted} entries.")


def cmd_remove(args):
    """Remove hook and MCP server from Claude Code."""
    # Remove hook
    settings = _load_settings()
    post_hooks = settings.get("hooks", {}).get("PostToolUse", [])
    settings.setdefault("hooks", {})["PostToolUse"] = [
        group for group in post_hooks
        if not any(h.get("command", "").startswith(HOOK_COMMAND) for h in group.get("hooks", []))
    ]
    _save_settings(settings)
    print("Removed PostToolUse hook from ~/.claude/settings.json")

    # Remove MCP server
    claude_bin = shutil.which("claude")
    if claude_bin:
        subprocess.run([claude_bin, "mcp", "remove", MCP_SERVER_NAME], capture_output=True)
    print(f"Removed MCP server '{MCP_SERVER_NAME}'")


def main():
    parser = argparse.ArgumentParser(
        prog="claude-output-cache",
        description="Cache and retrieve full Bash command outputs for Claude Code",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("setup", help="Install hook and MCP server into Claude Code")
    sub.add_parser("status", help="Show cache statistics")
    sub.add_parser("clean", help="Force cache eviction")
    sub.add_parser("remove", help="Uninstall hook and MCP server")

    args = parser.parse_args()
    commands = {
        "setup": cmd_setup,
        "status": cmd_status,
        "clean": cmd_clean,
        "remove": cmd_remove,
    }
    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
