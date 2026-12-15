# Claude Output Cache

Full Bash command outputs are automatically cached by the output-cache plugin.
When output is long or truncated, use the MCP tools instead of re-running commands.

## Tools

- `list_cached_outputs()` — see recent cached outputs with metadata
- `read_cached_output(entry_id, offset, limit)` — read specific portions of output
- `grep_cached_output(pattern)` — search across all cached outputs by regex
- `cache_status()` — check cache health (entry count, size)

## Tips

- Use `grep_cached_output("FAIL|ERROR")` to find failures without re-running tests
- Use `read_cached_output(id, offset=0, limit=50)` to read just the top of a long output
- Prefer cache reads over re-running commands — it's faster and avoids side effects
