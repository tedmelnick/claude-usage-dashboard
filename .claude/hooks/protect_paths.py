"""Claude Code PreToolUse hook: stops Claude's file tools from opening or changing personal files.

These files hold the user's sign-in, own settings or private data (CLAUDE.md, Rules).
Exit 2 = blocked (the reason on stderr goes to Claude); exit 0 = allowed.
Only Claude's file tools pass through here. The app, the tests and the user never do.
Standard library only, like the rest of the repo.
"""
import json
import posixpath
import re
import sys

# Templates hold placeholders, not personal data, so they stay open: .env.example, prices.example.json.
TEMPLATE_RE = re.compile(r"\.(example|sample|template)(\.[^./]+)?$")


def protected_reason(file):
    """Why Claude may not open this path, or None if it may. Pure: reads no files.

    Only the file name is checked, never the folder, so a project folder spelled another way
    (C:\\x, c:/x, or /c/x in Git Bash) can't let a protected file through. Lower case because
    Windows ignores case; forward slashes so one rule fits every system.
    """
    path = posixpath.normpath(str(file).replace("\\", "/").lower())
    name = posixpath.basename(path)
    if TEMPLATE_RE.search(name):
        return None
    if name == ".credentials.json":
        return "it holds Claude Code's sign-in tokens"
    if name == "config.json" or (name.startswith("config_") and name.endswith(".json")):
        return "it holds the user's own settings"
    if name == "dump.json":
        return "it holds a raw usage reply, which may include account details"
    if name in ("usage_history.db", "usage_history.db-journal"):
        return "it holds the user's saved usage readings"
    if name == "found.json" or name.endswith(("_custom.json", "_custom.png")):
        return "it holds the user's personal data"
    if name.endswith("_cooldown.json"):
        return "it is the app's saved rate-limit wait"
    if name == ".env" or name.startswith(".env."):
        return "it may hold secrets"
    return None


def main():
    try:
        data = json.loads(sys.stdin.buffer.read())
        tool_input = data.get("tool_input") or {}
        file = tool_input.get("file_path") or tool_input.get("notebook_path")
    except Exception:
        return 0   # unreadable input: don't block every file tool
    if not isinstance(file, str) or not file:
        return 0
    why = protected_reason(file)
    if not why:
        return 0
    sys.stderr.write("Blocked: %s is protected because %s. "
                     "Ask the user to look at or change it themselves.\n" % (file, why))
    return 2


if __name__ == "__main__":
    sys.exit(main())
