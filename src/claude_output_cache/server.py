"""FastMCP server exposing cached Bash outputs as tools."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP

from .cache import get_stats, grep_output, list_entries, read_output

mcp = FastMCP(
    "output-cache",
    instructions=(
        "This server provides access to cached full outputs from Bash commands "
        "run in Claude Code sessions. Use these tools when you need to revisit "
        "output that was truncated, or to search through long command outputs "
        "without re-running commands."
    ),
)


@mcp.tool
def list_cached_outputs(
    session_id: Annotated[str | None, "Filter by session ID. Omit for all sessions."] = None,
    limit: Annotated[int, "Max entries to return (1-100)"] = 20,
    offset: Annotated[int, "Skip this many entries"] = 0,
) -> list[dict]:
    """List recent Bash command outputs cached from this session.

    Returns metadata for each entry: id, command, timestamp, exit_code,
    output_lines, output_bytes. Use read_cached_output to get the actual content.
    """
    return list_entries(session_id=session_id, limit=limit, offset=offset)


@mcp.tool
def read_cached_output(
    entry_id: Annotated[str, "The cache entry ID from list_cached_outputs"],
    offset: Annotated[int, "Start at this line number (0-indexed)"] = 0,
    limit: Annotated[int | None, "Max lines to return. Omit for all remaining."] = None,
) -> dict:
    """Read the full or partial output of a cached Bash command.

    Use offset and limit to paginate through long outputs.
    Returns the output text, total line count, and the range returned.
    """
    return read_output(entry_id=entry_id, offset=offset, limit=limit)


@mcp.tool
def grep_cached_output(
    pattern: Annotated[str, "Regex pattern to search for"],
    entry_id: Annotated[str | None, "Search a specific entry. Omit to search all."] = None,
    session_id: Annotated[str | None, "Filter to entries from this session"] = None,
    context_lines: Annotated[int, "Lines of context around each match (0-10)"] = 2,
) -> list[dict]:
    """Search cached Bash outputs using a regex pattern.

    Returns matching lines with surrounding context. Each match includes
    entry_id, command, line number, matched line, and context.
    """
    return grep_output(
        pattern=pattern,
        entry_id=entry_id,
        session_id=session_id,
        context_lines=context_lines,
    )


@mcp.tool
def cache_status() -> dict:
    """Show cache statistics: entry count, total size, age range."""
    return get_stats()


def main():
    mcp.run()


if __name__ == "__main__":
    main()
