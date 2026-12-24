# Threat model

What this app protects, from whom, and which risks are accepted. It is written for people changing the code, and for Claude when it reviews a change. To report a security problem, see [SECURITY.md](../SECURITY.md).

## What is worth protecting
1. **Claude Code's sign-in** (`.credentials.json`). Whoever holds it can use the person's Claude account. This matters more than everything else here combined.
2. **The person's computer.** The app can replace its own code through **Update now**, so a bad update could run anything.
3. **Private details:** project names from Claude Code's logs, usage history and settings.

## Promises that must stay true
A change that breaks one of these needs the maintainer's clear yes first.

| Promise | Where it is kept |
|---|---|
| The sign-in is sent only to Anthropic, over HTTPS | The fixed addresses at the top of `api.py` |
| The sign-in is never shown, logged, or copied to another file or an error message | `api.py`; errors name field names and codes, never values |
| Claude Code's sign-in file is changed only if `auto_refresh_token` is on, and the new file is readable only by that user | `refresh_credentials` and `_write_private` in `api.py` |
| The app contacts only the addresses listed in the README | Checked by `tools/verify.py` |
| Nothing installs without a press of **Update now**, and only a published release of this repository | `updater.py`: fixed repository, version tags only, GitHub hosts only |
| An update writes only inside the app's folder and never over personal files | `_safe_extract` and `is_protected` in `updater.py` |
| Text from outside (usage replies, release notes, logs, settings) is only ever shown or counted, never run | Alerts pass text through environment variables or arguments, never inside a script |
| Demo mode contacts nothing | Checked by `tools/verify.py` |
| Personal files never reach GitHub | `.gitignore`, the Claude Code hook, `tools/release.py`, and `tools/verify.py` |

## Who we defend against
- **Someone on the network** reading or changing traffic. HTTPS with Python's normal certificate checks. Never turn those off.
- **A strange or hostile reply** from the usage address or GitHub. Parsing is tolerant, downloads have a size limit, and unsafe paths in a zip are refused.
- **Another user of the same computer** on macOS or Linux. The rewritten sign-in file is private to its owner.
- **Our own mistakes.** A personal file committed by accident, or a new address nobody wrote down. This is the most likely problem of all, so it has the most checks.

## Accepted risks
These are known. Don't report them as new findings or add complicated code to fix them without asking.
- **Someone who already controls the computer or the person's account.** They could read the sign-in directly, without this app.
- **The maintainer's GitHub account being taken over.** Updates trust this repository's published releases, and releases aren't signed. Two-factor sign-in on that account is the defense.
- **The usage address is unofficial.** Anthropic could change or block it. The README tells people before they start.
- **`auto_refresh_token` lets a second program change Claude Code's sign-in.** That is why it is off by default and explained in the README.
- **Local files aren't encrypted.** Usage history and settings are ordinary files in the app's folder.
- **The Claude Code hook covers Claude's file tools only.** A shell command could still read a protected file.

## When a change needs extra care
Look at every promise above again if a change does any of these:
- touches `api.py` or `updater.py`
- adds a web address, or a program the app starts
- saves a new file: add it to `.gitignore`, to `PROTECTED` in `updater.py` and to the hook if it is personal
- prints, logs or shows text that came from a reply or a file
- adds anything that listens for connections (the answer is almost certainly no)
