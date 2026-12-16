# Security policy

Claude Usage Dashboard reads Claude Code's saved sign-in on your computer, so security problems matter here. Thank you for reporting them privately.

## Reporting a problem
Please don't open a public issue for a security problem.

1. Go to the repository's **Security** tab and choose **Report a vulnerability**. Only the maintainer can see the report.
2. Say what the problem is, the version (click the version next to the title, then **Copy version info**), and the steps that show it.
3. Leave out tokens, the contents of `.credentials.json`, `config.json` or `dump.json`, and anything else tied to your account. If an example needs one, replace it with `REDACTED`.

This is a one-person project, so I can't promise a set time, but I read every report and answer as soon as I can. Reports that could expose someone's sign-in come first. A fix goes out as a new release, which the dashboard offers through **Update now**, and the changelog says what was fixed once that release is out.

## Supported versions
Only the latest release gets security fixes. Update with **Update now**, or download the latest release.

## What counts
- Anything that could expose or change your Claude sign-in, or send it anywhere other than Anthropic.
- A way to make **Update now** install something that isn't a published release of this repository.
- The dashboard contacting anything not listed under "Privacy and safety" in the README.
- Code that runs from data the dashboard reads (the usage reply, release notes, local logs, settings files).

These are not security problems in the dashboard itself:
- Someone who can already change files in the app's folder, or run programs as you, changing what it does.
- Anthropic changing or blocking the usage endpoint. Please open a normal issue for that.

## What the dashboard has access to
- **Reads:** Claude Code's sign-in file (`~/.claude/.credentials.json`) and Claude Code's local logs (`~/.claude/projects`).
- **Writes, only in its own folder:** settings, saved readings and the update backup.
- **Changes Claude Code's sign-in file:** only if you turn on `auto_refresh_token`. The new file can be read only by your user account.
- **Contacts:** Anthropic and GitHub only, as listed in the README.
- **Never:** your password, a model, or a network port of its own.
