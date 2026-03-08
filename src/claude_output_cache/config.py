"""Configuration constants with environment variable overrides."""

import os
from pathlib import Path

CACHE_DIR = Path(os.environ.get("CLAUDE_OUTPUT_CACHE_DIR", "/tmp/claude-output-cache"))
MAX_AGE_HOURS = int(os.environ.get("CLAUDE_OUTPUT_CACHE_MAX_AGE_HOURS", "4"))
MAX_CACHE_SIZE_MB = int(os.environ.get("CLAUDE_OUTPUT_CACHE_MAX_SIZE_MB", "100"))
MAX_OUTPUT_BYTES = int(os.environ.get("CLAUDE_OUTPUT_CACHE_MAX_OUTPUT_BYTES", str(5 * 1024 * 1024)))  # 5MB
