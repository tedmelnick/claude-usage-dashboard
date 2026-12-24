#!/usr/bin/env python3
"""Checks that the dashboard really works: python tools/verify.py [--quick]

  1. the automated tests pass
  2. the launcher starts and reports the version in the code
  3. no personal file is tracked by git, or would be picked up as a new file
  4. the app imports only Python's standard library
  5. every web address in the code is listed in the README
  6. the real window opens with fake data, in each look, with no errors (skipped by --quick)

Step 6 is what the automated tests can't do, because they use a stand-in for tkinter. It
runs a temporary copy that has none of your personal files in it, blocks the network, and saves a
picture of the dashboard's own window (never the rest of the screen) in .verify/.

It never commits, pushes, installs or contacts anything. Standard library only.
"""
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / ".verify"
SETTLE_MS = 5000     # long enough for the update check, which starts after 3 seconds
TIMEOUT = 60

# name, extra flags, settings, words the window must show
LOOKS = [
    ("dark", [], {}, ["Current session", "Weekly, all models", "42%", "68%"]),
    ("light", [], {"theme": "light"}, ["Current session", "Weekly, all models", "42%"]),
    ("compact", [], {"compact": True}, ["Current session", "Weekly, all models", "42%"]),
    ("stale", ["--stale"], {}, ["Can't reach Anthropic (demo)."]),
    ("update", ["--demo-update"], {}, ["Current session", "\u2191 v"]),   # the blue "newer version" button
]


# ---- the checks that only read files ----

def imported_modules(source):
    """Top-level names of the modules a file imports (its own package's are left out)."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names.add(node.module.split(".")[0])
    return names


def outside_modules(sources, stdlib=None):
    """Imports that aren't part of Python. Needs Python 3.10+; returns None on 3.9."""
    stdlib = stdlib or getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        return None
    used = set().union(*(imported_modules(s) for s in sources)) if sources else set()
    return sorted(used - set(stdlib) - {"usage_dashboard"})


def undocumented_hosts(sources, readme):
    """Web hosts written in the code that the README doesn't mention."""
    hosts = set()
    for s in sources:
        hosts.update(h.lower() for h in re.findall(r"https?://([A-Za-z0-9.-]+[A-Za-z0-9])", s))
    return sorted(h for h in hosts if not re.search(r"(?<![\w.-])" + re.escape(h) + r"(?![\w-])", readme.lower()))


def personal_files(paths, reason):
    """The paths that `reason` (the Claude Code hook's own rule) says are personal."""
    return sorted(p for p in paths if reason(p))


def _hook_rule():
    path = ROOT / ".claude" / "hooks" / "protect_paths.py"
    spec = importlib.util.spec_from_file_location("protect_paths", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.protected_reason


def git_files():
    """Tracked files plus new ones that aren't git-ignored, so never config.json and the like."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=str(ROOT), capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0")
            if p and not p.startswith(SHOTS.name + "/") and (ROOT / p).is_file()]


# ---- the real window ----

def _capture_windows(root, path):
    """Save the window through Windows' own PrintWindow, which draws that one window only."""
    import ctypes
    from ctypes import wintypes as w
    from usage_dashboard.status_icon import encode_png
    user, gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)

    def fn(lib, name, res, *args):
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args
        return f
    hwnd = fn(user, "GetAncestor", w.HWND, w.HWND, w.UINT)(root.winfo_id(), 2) or root.winfo_id()
    rect = w.RECT()
    if not fn(user, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))(hwnd, ctypes.byref(rect)):
        raise OSError("GetWindowRect failed")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise OSError("the window has no size")
    get_dc = fn(user, "GetDC", w.HDC, w.HWND)
    release_dc = fn(user, "ReleaseDC", ctypes.c_int, w.HWND, w.HDC)
    delete_dc = fn(gdi, "DeleteDC", w.BOOL, w.HDC)
    select = fn(gdi, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
    delete = fn(gdi, "DeleteObject", w.BOOL, w.HGDIOBJ)
    screen = get_dc(None)
    mem = fn(gdi, "CreateCompatibleDC", w.HDC, w.HDC)(screen)
    bmp = fn(gdi, "CreateCompatibleBitmap", w.HBITMAP, w.HDC, ctypes.c_int, ctypes.c_int)(screen, width, height)
    old = select(mem, bmp)
    try:
        if not fn(user, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)(hwnd, mem, 2):  # 2: include modern drawing
            raise OSError("PrintWindow failed")
        select(mem, old)   # GetDIBits needs the picture out of the drawing context
        head = (ctypes.c_uint32 * 10)(40, width, (-height) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(width * height * 4)
        got = fn(gdi, "GetDIBits", ctypes.c_int, w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                 ctypes.c_void_p, w.UINT)(mem, bmp, 0, height, buf, head, 0)
        if got != height:
            raise OSError("GetDIBits failed")
    finally:
        delete(bmp)
        delete_dc(mem)
        release_dc(None, screen)
    px = bytearray(buf.raw)
    px[0::4], px[2::4] = px[2::4], px[0::4]      # Windows stores blue first
    px[3::4] = b"\xff" * (width * height)
    Path(path).write_bytes(encode_png(width, height, bytes(px)))


def _capture(root, path):
    root.update()
    if sys.platform.startswith("win"):
        _capture_windows(root, path)
        return
    tool = shutil.which("import")   # ImageMagick, on Linux
    if not tool:
        raise OSError("no picture tool on this system")
    subprocess.run([tool, "-window", str(root.winfo_id()), str(path)], check=True, timeout=20)


def _texts(widget):
    """Every piece of text the window shows, from the real widgets."""
    out = []
    for child in widget.winfo_children():
        try:
            if child.winfo_ismapped():
                out.append(str(child.cget("text")))
        except Exception:
            pass   # frames and canvases have no text
        out.extend(_texts(child))
    return [t for t in out if t.strip()]


def child(copy, shot, flags):
    """Runs inside the temporary copy: open the real window, look at it, close it."""
    sys.path.insert(0, copy)
    import socket
    import tkinter as tk
    import traceback
    report = {"errors": [], "network": [], "texts": [], "picture": "", "drawn": False}

    def refuse(where):
        report["network"].append(str(where))
        raise OSError("tools/verify.py blocks the network")
    socket.create_connection = lambda address, *a, **k: refuse(address)
    socket.getaddrinfo = lambda host, *a, **k: refuse(host)
    socket.socket.connect = lambda self, address: refuse(address)

    # tkinter only prints errors from buttons and timers, so collect them here
    tk.Tk.report_callback_exception = (
        lambda self, kind, value, tb: report["errors"].append("".join(traceback.format_exception(kind, value, tb))))
    real_loop = tk.Tk.mainloop

    def loop(root, n=0):
        def look():
            try:
                report["texts"] = _texts(root)
                report["drawn"] = root.winfo_width() > 100 and root.winfo_height() > 50
                try:
                    _capture(root, shot)
                    report["picture"] = shot
                except Exception as e:
                    report["picture_problem"] = str(e)
            finally:
                root.destroy()
        root.after(SETTLE_MS, look)
        real_loop(root, n)
    tk.Tk.mainloop = loop
    from usage_dashboard.cli import main as app
    try:
        app(flags)
    except Exception:
        report["errors"].append(traceback.format_exc())
    print("VERIFY " + json.dumps(report))


def look_problems(report, words):
    """Plain-language problems with one look; [] when it is fine."""
    out = ["error in the window: " + e.strip().splitlines()[-1] for e in report["errors"]]
    if report["network"]:
        out.append("demo mode tried to use the network: " + ", ".join(report["network"]))
    if not report["drawn"]:
        out.append("the window did not open at a normal size")
    shown = "\n".join(report["texts"])
    out += ["missing from the window: " + w for w in words if w not in shown]
    return out


def check_window(files):
    shutil.rmtree(SHOTS, ignore_errors=True)
    SHOTS.mkdir()
    rows = []
    with tempfile.TemporaryDirectory(prefix="claude-usage-verify-") as tmp:
        for rel in files:
            dest = Path(tmp, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dest)
        for name, flags, settings, words in LOOKS:
            # extras off: seasonal touches change by date, and would make two runs look different
            cfg = dict({"extras": False, "window_x": 60, "window_y": 60}, **settings)
            Path(tmp, "config.json").write_text(json.dumps(cfg), encoding="utf-8")
            shot = SHOTS / (name + ".png")
            cmd = [sys.executable, str(Path(__file__).resolve()), "--child", tmp, str(shot), "--demo"] + flags
            try:
                run = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=TIMEOUT,
                                     encoding="utf-8", errors="replace",
                                     env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"))
            except subprocess.TimeoutExpired:
                rows.append((name, ["the window did not close within %d seconds" % TIMEOUT], None))
                continue
            line = next((s for s in run.stdout.splitlines() if s.startswith("VERIFY ")), None)
            if line is None:
                why = (run.stderr.strip().splitlines() or ["no reason given"])[-1]
                rows.append((name, ["the window did not start: " + why], None))
                continue
            report = json.loads(line[7:])
            rows.append((name, look_problems(report, words), report))
    return rows


# ---- putting it together ----

def main(argv):
    results = []

    def step(name, problems, note=""):
        results.append(not problems)
        print(("PASS  " if not problems else "FAIL  ") + name + (" (%s)" % note if note else ""))
        for p in problems:
            print("        " + p)
        sys.stdout.flush()

    run = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=str(ROOT), capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    lines = (run.stdout.strip() or run.stderr.strip() or "no output").splitlines()
    step("automated tests", [] if run.returncode == 0 else lines[-15:], lines[-1] if run.returncode == 0 else "")

    init = (ROOT / "usage_dashboard" / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r"__version__\s*=\s*\"([^\"]+)\"", init).group(1)
    run = subprocess.run([sys.executable, "claude_usage_dashboard.py", "--version"], cwd=str(ROOT),
                         capture_output=True, text=True)
    step("launcher starts", [] if run.stdout.strip() == version else [run.stderr.strip() or run.stdout.strip()],
         "v" + version)

    files = git_files()
    step("no personal files in git", personal_files(files, _hook_rule()))

    sources = [p.read_text(encoding="utf-8") for p in sorted((ROOT / "usage_dashboard").glob("*.py"))]
    outside = outside_modules(sources)
    if outside is None:
        print("SKIP  standard library only (needs Python 3.10 or newer to check)")
    else:
        step("standard library only", outside)
    step("web addresses are in the README",
         undocumented_hosts(sources, (ROOT / "README.md").read_text(encoding="utf-8")))

    if "--quick" in argv:
        print("SKIP  the real window (--quick)")
    else:
        personal = personal_files(files, _hook_rule())   # never copied, even if one was tracked by mistake
        for name, problems, report in check_window([f for f in files if f not in personal]):
            note = ""
            if report is not None:
                note = (".verify/%s.png" % name if report["picture"]
                        else "no picture: " + report.get("picture_problem", "unknown"))
            step("window, " + name, problems, note)

    failed = results.count(False)
    print("\n%s" % ("Everything checked passed." if not failed else "%d check(s) failed." % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        sys.exit(main(sys.argv[1:]))
