"""One-command release tool. The same file works in every app; a small release.json says where
the version lives, how to run the tests and where the release notes are.

    python tools/release.py minor              bump 1.2.3 -> 1.3.0, test, commit, push, publish
    python tools/release.py patch "Fix typo"   same, with your own commit message
    python tools/release.py 2.0.0              set an exact version
    python tools/release.py                    no bump: stamp, test, commit, push (version unchanged)
    python tools/release.py minor --dry-run    show what would happen and change nothing
    python tools/release.py minor --no-publish skip the GitHub release step

Steps: check the release notes have an entry, bump the version files, stamp the release time,
run the tests (if any fail, every file is put back and nothing is committed), stage (`git add -u`
for tracked files, plus the files this tool edited and anything in the "add" list; other new files are
NOT committed), `git commit`, `git push`, then (if `gh`, GitHub's command-line tool, is installed and signed
in) wait for the green Actions run and create the vX.Y.Z release with the notes.

release.json (all keys optional except version_files):
  version_files  [{"path": "...", "pattern": "regex with 3 groups: before, the version, after"}]
  stamp          {"path": "...", "pattern": "..."}  a __released__ line to set to the current time
  tests          ["npm", "test"]   the command that must pass
  notes          {"kind": "changelog", "path": "CHANGELOG.md"}   "## 1.2.3" sections (a
                 "## Unreleased" heading is renamed to the new version), or
                 {"kind": "whats_new", "path": "public/help.js"}   { v: '1.2.3', notes: [...] }
  add            ["docs/new-page.md", "tests/*.py"]  new (untracked) files or globs to commit too;
                 untracked files not listed here are left out and named in the output
  branch         refuse to run on any other branch
  pull_first     true: `git pull --rebase` before pushing (for repos a bot also commits to)
  publish        true: create the GitHub release at the end
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "release.json"
DEFAULT_STAMP = r'^(__released__\s*=\s*)"[^"]*"'
_BUMP_RE = re.compile(r"^(patch|minor|major|none|\d+\.\d+\.\d+)$")


def load_config(path=None):
    path = Path(path or CONFIG)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _stamp_path(cfg):
    st = cfg.get("stamp")
    return ROOT / st["path"] if st else None


INIT = _stamp_path(load_config())   # the file whose __released__ line gets the time (tests swap it)


# ---- small pure helpers (these are what the tests cover) ----

def stamp(text, now=None, pattern=None):
    """`text` with the __released__ line set to `now` (default: this moment, with this PC's UTC offset)."""
    now = now or datetime.now().astimezone()
    rx = re.compile(pattern or DEFAULT_STAMP, re.M)
    new, n = rx.subn(lambda m: '%s"%s"' % (m.group(1), now.isoformat(timespec="seconds")), text, count=1)
    if n != 1:
        raise ValueError("No __released__ line found to stamp")
    return new


def bump_version(current, how):
    """'1.2.3' + patch/minor/major/none/'2.0.0' -> the new version."""
    if how in (None, "", "none"):
        return current
    if re.fullmatch(r"\d+\.\d+\.\d+", how):
        return how
    try:
        a, b, c = (int(x) for x in current.split("."))
    except ValueError:
        raise ValueError("The current version %r isn't X.Y.Z, so it can't be bumped" % current)
    if how == "major":
        return "%d.0.0" % (a + 1)
    if how == "minor":
        return "%d.%d.0" % (a, b + 1)
    if how == "patch":
        return "%d.%d.%d" % (a, b, c + 1)
    raise ValueError("Unknown bump %r (use patch, minor, major or an exact X.Y.Z)" % how)


def read_version(text, pattern):
    m = re.search(pattern, text, re.M)
    if not m:
        raise ValueError("Version not found with pattern: " + pattern)
    return m.group(2)


def write_version(text, pattern, new):
    out, n = re.subn(pattern, lambda m: m.group(1) + new + m.group(3), text, count=1, flags=re.M)
    if n != 1:
        raise ValueError("Version not found with pattern: " + pattern)
    return out


def changelog_notes(text, version):
    """The body of the '## <version>' section (also '## v<version>'), or ''."""
    m = re.search(r"^##\s+v?%s\s*$" % re.escape(version), text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^##\s", rest, re.M)
    return (rest[:nxt.start()] if nxt else rest).strip()


def rename_unreleased(text, version):
    """'## Unreleased' -> '## <version>' (only when that heading exists)."""
    return re.sub(r"^##\s+Unreleased\s*$", "## " + version, text, count=1, flags=re.M | re.I)


def whats_new_notes(text, version):
    """Notes from a JS entry like { v: '0.39.0', notes: ['a', 'b'] }, as a bullet list, or ''.
    Other fields may come between v and notes, like { v: '0.50.0', date: '2026-12-10', credit: {...}, notes: [...] },
    but never another entry's v."""
    m = re.search(r"\{\s*v:\s*['\"]%s['\"]\s*,(?:(?!\{\s*v:).)*?\bnotes:\s*\[(.*?)\]\s*\}" % re.escape(version), text, re.S)
    if not m:
        return ""
    items = []
    for s in re.finditer(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", m.group(1)):
        raw = s.group(1) if s.group(1) is not None else s.group(2)
        raw = re.sub(r"\\(.)", r"\1", raw)
        raw = re.sub(r"<[^>]+>", "", raw).strip()
        if raw:
            items.append("- " + raw)
    return "\n".join(items)


def find_notes(cfg, version):
    n = cfg.get("notes")
    if not n:
        return None   # no notes configured: nothing to check
    text = (ROOT / n["path"]).read_text(encoding="utf-8")
    if n.get("kind") == "whats_new":
        return whats_new_notes(text, version)
    return changelog_notes(text, version)


# ---- running things ----

def run(*cmd, capture=False):
    print("> " + " ".join(cmd))
    exe = shutil.which(cmd[0])
    full = [exe] + list(cmd[1:]) if exe else list(cmd)
    if capture:
        return subprocess.run(full, cwd=str(ROOT), capture_output=True, text=True)
    return subprocess.run(full, cwd=str(ROOT))


def _git_out(*args):
    r = run("git", *args, capture=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def staging_steps(cfg, touched):
    """The git commands that stage a release: tracked files (`add -u`), then an explicit list
    (the files this tool edited plus release.json's "add" entries). Never `add -A`, which would
    commit any stray untracked file."""
    steps = [("git", "add", "-u")]
    explicit = sorted({str(Path(p).as_posix()) for p in touched} | set(cfg.get("add") or []))
    if explicit:
        steps.append(("git", "add", "--") + tuple(explicit))
    return steps


def publish_release(version, sha, notes):
    """Wait for the Actions run on `sha`, then create the vX.Y.Z release. Returns 0 on success."""
    if not shutil.which("gh"):
        print("GitHub's gh tool isn't installed, so the release wasn't created. Publish v%s on github.com." % version)
        return 0
    if run("gh", "auth", "status", capture=True).returncode != 0:
        print("gh isn't signed in (run: gh auth login), so the release wasn't created. Publish v%s on github.com." % version)
        return 0
    run_id = ""
    for _ in range(12):   # a run can take a few seconds to appear
        r = run("gh", "run", "list", "--commit", sha, "--json", "databaseId", "--jq", ".[0].databaseId", capture=True)
        run_id = r.stdout.strip() if r.returncode == 0 else ""
        if run_id:
            break
        time.sleep(5)
    if run_id:
        if run("gh", "run", "watch", run_id, "--exit-status").returncode != 0:
            print("The Actions run failed, so v%s was NOT published. Fix it, then publish on github.com." % version)
            return 1
    else:
        print("No Actions run found for this commit; publishing without waiting.")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(notes or "")
        notes_file = f.name
    try:
        rc = run("gh", "release", "create", "v" + version, "--title", "v" + version,
                 "--notes-file", notes_file, "--target", sha).returncode
    finally:
        Path(notes_file).unlink(missing_ok=True)
    if rc != 0:
        print("Creating the release failed (does tag v%s already exist?)." % version)
        return 1
    print("Published v%s." % version)
    return 0


def main(argv):
    if argv == ["--stamp-only"]:   # what the git hook runs before every commit
        if INIT is None:
            return 0
        INIT.write_text(stamp(INIT.read_text(encoding="utf-8")), encoding="utf-8")
        return 0
    flags = {a for a in argv if a in ("--dry-run", "--no-publish")}
    args = [a for a in argv if a not in flags]
    how = None
    if args and _BUMP_RE.match(args[0]):
        how = args.pop(0)
    message = " ".join(args).strip()

    cfg = load_config()
    if not cfg.get("version_files"):
        print("release.json with a version_files list is missing, so nothing was changed.")
        return 1
    if not (ROOT / ".git").exists():
        print("This folder isn't a git clone. Nothing was changed.")
        return 1
    branch = _git_out("rev-parse", "--abbrev-ref", "HEAD")
    if cfg.get("branch") and branch != cfg["branch"]:
        print("You are on '%s' but releases are made from '%s'. Nothing was changed." % (branch, cfg["branch"]))
        return 1

    vf = cfg["version_files"]
    try:
        first = (ROOT / vf[0]["path"]).read_text(encoding="utf-8")
        current = read_version(first, vf[0]["pattern"])
        new = bump_version(current, how)
    except (ValueError, OSError) as e:
        print(str(e) + ". Nothing was changed.")
        return 1

    # the notes for the new version must exist (an Unreleased heading counts) before anything changes
    notes_cfg = cfg.get("notes") or {}
    notes = find_notes(cfg, new)
    pending_unreleased = False
    if notes == "" and notes_cfg.get("kind", "changelog") == "changelog":
        text = (ROOT / notes_cfg["path"]).read_text(encoding="utf-8")
        if re.search(r"^##\s+Unreleased\s*$", text, re.M | re.I):
            pending_unreleased = True
            notes = changelog_notes(rename_unreleased(text, new), new)
    if notes == "":
        print("No release notes for v%s in %s. Add them first (for a changelog, a '## %s' or '## Unreleased' "
              "section). Nothing was changed." % (new, notes_cfg.get("path"), new))
        return 1

    print("Branch %s · version %s -> %s" % (branch, current, new))
    if "--dry-run" in flags:
        print("Dry run: would bump the version files, stamp the time, run %s, commit, push%s." % (
            " ".join(cfg["tests"]) if cfg.get("tests") else "(no tests)",
            " and publish v%s on GitHub" % new if cfg.get("publish") and "--no-publish" not in flags else ""))
        return 0

    paths = {ROOT / f["path"] for f in vf}
    if cfg.get("stamp"):
        paths.add(_stamp_path(cfg))
    if pending_unreleased:
        paths.add(ROOT / notes_cfg["path"])
    before = {p: p.read_text(encoding="utf-8") for p in paths}

    try:
        for f in vf:
            p = ROOT / f["path"]
            p.write_text(write_version(p.read_text(encoding="utf-8"), f["pattern"], new), encoding="utf-8")
        if pending_unreleased:
            p = ROOT / notes_cfg["path"]
            p.write_text(rename_unreleased(p.read_text(encoding="utf-8"), new), encoding="utf-8")
        if cfg.get("stamp"):
            p = _stamp_path(cfg)
            p.write_text(stamp(p.read_text(encoding="utf-8"), pattern=cfg["stamp"].get("pattern")), encoding="utf-8")
    except ValueError as e:
        for p, t in before.items():
            p.write_text(t, encoding="utf-8")
        print(str(e) + ". Everything was put back.")
        return 1

    if cfg.get("tests"):
        if run(*cfg["tests"]).returncode != 0:
            for p, t in before.items():
                p.write_text(t, encoding="utf-8")
            print("The tests failed, so the files were put back and nothing was committed.")
            return 1
    else:
        print("No tests configured, so none were run.")

    message = message or ("Release v%s" % new)
    touched = [p.relative_to(ROOT) for p in paths]
    steps = staging_steps(cfg, touched)
    steps.append(("git", "commit", "-m", message))
    if cfg.get("pull_first"):
        steps.append(("git", "pull", "--rebase"))
    steps.append(("git", "push"))
    for cmd in steps:
        if run(*cmd).returncode != 0:
            print("Stopped at: " + " ".join(cmd))
            return 1
        if cmd[:2] == ("git", "add") and cmd[2] != "-u":
            left = _git_out("ls-files", "--others", "--exclude-standard")
            if left:
                print("Not committed (new files not in the \"add\" list):\n  " + left.replace("\n", "\n  "))
    print("Pushed v%s." % new)
    if cfg.get("publish") and "--no-publish" not in flags:
        return publish_release(new, _git_out("rev-parse", "HEAD"), notes)
    print("Not publishing a GitHub release (publish is off). Tag and publish on github.com if you want one.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
