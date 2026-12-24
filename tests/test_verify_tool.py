"""Tests for the file checks in tools/verify.py (its window check needs a real screen)."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "verify_tool", Path(__file__).resolve().parent.parent / "tools" / "verify.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

GOOD = {"errors": [], "network": [], "texts": ["Current session", "42%"], "picture": "", "drawn": True}


def test_outside_modules_finds_only_third_party():
    src = ["import json\nfrom . import core\nfrom pathlib import Path\n", "def f():\n    import requests.auth\n"]
    assert verify.outside_modules(src, stdlib={"json", "pathlib"}) == ["requests"]


def test_undocumented_hosts():
    src = ['A = "https://api.github.com/x"\nB = "https://evil.example.net/y"']
    assert verify.undocumented_hosts(src, "Contacts `api.github.com` only.") == ["evil.example.net"]
    # part of a longer name doesn't count as documented
    assert verify.undocumented_hosts(['"https://github.com/x"'], "api.github.com") == ["github.com"]


def test_personal_files_uses_the_hook_rule():
    files = ["README.md", "config.json", "usage_cooldown.json", "prices.example.json"]
    assert verify.personal_files(files, verify._hook_rule()) == ["config.json", "usage_cooldown.json"]


def test_look_problems():
    assert verify.look_problems(GOOD, ["Current session", "42%"]) == []
    bad = dict(GOOD, errors=["Traceback\nValueError: x"], network=["api.anthropic.com"], drawn=False)
    assert len(verify.look_problems(bad, ["68%"])) == 4
