"""Core cache logic: write, read, list, grep, evict."""

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import CACHE_DIR, MAX_AGE_HOURS, MAX_CACHE_SIZE_MB, MAX_OUTPUT_BYTES


def ensure_cache_dir() -> Path:
    """Create cache directory if needed. Returns the path."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR


def _make_id(session_id: str, command: str, ts: float) -> str:
    """Generate an entry ID from timestamp + hash."""
    ts_ms = int(ts * 1000)
    raw = f"{session_id}:{command}:{ts}"
    h = hashlib.sha256(raw.encode()).hexdigest()[:8]
    return f"{ts_ms}-{h}"


def _truncate_output(output: str) -> str:
    """Truncate output if it exceeds MAX_OUTPUT_BYTES, keeping head + tail."""
    if len(output.encode("utf-8", errors="replace")) <= MAX_OUTPUT_BYTES:
        return output
    lines = output.splitlines(keepends=True)
    keep = MAX_OUTPUT_BYTES // 2
    head_lines = []
    head_size = 0
    for line in lines:
        line_bytes = len(line.encode("utf-8", errors="replace"))
        if head_size + line_bytes > keep:
            break
        head_lines.append(line)
        head_size += line_bytes
    tail_lines = []
    tail_size = 0
    for line in reversed(lines):
        line_bytes = len(line.encode("utf-8", errors="replace"))
        if tail_size + line_bytes > keep:
            break
        tail_lines.append(line)
        tail_size += line_bytes
    tail_lines.reverse()
    skipped = len(lines) - len(head_lines) - len(tail_lines)
    marker = f"\n... [{skipped} lines truncated] ...\n"
    return "".join(head_lines) + marker + "".join(tail_lines)


def write_entry(
    session_id: str,
    command: str,
    output: str,
    exit_code: int | None = None,
    cwd: str = "",
    description: str | None = None,
) -> str:
    """Write a cache entry. Returns the entry ID."""
    cache_dir = ensure_cache_dir()
    ts = time.time()
    entry_id = _make_id(session_id, command, ts)

    output = _truncate_output(output)
    lines = output.splitlines()

    entry = {
        "id": entry_id,
        "session_id": session_id,
        "command": command,
        "description": description,
        "output": output,
        "exit_code": exit_code,
        "timestamp": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(),
        "timestamp_unix": ts,
        "cwd": cwd,
        "output_lines": len(lines),
        "output_bytes": len(output.encode("utf-8", errors="replace")),
    }

    # Atomic write: write to temp file then rename
    target = cache_dir / f"{entry_id}.json"
    fd, tmp_path = tempfile.mkstemp(dir=cache_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(entry, f)
        os.rename(tmp_path, target)
    except Exception:
        # Clean up temp file on failure
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    return entry_id


def read_entry(entry_id: str) -> dict | None:
    """Read a single cache entry by ID. Returns None if not found."""
    path = CACHE_DIR / f"{entry_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def list_entries(
    session_id: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict]:
    """List cache entries (metadata only, no output), newest first."""
    if not CACHE_DIR.exists():
        return []

    entries = []
    for path in CACHE_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if session_id and data.get("session_id") != session_id:
            continue
        # Strip output for listing
        meta = {k: v for k, v in data.items() if k != "output"}
        entries.append(meta)

    entries.sort(key=lambda e: e.get("timestamp_unix", 0), reverse=True)
    return entries[offset : offset + limit]


def read_output(
    entry_id: str,
    offset: int = 0,
    limit: int | None = None,
) -> dict:
    """Read output from a cache entry with line-based offset/limit."""
    entry = read_entry(entry_id)
    if entry is None:
        return {"error": f"Entry {entry_id} not found"}

    lines = entry["output"].splitlines()
    total = len(lines)

    end = total if limit is None else min(offset + limit, total)
    selected = lines[offset:end]

    return {
        "entry_id": entry_id,
        "command": entry["command"],
        "total_lines": total,
        "range_start": offset,
        "range_end": end,
        "output": "\n".join(selected),
    }


def grep_output(
    pattern: str,
    entry_id: str | None = None,
    session_id: str | None = None,
    context_lines: int = 2,
) -> list[dict]:
    """Search cached outputs with regex. Returns matches with context."""
    if not CACHE_DIR.exists():
        return []

    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as e:
        return [{"error": f"Invalid regex: {e}"}]

    targets: list[dict] = []
    if entry_id:
        entry = read_entry(entry_id)
        if entry:
            targets.append(entry)
    else:
        for path in sorted(CACHE_DIR.glob("*.json"), reverse=True):
            try:
                data = json.loads(path.read_text())
            except (json.JSONDecodeError, OSError):
                continue
            if session_id and data.get("session_id") != session_id:
                continue
            targets.append(data)

    results = []
    for entry in targets:
        lines = entry["output"].splitlines()
        for i, line in enumerate(lines):
            if regex.search(line):
                ctx_start = max(0, i - context_lines)
                ctx_end = min(len(lines), i + context_lines + 1)
                results.append({
                    "entry_id": entry["id"],
                    "command": entry["command"],
                    "line_number": i + 1,
                    "line": line,
                    "context": "\n".join(lines[ctx_start:ctx_end]),
                })
    return results


def get_stats() -> dict:
    """Return cache statistics."""
    if not CACHE_DIR.exists():
        return {"count": 0, "total_size_mb": 0.0, "oldest": None, "newest": None}

    files = list(CACHE_DIR.glob("*.json"))
    if not files:
        return {"count": 0, "total_size_mb": 0.0, "oldest": None, "newest": None}

    total_bytes = sum(f.stat().st_size for f in files)
    mtimes = [f.stat().st_mtime for f in files]

    return {
        "count": len(files),
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
        "oldest": datetime.fromtimestamp(min(mtimes), tz=timezone.utc).isoformat(),
        "newest": datetime.fromtimestamp(max(mtimes), tz=timezone.utc).isoformat(),
    }


def evict_old_entries() -> int:
    """Delete entries older than MAX_AGE_HOURS. Returns count deleted."""
    if not CACHE_DIR.exists():
        return 0

    cutoff = time.time() - (MAX_AGE_HOURS * 3600)
    deleted = 0
    for path in CACHE_DIR.glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                deleted += 1
        except OSError:
            continue
    return deleted


def evict_by_size() -> int:
    """Delete oldest entries until total size < MAX_CACHE_SIZE_MB."""
    if not CACHE_DIR.exists():
        return 0

    max_bytes = MAX_CACHE_SIZE_MB * 1024 * 1024
    files = []
    total = 0
    for path in CACHE_DIR.glob("*.json"):
        try:
            size = path.stat().st_size
            mtime = path.stat().st_mtime
            files.append((mtime, size, path))
            total += size
        except OSError:
            continue

    if total <= max_bytes:
        return 0

    # Sort oldest first
    files.sort()
    deleted = 0
    for mtime, size, path in files:
        if total <= max_bytes:
            break
        try:
            path.unlink()
            total -= size
            deleted += 1
        except OSError:
            continue
    return deleted
