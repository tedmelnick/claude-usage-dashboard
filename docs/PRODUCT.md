# What this app is for

The principles behind Claude Usage Dashboard, for anyone changing it, Claude included. When a change and this page disagree, stop and ask the maintainer.

## In one sentence
A small window that stays in view and answers "Can I keep working, or am I about to hit my Claude limit?" at a glance.

## Who it's for
People on a paid Claude plan who use Claude Code, mostly on Windows and often with a second monitor. Many aren't programmers. They downloaded a zip, double-clicked `Setup.bat`, and shouldn't have to learn more than that.

## Principles, most important first
1. **Never put someone's sign-in at risk.** No feature is worth it. See [THREAT_MODEL.md](THREAT_MODEL.md).
2. **Tell the truth about the numbers.** If a number is old, estimated or missing, the window says so. A wrong number that looks right is worse than no number.
3. **Readable in one second.** The current session comes first and the weekly limit second. Everything else is extra detail.
4. **Red means act.** Blue is normal, amber is close, red is out or on pace to run out. Never use those three for decoration, and never let color be the only signal: the words say it too.
5. **Quiet by default.** An alert fires once, and only for something a person can act on. Nothing nags, and nothing installs itself.
6. **Explain problems in plain English.** Every error says what happened and what to do next.
7. **Easy to check, easy to remove.** Plain Python that anyone can read, nothing to install but Python and Claude Code, and deleting the folder and the shortcut removes it.
8. **Polite to other people's servers.** The usage address is unofficial. Ask rarely, wait when told to, and say honestly which app is asking.

## What it deliberately doesn't do
- Send prompts, use a model, or spend any of the plan it measures.
- Collect statistics, show ads, or need an account of its own.
- Use third-party packages. Python's standard library only.
- Pretend to be an official Anthropic app.
- Control Claude Code or change its settings. The one exception is `auto_refresh_token`, which is off unless someone turns it on.

## Deciding on a new feature
It belongs if it helps answer the one-sentence question, works with no setup, and still reads at a glance in Compact view or stays out of it. A setting is a cost: pick a good default first, and add a setting only when people really need different answers.

## Done means
- `python tools/verify.py` passes and someone has looked at the pictures it saves.
- The README covers any new setting, web address or program the app starts.
- The changelog says what changed in words a non-programmer understands. Small surprises stay a surprise: call them "small fixes" or "small surprises".
