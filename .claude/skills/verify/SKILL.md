---
name: verify
description: Check that the dashboard really works after a change. Runs the tests, checks for leaked personal files, unlisted web addresses and third-party imports, then opens the real window with fake data and looks at pictures of it. Use after changing any .py file, before saying a change is done, and before /security-review.
allowed-tools: Read, Glob, Grep, Bash(python tools/verify.py), Bash(python tools/verify.py --quick), PowerShell(python tools/verify.py), PowerShell(python tools/verify.py --quick)
---

# /verify: prove the change works

The automated tests use a stand-in for the window, so they can pass while the real window is broken.
This check opens the real one. It uses a temporary copy with fake data and none of the user's personal files,
blocks the network, and closes each window by itself. Small windows flash up for about 30 seconds: say so first.

1. **Run it:** `python tools/verify.py` from the repo root. Use `--quick` (no windows) only when nothing but
   `.md` files or tests changed.
2. **Look at the pictures.** Read `.verify/dark.png`, `light.png`, `compact.png`, `stale.png` and `update.png`.
   A PASS means the window opened, showed the expected words and raised no errors. It doesn't mean it looks right.
   Check for cut-off or overlapping text, unreadable colors, empty sections and bars that don't match their numbers.
   The demo data is always 42% for the session and 68% for the week.
3. **Exercise the change itself.** The five looks are general. Say how this particular change was tested. If no
   test covers it, add one in `tests/` (`test_gui_smoke.py` shows how to press buttons without a screen).
4. **Fix and run again.** Fix a failure at its cause. Never weaken a check, delete a test or edit
   `tools/verify.py` to get a pass. After three failed tries, stop and explain what is wrong.
5. **Read `docs/THREAT_MODEL.md`** if the change touches `api.py`, `updater.py`, a new file, a new web address or a new
   program the app starts, and say whether each promise there still holds.

## What this can't check
Say which of these apply, and ask the user to check them in the dashboard they normally run:
- real numbers from Anthropic, the sign-in and its renewal (`api.py`)
- desktop alerts (the user can double-click `Test alert.bat`)
- the taskbar icon and progress strip, and the See-through and No background looks
- a real update from GitHub (`updater.py`)

Never run `--dump`, or the dashboard without `--demo`, to check these. Both use the user's real sign-in.

## Report
Plain English, short: the result of each check, what you saw in the pictures, how the change itself was tested, and
what the user still needs to look at. If a picture couldn't be taken, say so. Never commit or push.
