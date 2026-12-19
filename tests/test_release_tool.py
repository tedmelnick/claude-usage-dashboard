import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "tools" / "release.py" if (HERE.parent / "tools" / "release.py").exists() else HERE / "release.py"


def load(path):
    spec = importlib.util.spec_from_file_location("release_tool_" + str(abs(hash(str(path)))), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


release = load(TOOL)


def test_bump_version():
    assert release.bump_version("1.2.3", "patch") == "1.2.4"
    assert release.bump_version("1.2.3", "minor") == "1.3.0"
    assert release.bump_version("1.2.3", "major") == "2.0.0"
    assert release.bump_version("1.2.3", "none") == "1.2.3"
    assert release.bump_version("1.2.3", None) == "1.2.3"
    assert release.bump_version("1.2.3", "4.5.6") == "4.5.6"
    with pytest.raises(ValueError):
        release.bump_version("1.2.3", "huge")
    with pytest.raises(ValueError):
        release.bump_version("abc", "patch")


def test_read_and_write_version():
    pat = r'(__version__\s*=\s*")([^"]+)(")'
    text = 'x = 1\n__version__ = "2.4.5"\n'
    assert release.read_version(text, pat) == "2.4.5"
    assert release.write_version(text, pat, "2.5.0") == 'x = 1\n__version__ = "2.5.0"\n'
    js = "export const APP_VERSION = '0.39.0';"
    jpat = r"(APP_VERSION\s*=\s*')([^']+)(')"
    assert release.write_version(js, jpat, "0.40.0") == "export const APP_VERSION = '0.40.0';"
    with pytest.raises(ValueError):
        release.write_version("nothing", pat, "1.0.0")


def test_changelog_notes_and_unreleased():
    text = "# Changelog\n\n## Unreleased\nFeatures\n- New thing\n\n## 1.0.0\n- Old\n"
    assert release.changelog_notes(text, "1.0.0") == "- Old"
    assert release.changelog_notes(text, "2.0.0") == ""
    renamed = release.rename_unreleased(text, "1.1.0")
    assert "## 1.1.0\nFeatures\n- New thing" in renamed
    assert release.changelog_notes(renamed, "1.1.0").startswith("Features")


def test_whats_new_notes():
    js = ("export const WHATS_NEW = [\n"
          "  { v: '0.39.0', notes: ['Post-season: it\\'s <b>new</b>.', \"Second note.\"] },\n"
          "  { v: '0.38.0', notes: ['Old.'] },\n];")
    assert release.whats_new_notes(js, "0.39.0") == "- Post-season: it's new.\n- Second note."
    assert release.whats_new_notes(js, "0.38.0") == "- Old."
    assert release.whats_new_notes(js, "9.9.9") == ""


def test_stamp_keeps_the_rest_and_needs_the_line():
    sample = '"""doc"""\n__version__ = "2.3.0"\n__released__ = "2026-11-21T13:15:00-05:00"   # note\n'
    now = datetime(2026, 12, 2, 9, 5, 7, tzinfo=timezone(timedelta(hours=-5)))
    out = release.stamp(sample, now)
    assert '__released__ = "2026-12-02T09:05:07-05:00"   # note' in out and '__version__ = "2.3.0"' in out
    with pytest.raises(ValueError):
        release.stamp('__version__ = "1"\n')


# ---- end to end, in a throwaway git repo with a local "remote" ----

def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    work.mkdir()
    git(work, "init", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "remote", "add", "origin", str(remote))
    (work / "tools").mkdir()
    (work / "tools" / "release.py").write_text(TOOL.read_text(encoding="utf-8"), encoding="utf-8")
    (work / "pkg.py").write_text('__version__ = "1.0.0"\n__released__ = "2026-01-01T00:00:00-05:00"\n', encoding="utf-8")
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## 1.0.0\n- First\n", encoding="utf-8")
    cfg = {"version_files": [{"path": "pkg.py", "pattern": r'(__version__\s*=\s*")([^"]+)(")'}],
           "stamp": {"path": "pkg.py"},
           "tests": [sys.executable, "-c", "pass"],
           "notes": {"kind": "changelog", "path": "CHANGELOG.md"},
           "branch": "main", "pull_first": True, "publish": False}
    (work / "release.json").write_text(json.dumps(cfg), encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-m", "start")
    git(work, "push", "-u", "origin", "main")
    return work, remote, load(work / "tools" / "release.py")


def test_release_end_to_end(repo):
    work, remote, tool = repo
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n\n## 1.0.0\n- First\n", encoding="utf-8")
    assert tool.main(["minor", "Add shiny"]) == 0
    assert '__version__ = "1.1.0"' in (work / "pkg.py").read_text()
    assert "2026-01-01" not in (work / "pkg.py").read_text()
    assert "## 1.1.0\n- Shiny" in (work / "CHANGELOG.md").read_text()
    assert git(work, "log", "-1", "--format=%s").strip() == "Add shiny"
    assert git(remote, "log", "-1", "--format=%s", "main").strip() == "Add shiny"


def test_staging_steps_never_add_everything():
    steps = release.staging_steps({"add": ["docs/*.md"]}, ["pkg.py", "CHANGELOG.md"])
    assert steps[0] == ("git", "add", "-u")
    assert steps[1] == ("git", "add", "--", "CHANGELOG.md", "docs/*.md", "pkg.py")
    assert all("-A" not in s and "--all" not in s and "." not in s for s in steps)
    assert release.staging_steps({}, []) == [("git", "add", "-u")]


def test_untracked_files_are_left_out_unless_listed(repo, capsys):
    work, remote, tool = repo
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n\n## 1.0.0\n- First\n", encoding="utf-8")
    (work / "usage_cooldown.json").write_text("{}", encoding="utf-8")   # a stray local file
    (work / "docs").mkdir()
    (work / "docs" / "new.md").write_text("new page", encoding="utf-8")
    cfg = json.loads((work / "release.json").read_text())
    cfg["add"] = ["docs/*.md"]
    (work / "release.json").write_text(json.dumps(cfg))
    git(work, "add", "release.json")
    git(work, "commit", "-m", "list docs")
    assert tool.main(["minor", "Add shiny"]) == 0
    shipped = git(work, "show", "--name-only", "--format=", "HEAD").split()
    assert "docs/new.md" in shipped and "pkg.py" in shipped and "CHANGELOG.md" in shipped
    assert "usage_cooldown.json" not in shipped
    assert "usage_cooldown.json" in capsys.readouterr().out   # named as left out
    assert "usage_cooldown.json" in git(work, "status", "--porcelain")


def test_tracked_changes_and_deletions_are_still_committed(repo):
    work, remote, tool = repo
    (work / "extra.txt").write_text("a", encoding="utf-8")
    git(work, "add", "extra.txt")
    git(work, "commit", "-m", "extra")
    (work / "extra.txt").write_text("b", encoding="utf-8")
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n\n## 1.0.0\n- First\n", encoding="utf-8")
    assert tool.main(["patch"]) == 0
    assert "extra.txt" in git(work, "show", "--name-only", "--format=", "HEAD")
    (work / "extra.txt").unlink()
    (work / "CHANGELOG.md").write_text("## Unreleased\n- More\n\n" + (work / "CHANGELOG.md").read_text(), encoding="utf-8")
    assert tool.main(["patch"]) == 0
    assert "extra.txt" in git(work, "show", "--name-status", "--format=", "HEAD")


def test_dry_run_changes_nothing(repo):
    work, remote, tool = repo
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n", encoding="utf-8")
    before = (work / "pkg.py").read_text()
    assert tool.main(["patch", "--dry-run"]) == 0
    assert (work / "pkg.py").read_text() == before
    assert "## Unreleased" in (work / "CHANGELOG.md").read_text()


def test_missing_notes_stop_before_changing_anything(repo):
    work, remote, tool = repo
    before = (work / "pkg.py").read_text()
    assert tool.main(["minor"]) == 1
    assert (work / "pkg.py").read_text() == before


def test_failed_tests_put_everything_back(repo):
    work, remote, tool = repo
    cfg = json.loads((work / "release.json").read_text())
    cfg["tests"] = [sys.executable, "-c", "import sys; sys.exit(1)"]
    (work / "release.json").write_text(json.dumps(cfg))
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n", encoding="utf-8")
    before_py, before_log = (work / "pkg.py").read_text(), (work / "CHANGELOG.md").read_text()
    head = git(work, "rev-parse", "HEAD")
    assert tool.main(["minor"]) == 1
    assert (work / "pkg.py").read_text() == before_py and (work / "CHANGELOG.md").read_text() == before_log
    assert git(work, "rev-parse", "HEAD") == head


def test_wrong_branch_is_refused(repo):
    work, remote, tool = repo
    git(work, "checkout", "-b", "other")
    assert tool.main(["patch"]) == 1


def test_stamp_only_flag(repo):
    work, remote, tool = repo
    assert tool.main(["--stamp-only"]) == 0
    assert "2026-01-01T00:00:00" not in (work / "pkg.py").read_text()


needs_sh = pytest.mark.skipif(sys.platform == 'win32', reason='fake gh is a shell script')


def _fake_gh(tmp_path, monkeypatch, watch_rc=0):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "gh.log"
    script = bin_dir / "gh"
    script.write_text(
        "#!/bin/sh\n"
        'echo "$@" >> "%s"\n'
        'case "$1 $2" in\n'
        '  "auth status") exit 0;;\n'
        '  "run list") echo 4242; exit 0;;\n'
        '  "run watch") exit %d;;\n'
        '  "release create") exit 0;;\n'
        "esac\n" % (log, watch_rc))
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    return log


@needs_sh
def test_publish_waits_for_actions_then_creates_the_release(repo, tmp_path, monkeypatch):
    work, remote, tool = repo
    log = _fake_gh(tmp_path, monkeypatch)
    cfg = json.loads((work / "release.json").read_text())
    cfg["publish"] = True
    (work / "release.json").write_text(json.dumps(cfg))
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n", encoding="utf-8")
    assert tool.main(["minor"]) == 0
    calls = log.read_text()
    assert "run watch 4242 --exit-status" in calls
    assert "release create v1.1.0 --title v1.1.0" in calls and "--target" in calls


@needs_sh
def test_failed_actions_run_blocks_the_release(repo, tmp_path, monkeypatch):
    work, remote, tool = repo
    log = _fake_gh(tmp_path, monkeypatch, watch_rc=1)
    cfg = json.loads((work / "release.json").read_text())
    cfg["publish"] = True
    (work / "release.json").write_text(json.dumps(cfg))
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n", encoding="utf-8")
    assert tool.main(["minor"]) == 1
    assert "release create" not in log.read_text()


@needs_sh
def test_no_publish_flag(repo, tmp_path, monkeypatch):
    work, remote, tool = repo
    log = _fake_gh(tmp_path, monkeypatch)
    cfg = json.loads((work / "release.json").read_text())
    cfg["publish"] = True
    (work / "release.json").write_text(json.dumps(cfg))
    (work / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Shiny\n", encoding="utf-8")
    assert tool.main(["minor", "--no-publish"]) == 0
    assert not log.exists()
