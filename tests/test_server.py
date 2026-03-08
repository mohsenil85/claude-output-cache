"""Tests for the MCP server tool functions."""

import time

import pytest

from claude_output_cache import cache
from claude_output_cache.server import (
    cache_status,
    grep_cached_output,
    list_cached_outputs,
    read_cached_output,
)


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr("claude_output_cache.cache.CACHE_DIR", tmp_path)
    return tmp_path


def test_list_returns_metadata_only(tmp_cache):
    cache.write_entry(session_id="s", command="ls", output="file1\nfile2\n")
    result = list_cached_outputs()
    assert len(result) == 1
    assert "output" not in result[0]
    assert result[0]["command"] == "ls"


def test_list_with_session_filter(tmp_cache):
    cache.write_entry(session_id="a", command="cmd1", output="x")
    cache.write_entry(session_id="b", command="cmd2", output="y")

    result = list_cached_outputs(session_id="a")
    assert len(result) == 1
    assert result[0]["command"] == "cmd1"


def test_read_full_output(tmp_cache):
    eid = cache.write_entry(session_id="s", command="cat f", output="line1\nline2\nline3")
    result = read_cached_output(entry_id=eid)
    assert result["total_lines"] == 3
    assert "line1" in result["output"]
    assert "line3" in result["output"]


def test_read_with_offset_limit(tmp_cache):
    lines = "\n".join(f"line{i}" for i in range(50))
    eid = cache.write_entry(session_id="s", command="big", output=lines)

    result = read_cached_output(entry_id=eid, offset=5, limit=3)
    assert result["range_start"] == 5
    assert result["range_end"] == 8
    assert "line5" in result["output"]
    assert "line7" in result["output"]


def test_read_missing_entry(tmp_cache):
    result = read_cached_output(entry_id="nonexistent-00000000")
    assert "error" in result


def test_grep_finds_matches(tmp_cache):
    cache.write_entry(
        session_id="s", command="test",
        output="pass\nFAIL: thing broke\npass\nERROR: bad\n",
    )
    results = grep_cached_output(pattern="FAIL|ERROR")
    assert len(results) == 2


def test_grep_with_context(tmp_cache):
    output = "\n".join(f"line{i}" for i in range(20))
    cache.write_entry(session_id="s", command="test", output=output)

    results = grep_cached_output(pattern="line10", context_lines=3)
    assert len(results) == 1
    assert "line7" in results[0]["context"]
    assert "line13" in results[0]["context"]


def test_grep_specific_entry(tmp_cache):
    eid1 = cache.write_entry(session_id="s", command="a", output="needle here")
    eid2 = cache.write_entry(session_id="s", command="b", output="needle there")

    results = grep_cached_output(pattern="needle", entry_id=eid1)
    assert len(results) == 1
    assert results[0]["entry_id"] == eid1


def test_cache_status_empty(tmp_cache):
    result = cache_status()
    assert result["count"] == 0


def test_cache_status_with_entries(tmp_cache):
    cache.write_entry(session_id="s", command="a", output="x")
    cache.write_entry(session_id="s", command="b", output="y")

    result = cache_status()
    assert result["count"] == 2
    assert result["total_size_mb"] >= 0
