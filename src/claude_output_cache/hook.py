"""PostToolUse hook that caches Bash command outputs."""

import json
import sys

from .cache import evict_by_size, evict_old_entries, write_entry


def _extract_output(tool_response) -> str:
    """Defensively extract output text from tool_response."""
    if isinstance(tool_response, str):
        return tool_response
    if isinstance(tool_response, dict):
        # Try common field names
        for key in ("stdout", "output", "message", "content"):
            val = tool_response.get(key)
            if isinstance(val, str) and val:
                return val
        # Fall back to JSON representation
        return json.dumps(tool_response, indent=2)
    return str(tool_response)


def _extract_exit_code(tool_response) -> int | None:
    """Defensively extract exit code from tool_response."""
    if isinstance(tool_response, dict):
        for key in ("exit_code", "exitCode", "returncode"):
            val = tool_response.get(key)
            if val is not None:
                try:
                    return int(val)
                except (ValueError, TypeError):
                    pass
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    if data.get("tool_name") != "Bash":
        sys.exit(0)

    tool_input = data.get("tool_input", {})
    tool_response = data.get("tool_response", {})

    command = tool_input.get("command", "")
    if not command:
        sys.exit(0)

    output = _extract_output(tool_response)
    exit_code = _extract_exit_code(tool_response)
    session_id = data.get("session_id", "unknown")
    cwd = data.get("cwd", "")
    description = tool_input.get("description")

    write_entry(
        session_id=session_id,
        command=command,
        output=output,
        exit_code=exit_code,
        cwd=cwd,
        description=description,
    )

    # Evict in the background (cheap)
    evict_old_entries()
    evict_by_size()

    sys.exit(0)


if __name__ == "__main__":
    main()
