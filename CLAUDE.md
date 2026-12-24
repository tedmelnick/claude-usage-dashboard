# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is
An always-on-top tkinter window showing Claude plan usage (session/weekly limits, projections, alerts, Claude Code token history). Python 3.9+, **standard library only**: no third-party runtime dependencies. Keep it that way (pytest is the only dev dependency). Windows is the primary platform; macOS/Linux are tested only through the automated tests.

## Commands
```
python -m pip install pytest==8.4.2
python -m pytest -q                                   # full suite (CI: Windows + Ubuntu, Python 3.9/3.12/3.13)
python -m pytest tests/test_core.py -q                # one file
python -m pytest tests/test_core.py::test_name -q     # one test
python tools/verify.py [--quick]                      # full check, real window included (the /verify skill)
python claude_usage_dashboard.py --version            # CI also checks the launcher starts
python claude_usage_dashboard.py --demo [--stale]     # run the window with fake data
python claude_usage_dashboard.py --demo-update        # fake "newer release" pill, installs nothing
python claude_usage_dashboard.py --dump               # save the raw usage reply to dump.json
python claude_usage_dashboard.py --test-alert         # send a test notification
python claude_usage_dashboard.py --demo --egg-date=2026-12-24T23:59:40   # preview a date's extras
```
There is no build or lint step. The `.bat` files are thin wrappers around these commands.

## Releasing
`Release.bat` is the normal way to release. It wraps `python tools/release.py [patch|minor|major|X.Y.Z] ["message"] [--dry-run] [--no-publish]`, which is driven by `release.json`: it requires a `## X.Y.Z` (or `## Unreleased`) section in `CHANGELOG.md`, bumps `__version__` in `usage_dashboard/__init__.py`, stamps `__released__`, runs the tests (rolling back on failure), then stages tracked files (`git add -u`) plus the `add` list in `release.json`, commits, pushes, and creates the GitHub release via `gh`. `tools/release.py` is a shared tool used across several apps, so keep it generic. `tools/install_hook.py` installs a pre-commit hook that runs `release.py --stamp-only`, so commits may modify `__init__.py`.

The in-app updater installs **published GitHub releases** (tag `vX.Y.Z`), and refuses one whose `__version__` doesn't match its tag.

## Architecture
`claude_usage_dashboard.py` → `usage_dashboard/cli.py` (flag parsing) → `gui.run_gui()`.

Separation of concerns:
- **`core.py`**: pure logic (no GUI, no network): parsing the usage reply into limits, run-out projections, formatting, and the refresh/backoff delays (`next_delay`, `stretch_delay`, `BACKOFF_CAP` by error kind).
- **`api.py`**: reads Claude Code's sign-in (`.credentials.json` in the first of `claude_config_dirs()`: `CLAUDE_CONFIG_DIR` (comma-separated), else `~/.claude`, then `~/.config/claude`), calls the unofficial `api.anthropic.com/api/oauth/usage` endpoint, optional OAuth token refresh (`auto_refresh_token`, which rewrites the credentials file privately), and rate-limit cooldowns persisted to `refresh_cooldown.json` / `usage_cooldown.json` so they survive restarts. Errors are raised as `UsageError` with a kind that drives backoff.
- **`history.py`**: scans Claude Code's local `~/.claude/projects/**/*.jsonl` logs for tokens by model family and project (with a per-file cache), and `SnapshotStore` (SQLite `usage_history.db`) for the weekly-peak trend.
- **`alerts.py`**: `AlertTracker` (first reading is only a baseline; each threshold fires once and re-arms) plus platform notification commands (PowerShell / osascript / notify-send).
- **`updater.py`**: GitHub release check and in-place install, with backup to `_backup_before_update/` and rollback. Network functions take an `opener` arg so tests stand in for GitHub. `PROTECTED` lists user files an update must never overwrite: add new user-data files there.
- **`status_icon.py`**: rasterises the live taskbar icon to PNG in pure Python. **`taskbar.py`**: Windows COM progress strip via ctypes, a no-op elsewhere.
- **`eggs.py`** + `usage_dashboard/data/*.json`: seasonal accents, quips and hidden extras (all off with `extras: false`). Trigger values are deliberately XOR+base64 "scrambled" blobs (`scramble`/`unscramble`) so the code doesn't spoil surprises. Personal overrides live in git-ignored `*_custom.json` files next to `config.json`.
- **`gui.py`**: one large `run_gui()` closure. **tkinter is imported only inside `run_gui()`** so every other module (and the tests) work without tkinter. A daemon worker thread fetches usage/history and posts `(kind, payload)` messages onto a `queue.Queue`; the Tk main loop drains it in `poll()` every 300 ms. Never touch Tk widgets from the worker thread. A `wake` Event lets Refresh and clicks cut the wait short.
- **`config.py`**: `APP_DIR` is the repo root. `config.json`, `usage_history.db`, `dump.json` and the cooldown files all live there (git-ignored). `DEFAULT_CONFIG` plus `_clean()` validate the loaded settings. The config is re-saved when the window closes.

## Tests
- `tests/conftest.py` puts the repo on `sys.path` and, autouse, redirects the api cooldown files to `tmp_path` and resets the `_REFRESH`/`_USAGE` state. Follow that pattern for any new module-level persisted state.
- `tests/test_gui_smoke.py` runs the whole window against a fake `tkinter` module (a `Widget` that accepts any call; `FakeRoot.after` records callbacks rather than scheduling them). New tk widget types or `winfo_*` calls used in `gui.py` may need adding to that stand-in.
- API reply fixtures live in `tests/fixtures/`.

## Conventions
- The usage endpoint is unofficial. When its format changes, the app reports the field names it got (`reply_problem`) rather than crashing. Keep parsing tolerant.
- User-facing text (README, CHANGELOG, UI strings) is plain, non-technical English. CHANGELOG entries go under `## Unreleased` (the release tool renames it to the version) with `Features` / `Fixes` / `Security` / `Other` groups.
- README documents every `config.json` setting and every network address and external program the app uses (the "Privacy and safety" section). Update it when adding any of these.

## Principles
- `docs/PRODUCT.md`: who the app is for and what it deliberately doesn't do. Read it before adding or changing a feature.
- `docs/THREAT_MODEL.md`: what must stay safe, and which risks are accepted. Read it before touching `api.py` or `updater.py`, and use it in `/security-review`.

## Rules
- A code change isn't done until `/verify` passes and you have looked at its pictures. The tests alone can't see the real window.
- Use only the standard library, and keep the code working on Python 3.9.
- Never commit `config.json`, `found.json`, `usage_history.db`, `*_custom.*`, `*_cooldown.json` or any file holding tokens. `usage_dashboard/api.py` handles OAuth credentials, so treat any change there as security-sensitive.
- `release.py` leaves out new files unless they are `git add`-ed first or in the `add` list in `release.json`, so check `git status` for untracked files before any release.
- Claude never commits or pushes. The user releases by running `Release.bat`.
- Every change adds an entry under `## Unreleased` in `CHANGELOG.md`.
- Code changes need `/security-review` before release.
