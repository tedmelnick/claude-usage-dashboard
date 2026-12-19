---
name: release
description: Pre-release check for this repo. Checks the CHANGELOG notes, says whether the change needs a version bump and which kind, flags untracked files, and prints the Release.bat command for the user to run. Never commits, pushes or releases.
disable-model-invocation: true
allowed-tools: Read, Glob, Bash(git status:*), Bash(git diff --name-status:*), Bash(git log:*), Bash(python -m pytest -q), Bash(python tools/release.py --dry-run:*)
---

# /release: check, then hand over the command

**Never** run `git add`, `git commit`, `git push`, `git tag`, `Release.bat`, or `tools/release.py` without
`--dry-run`, and don't edit files unless the user asks. The user runs the release themselves.

1. **What changed.** The last release is
   `git log -1 --format=%h -G "__version__" -- usage_dashboard/__init__.py`. (Use `-G`, because the
   pre-commit hook stamps `__released__` in that file on every commit.) List
   `git diff --name-status <that>` and `git status --porcelain`, including untracked files.
2. **Untracked files.** release.py stages tracked files only (`git add -u`) plus anything in the `add` list in
   release.json, so an untracked file is left out of the release unless it is listed there or `git add`-ed first.
   List them all near the top of the report, and say which new files are meant to ship (those need `git add`). If any untracked or changed file matches a personal-file
   pattern from CLAUDE.md, it's a **hard stop**: say so plainly, print no Release.bat line, and tell the
   user to delete it or git-ignore it first. The patterns are `config.json`, `config_*.json`, `found.json`,
   `usage_history.db`, `dump.json`, `*_custom.*`, `*_cooldown.json`, `.credentials.json`, `.env*`, and any
   file holding tokens. Report these by name only. Don't open them.
3. **Bump or not.**
   - No bump: only `README.md`, `CLAUDE.md`, `CHANGELOG.md`, `.gitignore`, `.claude/`, `.github/` or
     `tests/` changed. Release.bat then keeps the version, stamps the time, runs the tests, commits and
     pushes. An `## Unreleased` section stays as it is and goes out with the next bumped release.
   - Otherwise a bump is needed: `minor` for a new feature or a visible change in the window, `patch` for
     fixes, safety work and wording. Ask if unsure. Use `major` only if the user says so.
   - New version = `__version__` in `usage_dashboard/__init__.py` bumped. If `__version__` already differs
     from the last release's version (someone bumped it by hand), warn: release.py bumps it itself.
4. **Notes.** The notes are in `CHANGELOG.md` (release.json says so, and release.py refuses to run
   without them). For a bump there must be an `## Unreleased` section (release.py renames it to the new
   version) or a `## <new version>` section. Entries are plain, non-technical English, grouped under
   `Features` / `Fixes` / `Security` / `Other`. With no bump, the current version's section must exist. If
   notes are missing or wrong, say what's missing and stop (offer to draft them).
5. **CLAUDE.md rules.** Each change has a CHANGELOG entry. A new `config.json` setting, network address or
   external program is documented in the README (settings and "Privacy and safety"). A new user-data file
   is added to `PROTECTED` in `updater.py` and to `.gitignore`. New module-level persisted state is
   redirected in `tests/conftest.py`. No third-party imports, and nothing newer than Python 3.9.
6. **Tests.** Run `python -m pytest -q`, then `python tools/release.py --dry-run [bump]` (it changes nothing).
7. **Security review.** If any changed file is a `.py`, `.bat` or `.sh` file, or under `.claude/hooks/` or
   `.github/workflows/`, or is `.claude/settings.json` or `release.json`, say that it still needs
   `/security-review` before release. Treat `usage_dashboard/api.py` (OAuth credentials) as especially
   sensitive. Docs-only changes (`.md`, `.txt`) skip the review.
8. **Report.** List untracked files first, then each check as passed or failed, then the security-review
   line. Then add this sentence: "Drop `--no-publish` only if you want a published GitHub release; that is
   what the in-app updater installs." End with the one line for the user to run (PowerShell), and nothing
   after it:
   - no bump: `cd D:\Dev\claude-usage-dashboard; .\Release.bat "<message>" --no-publish`
   - bump: `cd D:\Dev\claude-usage-dashboard; .\Release.bat <patch|minor|major> "v<new>: <short summary>" --no-publish`
