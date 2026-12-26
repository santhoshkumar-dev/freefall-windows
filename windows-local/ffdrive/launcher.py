"""Validated app and website launching for Drive, Background and the command router.

Only two kinds of target are ever launched:
  * apps from a fixed catalogue (executable names resolved by Windows' App Paths)
    or from the Start menu's registered AppIDs (Get-StartApps), minus shells and
    security tools; and
  * https:// URLs (http:// is upgraded only for known sites; mailto: drafts only).
Nothing the model writes is ever run as a command line.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote, quote_plus, urlsplit

from . import winutil as wu

# name -> (executable to launch, process image that owns its windows)
APPS: dict[str, tuple[str, str]] = {
    "edge": ("msedge.exe", "msedge.exe"),
    "microsoft edge": ("msedge.exe", "msedge.exe"),
    "browser": ("msedge.exe", "msedge.exe"),
    "chrome": ("chrome.exe", "chrome.exe"),
    "google chrome": ("chrome.exe", "chrome.exe"),
    "firefox": ("firefox.exe", "firefox.exe"),
    "notepad": ("notepad.exe", "notepad.exe"),
    "calculator": ("calc.exe", "calculatorapp.exe"),
    "calc": ("calc.exe", "calculatorapp.exe"),
    "file manager": ("explorer.exe", "explorer.exe"),
    "file explorer": ("explorer.exe", "explorer.exe"),
    "explorer": ("explorer.exe", "explorer.exe"),
    "files": ("explorer.exe", "explorer.exe"),
    "paint": ("mspaint.exe", "mspaint.exe"),
    "wordpad": ("write.exe", "wordpad.exe"),
    "snipping tool": ("snippingtool.exe", "snippingtool.exe"),
    "word": ("winword.exe", "winword.exe"),
    "excel": ("excel.exe", "excel.exe"),
    "powerpoint": ("powerpnt.exe", "powerpnt.exe"),
    "outlook": ("olk.exe", "olk.exe"),
    "vlc": ("vlc.exe", "vlc.exe"),
    "spotify": ("spotify.exe", "spotify.exe"),
    "vs code": ("code.exe", "code.exe"),
    "vscode": ("code.exe", "code.exe"),
    "visual studio code": ("code.exe", "code.exe"),
}
BROWSER_EXES = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"}

# Well-known web destinations (always https).
SITES: dict[str, tuple[str, tuple[str, ...]]] = {
    # name: (url, title keywords that prove it loaded)
    "gmail": ("https://mail.google.com/", ("gmail", "sign in", "google accounts", "inbox")),
    "google mail": ("https://mail.google.com/", ("gmail", "sign in", "google accounts", "inbox")),
    "youtube music": ("https://music.youtube.com/", ("youtube music",)),
    "yt music": ("https://music.youtube.com/", ("youtube music",)),
    "ytmusic": ("https://music.youtube.com/", ("youtube music",)),
    "youtube music website": ("https://music.youtube.com/", ("youtube music",)),
    "yt": ("https://www.youtube.com/", ("youtube",)),
    "youtube": ("https://www.youtube.com/", ("youtube",)),
    "google": ("https://www.google.com/", ("google",)),
    "google drive": ("https://drive.google.com/", ("drive", "sign in")),
    "google calendar": ("https://calendar.google.com/", ("calendar", "sign in")),
    "google maps": ("https://www.google.com/maps", ("maps",)),
    "maps": ("https://www.google.com/maps", ("maps",)),
    "outlook web": ("https://outlook.live.com/", ("outlook", "sign in")),
    "github": ("https://github.com/", ("github",)),
    "wikipedia": ("https://www.wikipedia.org/", ("wikipedia",)),
    "bing": ("https://www.bing.com/", ("bing",)),
    "chatgpt": ("https://chatgpt.com/", ("chatgpt",)),
    "reddit": ("https://www.reddit.com/", ("reddit",)),
    "netflix": ("https://www.netflix.com/", ("netflix",)),
    "amazon": ("https://www.amazon.com/", ("amazon",)),
    "whatsapp": ("https://web.whatsapp.com/", ("whatsapp",)),
    "whatsapp web": ("https://web.whatsapp.com/", ("whatsapp",)),
}
SEARCH = {
    "google": "https://www.google.com/search?q={}",
    "youtube": "https://www.youtube.com/results?search_query={}",
    "youtube music": "https://music.youtube.com/search?q={}",
    "spotify": "https://open.spotify.com/search/{path}",
    "soundcloud": "https://soundcloud.com/search?q={}",
    "apple music": "https://music.apple.com/search?term={}",
    "bing": "https://www.bing.com/search?q={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
}

DENY_APPS = re.compile(
    r"(powershell|command prompt|\bcmd\b|terminal|wsl|bash|registry|regedit|group policy|gpedit|"
    r"task scheduler|services|computer management|disk management|diskpart|credential|password|"
    r"bitlocker|uac|user account|defender|firewall|security|recovery|reset this pc|format)",
    re.I,
)

_START_CACHE = Path(os.environ.get("LOCALAPPDATA", ".")) / "FreefallLocal" / "start-apps.json"
_start_apps: dict[str, str] | None = None


def start_apps(refresh: bool = False) -> dict[str, str]:
    """Start-menu apps: lower-case name -> AppID (cached for a day)."""
    global _start_apps
    if _start_apps is not None and not refresh:
        return _start_apps
    data = None
    try:
        if not refresh and _START_CACHE.exists() and time.time() - _START_CACHE.stat().st_mtime < 86400:
            data = json.loads(_START_CACHE.read_text("utf-8"))
    except Exception:
        data = None
    if data is None:
        try:
            out = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            rows = json.loads(out.stdout or "[]")
            data = {r["Name"].strip().lower(): r["AppID"] for r in rows if r.get("Name") and r.get("AppID")}
            _START_CACHE.parent.mkdir(parents=True, exist_ok=True)
            _START_CACHE.write_text(json.dumps(data), "utf-8")
        except Exception:
            data = {}
    _start_apps = {k: v for k, v in data.items() if not DENY_APPS.search(k)}
    _closed_apps.update((k, v) for k, v in data.items() if DENY_APPS.search(k))
    return _start_apps


def known_apps() -> dict[str, str]:
    """The same as far as it is known already. Asking Windows takes seconds, and the first time nobody waits for that."""
    if _start_apps is None and not _asked:
        _asked.append(1)
        threading.Thread(target=start_apps, daemon=True).start()
    return _start_apps or {}


_asked: list[int] = []

# Programs that are opened only after a yes: a command line, the registry, what guards the safety of the PC.
_closed_apps: dict[str, str] = {}
_allowed: set[str] = set()


def closed_app(name: str) -> str:
    """What such a program is called in the Start menu, "" when there is none like that."""
    n = normalize(name)
    start_apps()
    n = {"cmd": "command prompt", "command line": "command prompt", "power shell": "powershell"}.get(n, n)
    return (
        n
        if n in _closed_apps
        else min((k for k in _closed_apps if len(n) > 2 and re.search(rf"\b{re.escape(n)}\b", k)), key=len, default="")
    )


def allow(name: str) -> None:
    """The user has said yes to it. That lasts until Freefall is closed."""
    if found := closed_app(name):
        _allowed.add(found)


def allowed(name: str) -> bool:
    return closed_app(name) in _allowed


def normalize(name: str) -> str:
    name = name.strip().strip("\"'").lower()
    name = re.sub(r"^(the|my|a|an)\s+", "", name)
    name = re.sub(r"\s+(app|application|program|website|web ?site|site|page)$", "", name)
    return re.sub(r"\s+", " ", name).strip(" .!")


URL_ALIASES = {"www.youtube.com/music": "music.youtube.com", "youtube.com/music": "music.youtube.com"}


def _known_site(raw: str) -> tuple[str, tuple[str, ...]] | None:
    """A URL that is just a catalogued site's home page -> that site (so its title check applies)."""
    m = re.fullmatch(r"(?:https?://)?([a-z0-9.-]+\.[a-z]{2,24})(/[a-z0-9/_-]*)?/?", raw.strip(), re.I)
    if not m:
        return None
    where = m.group(1).lower() + (m.group(2) or "").rstrip("/").lower()
    where = URL_ALIASES.get(where, where)
    for url, kw in SITES.values():
        home = url.split("://", 1)[1].rstrip("/").lower()
        if where == home or "www." + where == home or where == "www." + home:
            return url, kw
    return None


def resolve_url(text: str) -> tuple[str, tuple[str, ...]] | None:
    """A site name, a bare domain or an https URL -> (https url, title keywords)."""
    t = normalize(text)
    if t in SITES:
        return SITES[t]
    raw = text.strip().strip("\"'")
    known = _known_site(raw)
    if known:
        return known
    if re.match(r"^https://", raw, re.I):
        return (raw, ()) if valid_https(raw) else None
    if re.match(r"^http://", raw, re.I):
        up = "https://" + raw[7:]
        return (up, ()) if valid_https(up) else None
    if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}(?:/[^\s\"<>\\]*)?", raw, re.I):
        url = "https://" + raw
        return (url, ()) if valid_https(url) else None
    return None


def valid_https(url: str) -> bool:
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        return False
    if re.search(r'[\s"<>\\^`{|}]', url) or not url.isprintable() or len(url) > 2000:
        return False
    host = u.hostname
    # Never navigate to local/intranet hosts: the assistant must not reach local services.
    if host in ("localhost",) or host.endswith(".local") or re.fullmatch(r"[\d.]+|\[[0-9a-f:]+\]", host):
        return False
    return True


SEARCH_ALIASES = {"yt music": "youtube music", "ytmusic": "youtube music", "yt": "youtube"}


def search_url(engine: str, query: str) -> str | None:
    e = normalize(engine)
    fmt = SEARCH.get(SEARCH_ALIASES.get(e, e))
    return fmt.format(quote_plus(query.strip()), path=quote(query.strip(), safe="")) if fmt and query.strip() else None


# Store/MSIX apps whose process is known: lets "open" switch to an already-running window.
APPID_OWNERS = {"claude": "claude.exe"}

APP_ALIASES = {
    # Claude Code lives in the Claude desktop app's Code tab on this PC (the CLI is not installed).
    "claude code": "claude",
    "claude desktop": "claude",
    "claude app": "claude",
    "the claude app": "claude",
}


def resolve_app(name: str) -> tuple[str, str, str] | None:
    """-> (kind, launch target, owning exe) with kind "exe" or "appid"; None if not allowed/unknown."""
    n = normalize(name)
    if n and (closed := closed_app(name) if DENY_APPS.search(n) or n in ("cmd", "power shell") else "") in _allowed:
        return "appid", _closed_apps[closed], ""
    if not n or DENY_APPS.search(n):
        return None
    n = APP_ALIASES.get(n, n)
    if n.endswith(" app") and n[:-4] and n not in APPS and n not in start_apps():
        n = APP_ALIASES.get(n[:-4], n[:-4])
    if n in APPS:
        exe, owner = APPS[n]
        return "exe", exe, owner
    apps = start_apps()
    if n in apps:
        return "appid", apps[n], APPID_OWNERS.get(n, "")
    return None


def windows_called(name: str) -> list:
    """The open windows of an app that is only known from the Start menu. Nobody has listed its program, but the program or the window is
    called like the app."""

    def plain(text):
        return re.sub(r"[^a-z0-9]", "", text.casefold())

    want = plain(name)

    def fits(w):
        if w.exe in BROWSER_EXES:
            return False  # a page may be called like anything
        end = re.split(r"\s+[-–—|]\s+", w.title)[-1]
        made = plain(wu.product(w.pid))
        return (
            bool(made)
            and (made == want or len(made) > 4 and (made.startswith(want) or want.startswith(made)))
            or plain(w.exe.removesuffix(".exe")).startswith(want)
            or plain(w.title) == want
            or plain(end) == want
        )

    return [w for w in wu.top_windows() if len(want) > 2 and w.title and fits(w)]


def launch_app(name: str) -> tuple[bool, str, str]:
    """Launch (or bring forward) an allowed app. -> (ok, message, owning exe or "")."""
    r = resolve_app(name)
    if r is None:
        return False, f'"{name}" is not an allowed app name (shells and security tools are never opened)', ""
    kind, target, owner = r
    if not owner and (wins := windows_called(normalize(name))):
        w = wu.last_used(wins)
        ok = wu.focus(w.hwnd)
        return (
            ok,
            (f"switched to {normalize(name)}" if ok else f"{normalize(name)} is open but would not come forward"),
            owner,
        )
    if owner:
        wins = wu.windows_of(owner)
        if owner == "explorer.exe":
            wins = [w for w in wins if w.cls in ("CabinetWClass", "ExploreWClass")]
        if wins:
            w = wu.last_used(wins)
            ok = wu.focus(w.hwnd)
            return ok, (f"switched to {w.app}" if ok else f"{w.app} is open but would not come forward"), owner
    if kind == "exe":
        ok = wu.shell_open(target)
    else:
        ok = wu.shell_open("explorer.exe", f"shell:AppsFolder\\{target}")
    return ok, (f"launched {normalize(name)}" if ok else f"Windows could not start {normalize(name)}"), owner


def wait_window(owner: str, *, timeout: float = 8.0, exclude: set[int] | None = None, title_has=None):
    """Wait for a top-level window of `owner` (optionally a new one, or one whose title matches)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for w in wu.windows_of(owner):
            if owner == "explorer.exe" and w.cls not in ("CabinetWClass", "ExploreWClass"):
                continue
            if wu.protected_reason(w):
                continue
            if exclude and w.hwnd in exclude:
                continue
            if title_has and not title_has(w.title):
                continue
            return w
        time.sleep(0.15)
    return None
