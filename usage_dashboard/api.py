"""Talking to Anthropic: Claude Code's saved sign-in and the usage endpoint."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__
from .config import APP_DIR, FALLBACK_UA, OLD_DEFAULT_UA

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
# Claude Code now refreshes on platform.claude.com; the older console host is kept as a fallback.
TOKEN_URLS = ("https://platform.claude.com/v1/oauth/token",
              "https://console.anthropic.com/v1/oauth/token")
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"  # Claude Code's public OAuth client
# Both requests name this app in their User-Agent. "claude-code" in config.json's user_agent
# makes the usage request follow the installed Claude Code version instead (the old behaviour).
APP_UA = f"claude-usage-dashboard/{__version__}"
TOKEN_UA = APP_UA


# After the token endpoint answers 429 the app stops asking it: first for 5 minutes, then
# 10, 20, 40, and at most an hour (a longer Retry-After from the server wins). Meanwhile it
# only re-reads Claude Code's sign-in file, so it picks up a token Claude Code refreshed.
# The wait is saved to a file, so restarting or updating the app doesn't cut it short.
REFRESH_COOLDOWN_FIRST = 300
REFRESH_COOLDOWN_MAX = 3600
COOLDOWN_PATH = APP_DIR / "refresh_cooldown.json"
_REFRESH = {"until": 0.0, "hits": 0, "loaded": False}


def _load_cooldown(now):
    """Pick up a wait saved by an earlier run (read once)."""
    if _REFRESH["loaded"]:
        return
    _REFRESH["loaded"] = True
    try:
        saved = json.loads(COOLDOWN_PATH.read_text(encoding="utf-8"))
        # never longer than the maximum wait, even if the PC clock has moved
        until = min(float(saved["until"]), now + REFRESH_COOLDOWN_MAX)
        hits = max(0, min(int(saved["hits"]), 10))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return
    _REFRESH.update(until=until, hits=hits)


def refresh_cooldown_left(now=None):
    """Seconds left before the token endpoint may be asked again (0 = go ahead)."""
    now = time.time() if now is None else now
    _load_cooldown(now)
    return max(0, int(_REFRESH["until"] - now + 0.999))


def _start_refresh_cooldown(retry_after=None, now=None):
    now = time.time() if now is None else now
    _load_cooldown(now)
    _REFRESH["hits"] += 1
    wait = min(REFRESH_COOLDOWN_FIRST * 2 ** (_REFRESH["hits"] - 1), REFRESH_COOLDOWN_MAX)
    wait = max(wait, min(int(retry_after or 0), REFRESH_COOLDOWN_MAX))
    _REFRESH["until"] = now + wait
    try:
        COOLDOWN_PATH.write_text(json.dumps({"until": _REFRESH["until"], "hits": _REFRESH["hits"]}),
                                 encoding="utf-8")
    except OSError:
        pass  # the wait still holds while the app stays open
    return wait


def _clear_refresh_cooldown():
    _REFRESH.update(until=0.0, hits=0, loaded=True)
    try:
        COOLDOWN_PATH.unlink()
    except OSError:
        pass


# The usage endpoint has its own wait. After a 429 from it the app doesn't ask again for 2
# minutes, then 4, 8 and at most 15 (a longer Retry-After from the server wins, up to an
# hour). Refresh and a restart don't cut it short: the wait is saved to a file, and while
# it runs fetch_usage answers from that file without contacting Anthropic.
USAGE_COOLDOWN_FIRST = 120
USAGE_COOLDOWN_CAP = 900
USAGE_COOLDOWN_MAX = 3600
USAGE_COOLDOWN_PATH = APP_DIR / "usage_cooldown.json"
_USAGE = {"until": 0.0, "hits": 0, "loaded": False}


def _load_usage_cooldown(now):
    """Pick up a wait saved by an earlier run (read once)."""
    if _USAGE["loaded"]:
        return
    _USAGE["loaded"] = True
    try:
        saved = json.loads(USAGE_COOLDOWN_PATH.read_text(encoding="utf-8"))
        # never longer than the maximum wait, even if the PC clock has moved
        until = min(float(saved["until"]), now + USAGE_COOLDOWN_MAX)
        hits = max(0, min(int(saved["hits"]), 10))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return
    _USAGE.update(until=until, hits=hits)


def usage_cooldown_left(now=None):
    """Seconds left before the usage endpoint may be asked again (0 = go ahead)."""
    now = time.time() if now is None else now
    _load_usage_cooldown(now)
    return max(0, int(_USAGE["until"] - now + 0.999))


def _start_usage_cooldown(retry_after=None, now=None):
    now = time.time() if now is None else now
    _load_usage_cooldown(now)
    _USAGE["hits"] = min(_USAGE["hits"] + 1, 10)
    wait = min(USAGE_COOLDOWN_FIRST * 2 ** (_USAGE["hits"] - 1), USAGE_COOLDOWN_CAP)
    wait = max(wait, min(int(retry_after or 0), USAGE_COOLDOWN_MAX))
    _USAGE["until"] = now + wait
    try:
        USAGE_COOLDOWN_PATH.write_text(json.dumps({"until": _USAGE["until"], "hits": _USAGE["hits"]}),
                                       encoding="utf-8")
    except OSError:
        pass  # the wait still holds while the app stays open
    return wait


def _clear_usage_cooldown():
    had = _USAGE["until"] or _USAGE["hits"]
    _USAGE.update(until=0.0, hits=0, loaded=True)
    if had:
        try:
            USAGE_COOLDOWN_PATH.unlink()
        except OSError:
            pass


def _cooldown_error(seconds):
    mins = max(1, round(seconds / 60))
    return UsageError(
        f"Token refresh is rate limited (429), so the dashboard won't ask again for {mins} min. "
        "Opening Claude Code refreshes it right away; the checks until then just look for that. "
        "To stop the dashboard refreshing on its own, set auto_refresh_token to false in config.json.",
        "wait")


class UsageError(Exception):
    def __init__(self, msg, kind="error", retry_after=None, held=False):
        super().__init__(msg)
        self.kind = kind
        self.retry_after = retry_after
        self.held = held   # True: answered from a saved wait, nothing was sent to Anthropic


def claude_config_dirs():
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        return [Path(p.strip()) for p in env.split(",") if p.strip()]
    home = Path.home()
    return [home / ".claude", home / ".config" / "claude"]


def _creds_path():
    for d in claude_config_dirs():
        p = d / ".credentials.json"
        if p.exists():
            return p
    return claude_config_dirs()[0] / ".credentials.json"


def read_credentials():
    try:
        return json.loads(_creds_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def refresh_credentials(creds, cfg=None):
    """Refresh the OAuth token and write the rotated tokens back (opt-in)."""
    oauth = dict(creds.get("claudeAiOauth", {}))
    rt = oauth.get("refreshToken")
    if not rt:
        raise UsageError("Sign-in expired. Open Claude Code to sign in again.", "auth")
    fields = {"grant_type": "refresh_token", "refresh_token": rt, "client_id": CLIENT_ID}
    scopes = oauth.get("scopes")
    if isinstance(scopes, list) and scopes:
        fields["scope"] = " ".join(str(s) for s in scopes)  # as Claude Code sends it
    body = json.dumps(fields).encode()
    headers = {"Content-Type": "application/json", "User-Agent": TOKEN_UA}
    result = None
    last_code = None
    last_retry = None
    for url in TOKEN_URLS:
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                result = json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            latest = read_credentials()
            if latest and latest.get("claudeAiOauth", {}).get("refreshToken") != rt:
                return latest  # Claude Code refreshed it first
            last_code = e.code
            last_retry = _retry_after(e.headers)
            if e.code in (403, 404):
                continue  # wrong host or blocked request: try the next endpoint
            break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise UsageError(f"Can't reach Anthropic ({getattr(e, 'reason', e)}). Check your connection.", "net")
        except ValueError:
            raise UsageError("Unexpected reply from the token endpoint.", "format")
    if result is None:
        if last_code == 429:
            # Rate limited: stop asking for a growing while (asking again keeps it limited).
            raise _cooldown_error(_start_refresh_cooldown(last_retry))
        raise UsageError(f"Token refresh failed ({last_code}). Open Claude Code to refresh it.", "auth")
    _clear_refresh_cooldown()
    latest = read_credentials() or creds
    if latest.get("claudeAiOauth", {}).get("refreshToken") != rt:
        return latest
    # Build on the newest copy of the file, so nothing else saved in it is lost.
    oauth = dict(latest.get("claudeAiOauth", {}))
    now_ms = time.time() * 1000
    oauth["accessToken"] = result["access_token"]
    if result.get("refresh_token"):
        oauth["refreshToken"] = result["refresh_token"]
    oauth["expiresAt"] = int(now_ms + int(result.get("expires_in", 3600)) * 1000)
    if result.get("refresh_token_expires_in"):
        oauth["refreshTokenExpiresAt"] = int(now_ms + int(result["refresh_token_expires_in"]) * 1000)
    updated = dict(latest)
    updated["claudeAiOauth"] = oauth
    _write_private(_creds_path(), json.dumps(updated))
    return updated


def _write_private(path, text):
    """Replace a file through a temporary one that only this user can read (0600 on macOS
    and Linux; on Windows the file keeps the folder's per-user permissions)."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name != "nt":
        os.chmod(tmp, 0o600)   # a leftover .tmp from an older run may have had wider rights
    os.replace(tmp, path)


# ---- user agent: follow the installed Claude Code version ----

_VERSION_RE = re.compile(r"(?<![\d.])(\d+\.\d+\.\d+)(?![\d])")
_UA_CACHE = {"ua": None, "at": 0.0}
UA_RECHECK_SECONDS = 6 * 3600


def parse_claude_version(text):
    """'2.1.88 (Claude Code)' -> '2.1.88'; None if there's no version in the text."""
    m = _VERSION_RE.search(text or "")
    return m.group(1) if m else None


def detect_claude_version():
    """Ask the installed `claude` for its version. None if it can't be found or run."""
    candidates = [shutil.which(n) for n in ("claude", "claude.cmd", "claude.exe")]
    # The native installer puts claude here and may not have added it to PATH yet.
    local = Path.home() / ".local" / "bin" / ("claude.exe" if sys.platform.startswith("win") else "claude")
    if local.is_file():
        candidates.append(str(local))
    for exe in candidates:
        if not exe:
            continue
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW: no console flash
        try:
            out = subprocess.run([exe, "--version"], capture_output=True, text=True,
                                 timeout=8, **kw)
        except (OSError, subprocess.SubprocessError):
            continue
        v = parse_claude_version(out.stdout)
        if v:
            return v
    return None


def resolve_user_agent(cfg, detect=detect_claude_version, now=None):
    """The User-Agent for the usage request. "auto" (or the old shipped default) names this
    app; "claude-code" follows the installed Claude Code version; anything else is sent as written."""
    ua = str(cfg.get("user_agent") or "auto").strip()
    if ua.lower() == "auto" or ua == OLD_DEFAULT_UA:
        return APP_UA
    if ua.lower() != "claude-code":
        return ua
    now = time.time() if now is None else now
    if _UA_CACHE["ua"] is None or now - _UA_CACHE["at"] > UA_RECHECK_SECONDS:
        v = detect()
        _UA_CACHE["ua"] = f"claude-code/{v}" if v else FALLBACK_UA
        _UA_CACHE["at"] = now
    return _UA_CACHE["ua"]


def _retry_after(headers):
    try:
        raw = headers.get("Retry-After") if headers else None
        return int(float(raw)) if raw else None
    except (TypeError, ValueError):
        return None


def fetch_usage(cfg):
    left = usage_cooldown_left()
    if left > 0:
        raise UsageError("Rate limited by the usage endpoint.", "rate", retry_after=left, held=True)
    creds = read_credentials()
    if not creds:
        raise UsageError("No Claude Code sign-in found. Run Claude Code once and sign in.", "auth")
    oauth = creds.get("claudeAiOauth", {})
    token = oauth.get("accessToken")
    if not token:
        raise UsageError("No access token in Claude Code's credentials.", "auth")
    if time.time() * 1000 <= oauth.get("expiresAt", 0) - 60_000:
        _clear_refresh_cooldown()   # signed in again (Claude Code refreshed it)
    else:
        if cfg.get("auto_refresh_token"):
            left = refresh_cooldown_left()
            if left > 0:
                raise _cooldown_error(left)
            creds = refresh_credentials(creds, cfg)
            token = creds["claudeAiOauth"]["accessToken"]
        else:
            raise UsageError(
                "Sign-in expired. Open Claude Code once to refresh it, or set "
                "auto_refresh_token to true in config.json.", "auth")
    req = urllib.request.Request(USAGE_URL, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": resolve_user_agent(cfg),
        "anthropic-beta": "oauth-2025-04-20",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
        _clear_usage_cooldown()
        return data
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise UsageError("Sign-in rejected (401). Open Claude Code to refresh it.", "auth")
        if e.code == 429:
            wait = _start_usage_cooldown(_retry_after(e.headers))
            raise UsageError("Rate limited by the usage endpoint.", "rate", retry_after=wait)
        if e.code == 403:
            raise UsageError("The usage endpoint refused the request (403). See \"If the usage "
                             "endpoint refuses the dashboard\" in the README.", "http")
        raise UsageError(f"Usage endpoint returned HTTP {e.code}.", "http")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UsageError(f"Can't reach Anthropic ({getattr(e, 'reason', e)}). Check your connection.", "net")
    except ValueError:
        raise UsageError("Unexpected reply from the usage endpoint.", "format")
