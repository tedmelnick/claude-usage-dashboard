"""Tests for the pure check in .claude/hooks/protect_paths.py (the PreToolUse hook)."""
import importlib.util
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "protect_paths.py"
_spec = importlib.util.spec_from_file_location("protect_paths", HOOK)
protect_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(protect_paths)
check = protect_paths.protected_reason

BLOCKED = [
    # Sign-in, in the repo or in Claude Code's own folders
    ".credentials.json",
    r"C:\Users\someone\.claude\.credentials.json",
    "/home/someone/.config/claude/.credentials.json",
    "~/.claude/.credentials.json",
    # config.json in any folder, with every way of spelling the project folder
    "config.json", "CONFIG.JSON", "tools/../config.json",
    "usage_dashboard/config.json", "tests/fixtures/config.json",
    r"C:\Projects\usage-dashboard\config.json",
    "c:/projects/USAGE-DASHBOARD/Config.json",
    "/c/Projects/usage-dashboard/config.json",
    "/home/user/usage-dashboard/config.json",
    r"C:\Projects\usage-dashboard\usage_dashboard\config.json",
    # Other personal files
    "config_old.json", "config_backup.json", "dump.json",
    "usage_history.db", "usage_history.db-journal", "found.json",
    "dates_custom.json", "skeeball_custom.json", "skeeball_custom.png",
    "usage_cooldown.json", "refresh_cooldown.json",
    ".env", ".env.local", "tools/.env",
]

ALLOWED = [
    "prices.example.json", "config.example.json",
    ".env.example", ".env.sample", ".env.template", "config.template",
    "usage_dashboard/data/skeeball.example.json",
    "usage_dashboard/config.py", "tests/test_config.py",
    "tests/fixtures/usage_new.json", "release.json", "README.md", "CLAUDE.md",
]


@pytest.mark.parametrize("path", BLOCKED)
def test_blocked(path):
    assert isinstance(check(path), str)


@pytest.mark.parametrize("path", ALLOWED)
def test_allowed(path):
    assert check(path) is None
