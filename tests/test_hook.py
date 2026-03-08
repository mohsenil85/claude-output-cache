"""Tests for the PostToolUse hook."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from claude_output_cache import cache
from claude_output_cache.hook import _extract_exit_code, _extract_output, main


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr("claude_output_cache.cache.CACHE_DIR", tmp_path)
    return tmp_path


class TestExtractOutput:
    def test_string_response(self):
        assert _extract_output("hello world") == "hello world"

    def test_dict_stdout(self):
        assert _extract_output({"stdout": "output text"}) == "output text"

    def test_dict_message(self):
        assert _extract_output({"message": "msg text"}) == "msg text"

    def test_dict_fallback_json(self):
        result = _extract_output({"some_key": 42})
        assert "42" in result

    def test_empty_string_skipped(self):
        result = _extract_output({"stdout": "", "message": "fallback"})
        assert result == "fallback"


class TestExtractExitCode:
    def test_exit_code(self):
        assert _extract_exit_code({"exit_code": 0}) == 0
        assert _extract_exit_code({"exit_code": 1}) == 1

    def test_no_exit_code(self):
        assert _extract_exit_code({"stdout": "text"}) is None

    def test_string_response(self):
        assert _extract_exit_code("just text") is None


class TestHookMain:
    def test_bash_tool_cached(self, tmp_cache):
        hook_input = {
            "session_id": "test-sess",
            "cwd": "/tmp/test",
            "tool_name": "Bash",
            "tool_input": {"command": "echo hello", "description": "Print hello"},
            "tool_response": {"stdout": "hello\n", "exit_code": 0},
        }
        with patch("sys.stdin", __class__=type(sys.stdin)):
            with patch("json.load", return_value=hook_input):
                with pytest.raises(SystemExit) as exc:
                    main()
                assert exc.value.code == 0

        entries = cache.list_entries()
        assert len(entries) == 1
        assert entries[0]["command"] == "echo hello"

    def test_non_bash_ignored(self, tmp_cache):
        hook_input = {
            "session_id": "test-sess",
            "tool_name": "Write",
            "tool_input": {"file_path": "/tmp/x"},
            "tool_response": {"success": True},
        }
        with patch("json.load", return_value=hook_input):
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 0

        assert cache.list_entries() == []

    def test_empty_command_ignored(self, tmp_cache):
        hook_input = {
            "session_id": "test-sess",
            "tool_name": "Bash",
            "tool_input": {"command": ""},
            "tool_response": {"stdout": ""},
        }
        with patch("json.load", return_value=hook_input):
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 0

        assert cache.list_entries() == []

    def test_malformed_input(self, tmp_cache):
        with patch("json.load", side_effect=json.JSONDecodeError("bad", "", 0)):
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 0

    def test_sample_fixture(self, tmp_cache):
        fixture = json.loads((FIXTURES / "sample_hook_input.json").read_text())
        with patch("json.load", return_value=fixture):
            with pytest.raises(SystemExit) as exc:
                main()
            assert exc.value.code == 0

        entries = cache.list_entries()
        assert len(entries) == 1
        assert entries[0]["command"] == "npm test"
