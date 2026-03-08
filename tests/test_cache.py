"""Tests for the core cache module."""

import json
import time

import pytest

from claude_output_cache import cache
from claude_output_cache.config import CACHE_DIR


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    """Use a temporary directory for the cache in all tests."""
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    # Also patch the module-level import in config
    monkeypatch.setattr("claude_output_cache.cache.CACHE_DIR", tmp_path)
    return tmp_path


def test_write_and_read_entry(tmp_cache):
    entry_id = cache.write_entry(
        session_id="sess1",
        command="echo hello",
        output="hello\n",
        exit_code=0,
        cwd="/tmp",
    )
    assert entry_id
    entry = cache.read_entry(entry_id)
    assert entry is not None
    assert entry["command"] == "echo hello"
    assert entry["output"] == "hello\n"
    assert entry["exit_code"] == 0
    assert entry["session_id"] == "sess1"
    assert entry["output_lines"] == 1
    assert entry["cwd"] == "/tmp"


def test_read_missing_entry(tmp_cache):
    assert cache.read_entry("nonexistent-12345678") is None


def test_list_entries_ordering(tmp_cache):
    cache.write_entry(session_id="s", command="first", output="a")
    time.sleep(0.01)
    cache.write_entry(session_id="s", command="second", output="b")
    time.sleep(0.01)
    cache.write_entry(session_id="s", command="third", output="c")

    entries = cache.list_entries()
    assert len(entries) == 3
    assert entries[0]["command"] == "third"
    assert entries[2]["command"] == "first"
    # Output should not be in listing
    assert "output" not in entries[0]


def test_list_entries_session_filter(tmp_cache):
    cache.write_entry(session_id="a", command="cmd1", output="x")
    cache.write_entry(session_id="b", command="cmd2", output="y")

    entries = cache.list_entries(session_id="a")
    assert len(entries) == 1
    assert entries[0]["command"] == "cmd1"


def test_list_entries_pagination(tmp_cache):
    for i in range(5):
        cache.write_entry(session_id="s", command=f"cmd{i}", output=str(i))
        time.sleep(0.01)

    page = cache.list_entries(limit=2, offset=1)
    assert len(page) == 2
    assert page[0]["command"] == "cmd3"
    assert page[1]["command"] == "cmd2"


def test_read_output_full(tmp_cache):
    entry_id = cache.write_entry(
        session_id="s", command="ls", output="line1\nline2\nline3"
    )
    result = cache.read_output(entry_id)
    assert result["total_lines"] == 3
    assert result["range_start"] == 0
    assert result["range_end"] == 3
    assert "line1" in result["output"]
    assert "line3" in result["output"]


def test_read_output_pagination(tmp_cache):
    lines = "\n".join(f"line{i}" for i in range(100))
    entry_id = cache.write_entry(session_id="s", command="big", output=lines)

    result = cache.read_output(entry_id, offset=10, limit=5)
    assert result["range_start"] == 10
    assert result["range_end"] == 15
    assert result["total_lines"] == 100
    assert "line10" in result["output"]
    assert "line14" in result["output"]
    assert "line15" not in result["output"]


def test_read_output_missing(tmp_cache):
    result = cache.read_output("nonexistent-12345678")
    assert "error" in result


def test_grep_single_entry(tmp_cache):
    entry_id = cache.write_entry(
        session_id="s", command="test", output="ok\nFAIL: bad thing\nok again"
    )
    results = cache.grep_output("FAIL", entry_id=entry_id)
    assert len(results) == 1
    assert results[0]["line_number"] == 2
    assert "FAIL" in results[0]["line"]
    assert results[0]["entry_id"] == entry_id


def test_grep_all_entries(tmp_cache):
    cache.write_entry(session_id="s", command="a", output="error here\nfine")
    cache.write_entry(session_id="s", command="b", output="fine\nerror there")

    results = cache.grep_output("error")
    assert len(results) == 2


def test_grep_regex(tmp_cache):
    cache.write_entry(
        session_id="s", command="test",
        output="line1\nERROR: something\nwarning: other\nline4",
    )
    results = cache.grep_output("ERROR|warning")
    assert len(results) == 2


def test_grep_invalid_regex(tmp_cache):
    results = cache.grep_output("[invalid")
    assert len(results) == 1
    assert "error" in results[0]


def test_grep_context_lines(tmp_cache):
    output = "\n".join(f"line{i}" for i in range(20))
    cache.write_entry(session_id="s", command="test", output=output)

    results = cache.grep_output("line10", context_lines=2)
    assert len(results) == 1
    assert "line8" in results[0]["context"]
    assert "line12" in results[0]["context"]


def test_evict_by_age(tmp_cache, monkeypatch):
    cache.write_entry(session_id="s", command="old", output="x")
    # Pretend max age is 0 hours (evict everything)
    monkeypatch.setattr("claude_output_cache.cache.MAX_AGE_HOURS", 0)
    time.sleep(0.01)
    deleted = cache.evict_old_entries()
    assert deleted == 1
    assert cache.list_entries() == []


def test_evict_by_size(tmp_cache, monkeypatch):
    # Write entries totaling more than 1 byte
    cache.write_entry(session_id="s", command="a", output="x" * 1000)
    time.sleep(0.01)
    cache.write_entry(session_id="s", command="b", output="y" * 1000)

    # Set max to basically 0
    monkeypatch.setattr("claude_output_cache.cache.MAX_CACHE_SIZE_MB", 0)
    deleted = cache.evict_by_size()
    assert deleted >= 1


def test_get_stats(tmp_cache):
    stats = cache.get_stats()
    assert stats["count"] == 0

    cache.write_entry(session_id="s", command="cmd", output="hello")
    stats = cache.get_stats()
    assert stats["count"] == 1
    assert stats["total_size_mb"] >= 0
    assert stats["oldest"] is not None
    assert stats["newest"] is not None


def test_truncate_large_output(tmp_cache, monkeypatch):
    monkeypatch.setattr("claude_output_cache.cache.MAX_OUTPUT_BYTES", 500)
    big_output = "\n".join(f"line {i}: {'x' * 50}" for i in range(100))
    entry_id = cache.write_entry(session_id="s", command="big", output=big_output)

    entry = cache.read_entry(entry_id)
    assert "truncated" in entry["output"]
    assert len(entry["output"].encode()) <= len(big_output.encode())


def test_description_field(tmp_cache):
    entry_id = cache.write_entry(
        session_id="s", command="npm test", output="ok",
        description="Run test suite",
    )
    entry = cache.read_entry(entry_id)
    assert entry["description"] == "Run test suite"
