"""Application-independent desktop control for Freefall on Windows.

One layer for every app instead of per-app commands:

* find windows by a spoken name ("chat gpt", "the edge browser", a misheard
  "strategy PT") or by reference ("this app", "the current window", "it",
  "that window", "the previous app");
* act on them through Windows itself: ShowWindow, WM_CLOSE, SetWindowPos,
  UI Automation scrolling, and the browser's own tab shortcuts;
* verify every result from window state (IsIconic, IsZoomed, IsWindow, the
  monitor a window is on, the browser's tab strip, the scroll position), never
  from an input API's return value.

No screenshots or model calls are needed for any of this. The same functions
serve the deterministic router (`parse` + `execute`) and the planner, which
reaches them through `open "minimize ChatGPT"` style lines (`planner_action`).
"""

from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from . import launcher as L
from . import winutil as wu

ROOT = Path(__file__).resolve().parent.parent
user32 = wu.user32

SKIP_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "XamlExplorerHostIslandWindow",
}
OWN_EXES = {"python.exe", "pythonw.exe", "freefall.exe"}  # a document may be called "Freefall ideas"
SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE = 6, 3, 9
WM_CLOSE = 0x0010
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
VK_CONTROL, VK_SHIFT, VK_MENU = 0x11, 0x10, 0x12
VK_PRIOR, VK_NEXT, VK_LEFT, VK_RIGHT = 0x21, 0x22, 0x25, 0x27

# Spoken names of common executables. Naming only: the actions below are the same for every app.
EXE_NAMES: dict[str, tuple[str, ...]] = {
    "msedge.exe": ("microsoft edge", "edge", "browser"),
    "chrome.exe": ("google chrome", "chrome", "browser"),
    "firefox.exe": ("firefox", "browser"),
    "brave.exe": ("brave", "browser"),
    "opera.exe": ("opera", "browser"),
    "chatgpt.exe": ("chatgpt", "chat gpt"),
    "claude.exe": ("claude", "claude code", "claude desktop"),
    "explorer.exe": ("file explorer", "explorer", "files", "folder"),
    "notepad.exe": ("notepad",),
    "calculatorapp.exe": ("calculator", "calc"),
    "code.exe": ("visual studio code", "vs code", "vscode"),
    "winword.exe": ("word", "microsoft word"),
    "excel.exe": ("excel", "microsoft excel"),
    "powerpnt.exe": ("powerpoint",),
    "olk.exe": ("outlook",),
    "outlook.exe": ("outlook",),
    "spotify.exe": ("spotify",),
    "discord.exe": ("discord",),
    "slack.exe": ("slack",),
    "ms-teams.exe": ("teams", "microsoft teams"),
    "whatsapp.exe": ("whatsapp",),
    "telegram.exe": ("telegram",),
    "vlc.exe": ("vlc", "media player"),
    "mspaint.exe": ("paint",),
    "steam.exe": ("steam",),
    "obs64.exe": ("obs", "obs studio"),
    "systemsettings.exe": ("settings",),
    "windowsterminal.exe": ("terminal", "windows terminal"),
    "snippingtool.exe": ("snipping tool",),
    "photos.exe": ("photos",),
    "wordpad.exe": ("wordpad",),
    "acrobat.exe": ("acrobat", "pdf"),
}
# What a browser asks before a page is left that is not saved, and the button that leaves it
_LEAVE = re.compile(r"leave|verlassen|quitter|salir|abandonar|sair|reload|changes", re.I)
_LEAVES = re.compile(r"(?:leave|verlassen|quitter|salir|abandonar|sair)\b", re.I)
GENERIC = {"browser", "folder", "files", "media player", "pdf", "settings", "code"}
FILLER = {
    "the",
    "this",
    "that",
    "these",
    "my",
    "current",
    "active",
    "app",
    "application",
    "window",
    "windows",
    "program",
    "one",
    "thing",
    "please",
    "screen",
    "a",
    "an",
    "of",
    "in",
    "on",
    "it",
    "here",
    "front",
}
CURRENT_WORDS = re.compile(r"\b(this|current|active|here|front|focused)\b")
LAST_WORDS = re.compile(r"^(it|that|that one|that window|that app|the same one|same window|same app)$")
PREVIOUS_WORDS = re.compile(r"\b(previous|prior|last used|other|before|earlier|back)\b")


# ----------------------------------------------------------------------------- desktop model
def app_windows(ui_pid: int = 0) -> list[wu.Window]:
    """Real application windows, the one that is used first, then in Z order. Minimised ones included; never ours."""
    found = [
        w
        for w in wu.top_windows()
        if w.cls not in SKIP_CLASSES
        and (not ui_pid or w.pid != ui_pid)
        and w.exe
        and not (w.exe in OWN_EXES and w.title.lower().startswith("freefall"))
    ]
    if len(found) > 1:  # a video that always stays on top is not in use
        front = user32.GetForegroundWindow()
        owner = front and user32.GetAncestor(front, 3)  # a dialog belongs to its window
        found.sort(
            key=lambda w: (
                2
                if wu.is_float(w) and (w.hwnd not in (front, owner) or wu.bare_frame(w))
                else w.hwnd not in (front, owner)
            )
        )
    return found


def under_small(ui_pid: int = 0) -> None:
    """A film in its own little window has the keyboard, because somebody has pressed something in it. They work in the large one below, so that
    one gets the keyboard back."""
    front = wu.foreground()
    if front and front.pid != ui_pid and wu.is_float(front) and wu.bare_frame(front):
        if large := next(
            (
                w
                for w in app_windows(ui_pid)
                if w.hwnd != front.hwnd and not user32.IsIconic(w.hwnd) and not wu.is_float(w)
            ),
            None,
        ):
            wu.focus(large.hwnd, timeout=0.6)


def display_name(w: wu.Window) -> str:
    names = names_of(w)
    if w.exe in EXE_NAMES:
        return EXE_NAMES[w.exe][0].title().replace("Chatgpt", "ChatGPT").replace("Vs ", "VS ")
    if w.exe != "applicationframehost.exe" and (made := wu.product(w.pid)):
        return (
            made
            if made != made.lower()
            else next((part for part in _title_parts(w.title) if part.lower() == made), made.title())
        )
    tail = _title_parts(w.title)
    return tail[-1] if tail else (names[0].title() if names else w.app)


def _title_parts(title: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s+[-–—|]\s+", title or "") if p.strip()]


CLOSING = re.compile(r"\b(?:close|quit|exit|shut|kill|terminate|dismiss|get rid of)\b", re.I)
WHOLE = re.compile(
    r"\b(?:windows?|browsers?|apps?|applications?|programs?|everything|all|quit|exit|kill|terminate)\b", re.I
)
SHUTS_ONE = re.compile(r"(?:close|schließen|fermer|cerrar|chiudi|fechar)\b", re.I)  # the little button on a tab


def whole(words: str, w: wu.Window) -> bool:
    """Whether somebody who wants something closed means the window with everything in it. “Close this” means what is in front in it:
    one page of a browser, and not the other twenty."""
    names = {w.app.lower(), *EXE_NAMES.get(w.exe, ()), *(n for n, (_, owner) in L.APPS.items() if owner == w.exe)}
    said = [
        part
        for part in re.split(r"[.,;\n]|\b(?:and|then|but)\b", words)
        if CLOSING.search(part) and not re.search(r"\b(?:don.?t|do not|never|not|without)\b", part, re.I)
    ]
    return any(
        WHOLE.search(part) or any(re.search(rf"\b{re.escape(n)}\b", part, re.I) for n in names if len(n) > 2)
        for part in said
    )


def names_of(w: wu.Window) -> list[str]:
    """Every name a person might use for this window: app names, exe stem, title segments."""
    names = list(EXE_NAMES.get(w.exe, ()))
    names += [n for n, (_, owner) in L.APPS.items() if owner == w.exe and n not in names]
    stem = w.app.lower()
    if stem not in ("applicationframehost", "explorer") and stem not in names:
        names.append(stem)
    if made := wu.product(w.pid):
        names.append(made)
    parts = _title_parts(w.title)
    if parts:
        names.append(parts[-1].lower())  # usually the app ("... - Notepad", "ChatGPT")
        if w.exe not in L.BROWSER_EXES:
            names.append(parts[0].lower())  # the document or page
    return [n for n in dict.fromkeys(_norm(n) for n in names) if n]


def page_names(w: wu.Window) -> list[str]:
    """For a browser: the active page's title segments ("Gmail", "YouTube")."""
    parts = _title_parts(re.sub(r"\s+and \d+ more pages?.*$", "", w.title, flags=re.I))
    if parts and parts[-1].lower().startswith(("microsoft", "google chrome", "mozilla", "personal")):
        parts = parts[:-1]
    return [_norm(p) for p in parts if _norm(p)]


def _norm(s: str) -> str:
    s = (s or "").lower().replace("&", " and ").replace("\u200b", "")
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


def _skeleton(s: str) -> str:
    s = re.sub(r"[^a-z0-9]", "", s)
    return s[:1] + re.sub(r"[aeiouy]", "", s[1:])


def similarity(phrase: str, name: str) -> float:
    """0..1 for a spoken phrase against one name. Tolerates spacing ("chat gpt"), filler words
    and mishearing ("strategy pt") through letter and consonant-skeleton similarity."""
    p, n = _norm(phrase), _norm(name)
    if not p or not n:
        return 0.0
    if p == n:
        return 1.0
    pc, nc = p.replace(" ", ""), n.replace(" ", "")
    if pc == nc:
        return 0.97
    pt = p.split()
    if all(t in pt for t in n.split()):
        return 0.92 if len(nc) >= 3 else 0.6
    if len(pc) >= 3 and re.search(r"\b" + re.escape(p) + r"\b", n):
        return 0.85
    r1 = SequenceMatcher(None, pc, nc).ratio()
    r2 = SequenceMatcher(None, _skeleton(pc), _skeleton(nc)).ratio()
    return round(0.6 * r1 + 0.4 * r2, 3)


def _content(phrase: str) -> str:
    words = [w for w in _norm(phrase).split() if w not in FILLER]
    return " ".join(words)


@dataclass
class Resolution:
    win: wu.Window | None
    how: str = ""  # "current" | "last" | "previous" | "named" | "page"
    score: float = 0.0
    ask: str = ""  # a question when the name is uncertain
    choices: list[str] = field(default_factory=list)
    why: str = ""


class Desktop:
    """The windows on screen, as seen from the request: which one is "this", which "the previous"."""

    def __init__(self, ui_pid: int = 0, focus_hwnd: int = 0):
        self.ui_pid = ui_pid
        self.focus_hwnd = focus_hwnd
        self.last_hwnd = 0

    def windows(self) -> list[wu.Window]:
        return app_windows(self.ui_pid)

    def current(self) -> wu.Window | None:
        fg = wu.foreground()
        wins = self.windows()
        if fg and any(w.hwnd == fg.hwnd for w in wins) and not (wu.is_float(fg) and wu.bare_frame(fg)):
            return fg
        if self.focus_hwnd and user32.IsWindow(self.focus_hwnd):
            w = wu.info(self.focus_hwnd)
            if w and any(x.hwnd == w.hwnd for x in wins):
                return w
        return next((w for w in wins if not user32.IsIconic(w.hwnd)), None)

    def previous(self, other_app: bool = True) -> wu.Window | None:
        cur = self.current()
        for w in self.windows():
            if cur and (w.hwnd == cur.hwnd or (other_app and w.exe == cur.exe)):
                continue
            return w
        return None

    def last(self) -> wu.Window | None:
        if self.last_hwnd and user32.IsWindow(self.last_hwnd):
            w = wu.info(self.last_hwnd)
            if w and w.pid != self.ui_pid:
                return w
        return None

    def remember(self, w: wu.Window | None) -> None:
        if w:
            self.last_hwnd = w.hwnd

    def resolve(self, phrase: str, *, want: str = "any", strict: bool = False) -> Resolution:
        """Find the window a phrase means. `want` "browser" limits it to browsers. `strict` (closing)
        asks rather than guesses on a fuzzy name."""
        raw = _norm(phrase)
        content = _content(phrase)
        wins = self.windows()
        if want == "browser":
            wins = [w for w in wins if w.exe in L.BROWSER_EXES]
        cur = self.current()
        if want == "browser" and cur and cur.exe not in L.BROWSER_EXES:
            cur = next(iter(wins), None)
        if not wins:
            return Resolution(None, why="no matching window is open" if want == "browser" else "no app window is open")
        if LAST_WORDS.match(raw) or (raw in ("it", "that") and not content):
            w = self.last()
            if (
                w
                and (want != "browser" or w.exe in L.BROWSER_EXES)
                and (self.last_hwnd or user32.IsIconic(w.hwnd) or (cur and w.hwnd == cur.hwnd))
            ):
                return Resolution(w, "last", 1.0)
            return Resolution(cur, "current", 1.0) if cur else Resolution(None, why="nothing is in front")
        if (
            PREVIOUS_WORDS.search(raw)
            and not content.replace("previous", "")
            .replace("other", "")
            .replace("last", "")
            .replace("used", "")
            .replace("before", "")
            .replace("back", "")
            .strip()
        ):
            w = self.previous(other_app="window" not in raw)
            return Resolution(w, "previous", 1.0) if w else Resolution(None, why="there is no other window")
        if not content:
            return Resolution(cur, "current", 1.0) if cur else Resolution(None, why="nothing is in front")
        scored: list[tuple[float, wu.Window, str]] = []
        for w in wins:
            best, how = 0.0, "named"
            for n in names_of(w):
                best = max(best, similarity(content, n) * (0.85 if n in GENERIC else 1.0))
            if w.exe in L.BROWSER_EXES:
                for n in page_names(w):
                    s = similarity(content, n)
                    if s > best:
                        best, how = s, "page"
            scored.append((best, w, how))
        scored.sort(key=lambda t: (-t[0], 0 if cur and t[1].hwnd == cur.hwnd else 1))
        top, w, how = scored[0]
        if len(scored) > 1 and top >= 0.55 and top - scored[1][0] < 0.05 and not CURRENT_WORDS.search(raw):
            same = [x for x in wins if any(x is y and top - s < 0.05 for s, y, _ in scored)]
            # Several windows of one app: the last used one is meant. Closing the wrong one loses work, so ask.
            if (strict and not (cur and any(x.hwnd == cur.hwnd for x in same))) or len({x.exe for x in same}) > 1:
                return Resolution(None, ask="Which window do you mean? Please give a distinctive title.")
            return Resolution(wu.last_used(same), how, max(top, 0.85))
        rival = next((s for s, x, _ in scored[1:] if x.exe != w.exe), 0.0)
        deictic = bool(CURRENT_WORDS.search(raw))
        if deictic and cur:
            cur_score = next((s for s, x, _ in scored if x.hwnd == cur.hwnd), 0.0)
            if cur_score >= 0.4 and cur_score >= top - 0.1:
                return Resolution(cur, "current", cur_score)
        need = 0.75 if strict else 0.55
        if top >= 0.97 or (top >= 0.85 and top - rival >= 0.05) or (top >= need and top - rival >= 0.15):
            return Resolution(w, how, top)
        if deictic and cur and top < 0.4:
            # "this <something unrecognisable>": the window in front is what the user is looking at.
            return Resolution(cur, "current", 0.4)
        choices = [display_name(x) for s, x, _ in scored[:3] if s >= 0.35]
        if top >= 0.45:
            return Resolution(
                None,
                score=top,
                ask=f'Do you mean "{display_name(w)}"? You can also name another window.',
                choices=choices,
            )
        names = ", ".join(dict.fromkeys(display_name(x) for x in wins[:6]))
        return Resolution(None, score=top, ask=f"Which window do you mean? Open now: {names}.", choices=choices)


# ----------------------------------------------------------------------------- monitors
class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


_MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)


def monitors() -> list[dict]:
    """Every monitor, left to right: handle, full rect, work area (physical px), primary flag."""
    out: list[dict] = []

    def cb(hmon, _hdc, _rect, _data):
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r, wk = mi.rcMonitor, mi.rcWork
            out.append(
                {
                    "h": int(hmon or 0),
                    "rect": (r.left, r.top, r.right, r.bottom),
                    "work": (wk.left, wk.top, wk.right, wk.bottom),
                    "primary": bool(mi.dwFlags & 1),
                }
            )
        return True

    user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(cb), 0)
    out.sort(key=lambda m: (m["rect"][0], m["rect"][1]))
    return out


def monitor_of(hwnd: int) -> int:
    return int(user32.MonitorFromWindow(hwnd, 2) or 0)


# ----------------------------------------------------------------------------- input helpers
def combo(*vks: int) -> None:
    """Press keys down in order and release in reverse (tagged as ours for the takeover hook)."""
    items = []
    for code, up in [(v, False) for v in vks] + [(v, True) for v in reversed(vks)]:
        i = wu._INPUT()
        i.type = wu.INPUT_KEYBOARD
        i.ki = wu._KI(code, user32.MapVirtualKeyW(code, 0) & 0xFF, wu.KEYEVENTF_KEYUP if up else 0, 0, wu.OUR_TAG)
        items.append(i)
    wu._send(items)


def wheel(notches: int, sideways: bool = False) -> None:
    """Mouse wheel at the cursor; positive scrolls down, or to the right."""
    i = wu._INPUT()
    i.type = wu.INPUT_MOUSE
    i.mi = wu._MI(
        0,
        0,
        ctypes.c_uint32((120 if sideways else -120) * notches).value,
        0x1000 if sideways else 0x0800,
        0,
        wu.OUR_TAG,
    )  # MOUSEEVENTF_HWHEEL, _WHEEL
    wu._send([i])


def _wait(cond, timeout: float, step: float = 0.05) -> bool:
    end = time.monotonic() + timeout
    while True:
        if cond():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(step)


def _grab(rect) -> object | None:
    """A small grey thumbnail of a screen rectangle, for a cheap "did it move" check (no model)."""
    try:
        import mss
        from PIL import Image

        l, t, r, b = rect
        if r - l < 20 or b - t < 20:
            return None
        with mss.MSS() as sct:
            g = sct.grab({"left": l, "top": t, "width": r - l, "height": b - t})
        return Image.frombytes("RGB", g.size, g.rgb).convert("L").resize((160, 100))
    except Exception:
        return None


# ----------------------------------------------------------------------------- UI Automation scrolling
def _vt(ptr, index):
    from .a11y import _vt as vt

    return vt(ptr, index)


def _addref(ptr) -> None:
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(_vt(ptr, 1))(ptr)


LAZY_TREES = ("msedge.exe", "chrome.exe", "brave.exe", "firefox.exe")


def _uia_scroll(win: wu.Window, direction: str, amount: str, guard=lambda: None) -> tuple[bool | None, str]:
    """Browsers build the page's accessibility tree only after the first query, so the
    first walk can see the toolbar and no page. Ask again before giving up on it."""
    end = time.monotonic() + (1.5 if win.exe in LAZY_TREES else 0)
    while True:
        got, msg = _uia_scroll_once(win, direction, amount, guard)
        if msg != "no scrollable area" or time.monotonic() >= end:
            return got, msg
        guard()
        time.sleep(0.1)


def _uia_scroll_once(win: wu.Window, direction: str, amount: str, guard=lambda: None) -> tuple[bool | None, str]:
    """Scroll the window's main scrollable area through ScrollPattern and read the position back.
    None = no usable scrollable element (the caller falls back to the wheel)."""
    from . import uia

    found: list[tuple[int, bool, int]] = []  # (area, is document, element pointer with our reference)
    pids = {win.pid}
    if win.exe == "applicationframehost.exe" and (
        inner := wu.info(user32.FindWindowExW(win.hwnd, 0, "Windows.UI.Core.CoreWindow", None))
    ):
        pids.add(inner.pid)  # Settings and its like: the frame belongs to one program, and what is in it to another
    try:
        with uia.session(win.hwnd) as (root, walker, _engine):
            deadline = time.monotonic() + 1.2
            count = 0

            def walk(el, depth):
                nonlocal count
                count += 1
                if count > 1500 or depth > 40 or time.monotonic() > deadline:
                    return
                if uia.prop(el, 30002) not in pids or uia.prop(el, 30022):  # other process / offscreen
                    return
                if uia.prop(el, 30019) is not False:  # password: skip its subtree
                    return
                kind = uia.prop(el, 30003)
                if uia.prop(el, 30034) is True and uia.prop(el, 30058) is True:
                    rect = uia.prop(el, 30001)
                    if rect and min(rect[2:]) > 40:
                        _addref(el)
                        found.append((rect[2] * rect[3], kind == 50030, el))
                        if kind == 50030:
                            return  # a page that scrolls as a whole: its content is not needed
                child = uia.interface(walker, 4, (uia.P,), el)
                while child:
                    old = child
                    try:
                        walk(child, depth + 1)
                        child = uia.interface(walker, 6, (uia.P,), old)
                    finally:
                        uia.release(old)

            try:
                walk(root, 0)
                if not found:
                    return None, "no scrollable area"
                docs = [f for f in found if f[1]]
                el = max(docs or found, key=lambda f: f[0])[2]
                return _scroll_element(uia, el, direction, amount, guard)
            finally:
                for *_, ptr in found:
                    uia.release(ptr)
    except (OSError, ValueError, TimeoutError):
        return None, "accessibility unavailable"


def _scroll_element(uia, el, direction: str, amount: str, guard=lambda: None) -> tuple[bool | None, str]:
    pattern = uia.interface(el, 16, (uia.I,), 10004)  # ScrollPattern
    if not pattern:
        return None, "scroll pattern unavailable"
    try:
        before = uia.prop(el, 30055)  # VerticalScrollPercent
        if amount in ("top", "bottom"):
            fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_double, ctypes.c_double)(_vt(pattern, 4))
            guard()
            if fn(pattern, -1.0, 0.0 if amount == "top" else 100.0) < 0:  # SetScrollPercent(NoScroll, v)
                return None, "scroll failed"
        else:
            # ScrollAmount: LargeDecrement 0, SmallDecrement 1, NoAmount 2, LargeIncrement 3, SmallIncrement 4
            unit = (4 if amount == "bit" else 3) if direction == "down" else (1 if amount == "bit" else 0)
            for _ in range(3 if amount == "lot" else 1):
                guard()
                uia.call(pattern, 3, (uia.I, uia.I), 2, unit)
        after = before
        # Smooth scrolling and slow pages can take longer than half a second to report.
        end = time.monotonic() + 1.2
        while time.monotonic() < end:
            time.sleep(0.06)
            after = uia.prop(el, 30055)
            if after != before or (isinstance(after, float) and abs(after - (100 if direction == "down" else 0)) < 0.5):
                break
    finally:
        uia.release(pattern)
    if isinstance(before, float) and isinstance(after, float) and before >= 0 and after >= 0:
        moved = (after - before) * (1 if direction == "down" else -1)
        if moved > 0.01:
            return True, f"Scrolled {direction} (verified, now {after:.0f}% down)."
        if abs(after - (100 if direction == "down" else 0)) < 0.5:
            return True, "Already at the " + ("bottom." if direction == "down" else "top.")
    return False, "the scroll position did not change"


# ----------------------------------------------------------------------------- the action vocabulary
@dataclass
class Op:
    kind: str  # minimize maximize restore close focus scroll move snap minimize_all
    # close_tab new_tab next_tab prev_tab reopen_tab select_tab back forward
    # settings (arg: the page), answer (target: the app that asks, arg: the button)
    # full (arg: on or off): the video in front over the whole screen
    target: str = ""  # spoken target phrase ("this", "chat gpt", "the previous app")
    arg: str = ""  # scroll direction / monitor / side / tab name
    amount: str = ""  # scroll amount: bit, page, lot, top, bottom
    text: str = ""  # the clause as heard

    def label(self) -> str:
        words = {
            "close_tab": "Close tab",
            "close_others": f"Keep only {self.arg or 'this tab'}",
            "new_tab": "New tab",
            "next_tab": "Next tab",
            "prev_tab": "Previous tab",
            "reopen_tab": "Reopen closed tab",
            "select_tab": "Switch tab",
            "minimize_all": "Show desktop",
            "focus": "Switch to",
            "move": "Move",
            "snap": "Snap",
            "settings": "Settings",
            "answer": "Answer",
            "full": "Full screen" if self.arg == "on" else "Leave full screen",
        }
        head = words.get(self.kind, self.kind.title())
        tail = (
            self.arg
            if self.kind in ("scroll", "select_tab", "close_tab", "move", "snap")
            else ""
            if _norm(self.target) in ("browser", "it", "this")
            else self.target
        )
        return (head + (" " + tail if tail else "")).strip()


LEAD = re.compile(
    r"^(?:(?:okay|ok|fine|alright|all right|so|well|hey|hi|hello|yes|yeah|freefall|free fall|please|just|now|"
    r"go ahead and|can you|could you|would you|will you|can u|i want you to|i need you to|i'd like you to|"
    r"let's|lets)[\s,.!]+)+",
    re.I,
)
TRAIL = re.compile(r"(?:[\s,]+(?:please|for me|now|right now|quickly|real quick))+$", re.I)

VERB = (
    r"(?:minimi[sz]e|maximi[sz]e|restore|un-?minimi[sz]e|close|quit|exit|shut|kill|hide|switch|go|focus|"
    r"bring|show|activate|scroll|page|move|snap|put|send|reopen|new|next|previous|full ?screen|make|"
    r"return|jump|flip|open|launch|start|play|search|type|create|add|dismiss)"
)
SPLIT = re.compile(r"\s*(?:,\s*)?(?:\band then\b|\bthen\b|\bafter that\b|\band\b|,)\s+(?=" + VERB + r"\b)", re.I)


# "Full screen" is about the video in front, if there is one.
_FILM = r"(?:(?:the|this|that|my) )?(?:youtube )?(?:video|movie|film|clip|player|trailer|episode|stream)(?: player)?"
_VIDEO = rf"(?:it|this|that|{_FILM})"
_FULL_SCREEN = r"(?:the )?full[ -]?screen(?: mode| view)?"


def clean(text: str) -> str:
    t = (text or "").strip().strip("\"'")
    prev = None
    while prev != t:
        prev = t
        t = LEAD.sub("", t).strip()
    t = t.rstrip("?.! ")
    t = TRAIL.sub("", t).strip()
    return re.sub(
        r"\b((?:close|shut|open|reopen|new|next|previous|last|other|current|this|that|the|my) )tap\b(?=$| (?:in|on|of|please)\b)",
        r"\1tab",
        t,
        flags=re.I,
    )  # misheard


def _obj(s: str | None) -> str:
    s = (s or "").strip(" ,.")
    s = re.sub(r"\s+(?:window|app|application|program)$", "", s, flags=re.I)
    return s


# After these nobody can hear the user, and somebody else has to help. They are no windows: "shut down the computer".
_PC = r"(?:(?:the|this|my) )?(?:pc|computer|laptop|notebook|machine|windows|system)"
_NET = r"(?:(?:the|my) )?(wi-?fi|wlan|wireless|internet|bluetooth)(?: connection)?"
_FLIGHT = r"(?:the )?(?:airplane|aeroplane|flight|plane) mode"
_GONE = "After that I can't hear you until somebody {} again."
_DEAF = [
    (re.compile(pattern), word, told)
    for pattern, word, told in (
        (
            rf"(?:shut ?down|(?:turn|switch|power) (?:off|down))(?: {_PC})|(?:shut|turn|switch|power) {_PC} (?:down|off)|shut ?down|power (?:off|down)",
            "shut down",
            "Shutting down ends everything. " + _GONE.format("starts the computer"),
        ),
        (
            rf"(?:restart|reboot)(?: {_PC})?|start {_PC} again",
            "restart",
            "A restart ends everything. " + _GONE.format("signs in"),
        ),
        (
            rf"(?:sign|log)(?: me)? ?(?:out|off)(?: (?:of|from) {_PC})?",
            "sign out",
            "Signing out of Windows closes every app. " + _GONE.format("signs in"),
        ),
        (
            rf"(?:put|send) {_PC} (?:to|into) (?:sleep|hibernation)|(?:hibernate|suspend)(?: {_PC})?",
            "sleep",
            _GONE.format("wakes the computer up"),
        ),
        (rf"lock (?:{_PC}|(?:the |my )?screen)", "lock", _GONE.format("signs in")),
        (
            rf"(?:(?:turn|switch) off|disable|deactivate|disconnect(?: from)?) {_NET}|(?:turn|switch) {_NET} off",
            "turn off",
            "",
        ),
        (
            rf"(?:(?:turn|switch) on|enable|activate) {_FLIGHT}|(?:turn|switch) {_FLIGHT} on|{_FLIGHT} on",
            "turn on",
            "Airplane mode cuts the internet that I need to understand you.",
        ),
    )
]


def deaf(text: str) -> tuple[str, str] | None:
    """(what the answer has to name, the question) for a request that would leave the user without an ear."""
    said = clean(text).lower()
    for pattern, word, told in _DEAF:
        if m := pattern.fullmatch(said):
            if not told:
                told = (
                    "A microphone that uses Bluetooth can't hear you after that."
                    if "bluetooth" in m.groups()
                    else "Without the internet I understand only simple commands, and maybe nothing at all."
                )
            return word, f"{told} Shall I?"
    return None


# Windows' own pages for what a person needs when the internet, the sound or the picture is gone. No model is asked.
PAGES = {
    "network-wifi": ("Wi-Fi", r"wi-?fi|wlan|wireless"),
    "bluetooth": ("Bluetooth", r"bluetooth"),
    "sound": ("sound", r"sound|audio|volume"),
    "network": ("network", r"network|internet"),
    "display": ("display", r"display|screen|brightness"),
    "powersleep": ("power", r"power|battery|sleep"),
    "network-airplanemode": ("Airplane mode", r"(?:airplane|aeroplane|flight|plane) mode"),
    "windowsupdate": ("Windows Update", r"windows updates?|update"),
}
_SWITCHES = ("network-wifi", "bluetooth", "network-airplanemode")


def _page(t: str) -> str:
    """The settings page that this asks for, or ""."""
    for page, (_, words) in PAGES.items():
        if re.fullmatch(
            rf"(?:(?:open|show|go to|show me|open up) )?(?:(?:the|my|windows) )*(?:{words}) (?:settings|options)|"
            rf"(?:open|show|go to) (?:the )?settings (?:for|of) (?:the )?(?:{words})",
            t,
        ):
            return page
        on = r"off|disable|deactivate" if page == "network-airplanemode" else r"on|enable|activate"
        if page in _SWITCHES and re.fullmatch(
            rf"(?:(?:turn|switch) )?(?:{on}) (?:(?:the|my) )?(?:{words})|(?:turn|switch) (?:(?:the|my) )?(?:{words}) (?:{on})|"
            rf"(?:re)?connect(?: me)?(?: to)? (?:(?:the|my) )?(?:{words})",
            t,
        ):
            return page
    return ""


def parse_clause(c: str) -> Op | None:
    t = c.strip().lower()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return None
    if deaf(t):
        return None
    if page := _page(t):
        return Op("settings", arg=page, text=c)
    # --- everything at once
    if re.fullmatch(
        r"(?:minimi[sz]e|hide) (?:all|everything|all (?:the )?(?:windows|apps))|"
        r"show (?:me )?(?:the )?desktop|go to (?:the )?desktop",
        t,
    ):
        return Op("minimize_all", text=c)
    # --- tabs (browsers)
    m = re.fullmatch(
        r"(?:close|shut|dismiss|kill|exit) (?:out of )?(?:(this|the|that|current|active|my) )?"
        r"(.{0,60}?) ?tab(?: (?:in|on|of) (?:the )?(.+))?",
        t,
    )
    if m:
        name = m[2].strip()
        if re.search(r"\b(?:all|other|others|every|except|tabs)\b", name):
            return None
        if name in ("current", "active", "this", "browser", "the"):
            name = ""
        return Op("close_tab", target=_obj(m[3]) or "browser", arg=name, text=c)
    m = re.fullmatch(r"(?:(?:open|create|make|add|start) )?(?:a )?new (?:browser )?tab(?: (?:in|on) (?:the )?(.+))?", t)
    if m:
        return Op("new_tab", target=_obj(m[1]) or "browser", text=c)
    if re.fullmatch(r"(?:(?:go|switch|move) to )?(?:the )?next tab", t):
        return Op("next_tab", target="browser", text=c)
    if re.fullmatch(r"(?:(?:go|switch|move) (?:back )?to )?(?:the )?(?:previous|prior) tab", t):
        return Op("prev_tab", target="browser", text=c)
    if re.fullmatch(
        r"(?:reopen|restore|bring back|undo close|open again)(?: the)?(?: last)?(?: closed)? tab|"
        r"reopen (?:the )?(?:last )?(?:closed )?tab",
        t,
    ):
        return Op("reopen_tab", target="browser", text=c)
    m = re.fullmatch(r"(?:switch|go|change|jump|move) (?:over )?to (?:the )?(.{1,60}?) tab", t)
    if m:
        return Op("select_tab", target="browser", arg=m[1].strip(), text=c)
    # --- page history (browsers)
    if re.fullmatch(r"(?:go|navigate|page) back(?: a page| one page| a step)?|back", t):
        return Op("back", target="current", text=c)
    if re.fullmatch(r"(?:go|navigate|page) forward(?: a page| one page)?|forward", t):
        return Op("forward", target="current", text=c)
    # --- scrolling (any app)
    m = re.fullmatch(
        r"(?:scroll|page|move)(?: (?:the )?(?:page|screen|window|view|it|this|that|content))?"
        r"(?: (?:all the way|right))? (up|down|to the top|to the bottom|top|bottom)"
        r"(?: (a (?:little )?bit|a little|slightly|a lot|more|one page|a page|by a page|"
        r"(?:\d+|two|three|four|five) (?:times|pages)))?(?: (?:in|on|of) (?:the )?(.+))?",
        t,
    ) or re.fullmatch(r"scroll (.+?) (up|down|to the top|to the bottom)()", t)
    if m:
        if m.re.pattern.startswith("scroll (.+?)"):
            target, way, amt = m[1], m[2], ""
        else:
            way, amt, target = m[1], m[2] or "", m[3] or ""
        amount = (
            "top"
            if "top" in way
            else "bottom"
            if "bottom" in way
            else "bit"
            if re.search(r"bit|little|slightly", amt)
            else "lot"
            if re.search(r"lot|more|\d|two|three|four|five", amt)
            else "page"
        )
        direction = "up" if way.startswith("up") or "top" in way else "down"
        if re.search(r"\ball the way\b", t):
            amount = "top" if direction == "up" else "bottom"
        return Op("scroll", target=_obj(target), arg=direction, amount=amount, text=c)
    if re.fullmatch(r"page (up|down)", t):
        return Op("scroll", arg=t.split()[1], amount="page", text=c)
    # --- monitors and snapping
    m = re.fullmatch(
        r"(?:move|put|send|throw|drag) (.+?) to (?:the )?(other|next|left|right|primary|main|"
        r"second|first|1st|2nd|\d) (?:monitor|screen|display)",
        t,
    )
    if m:
        return Op("move", target=_obj(m[1]), arg=m[2], text=c)
    m = re.fullmatch(
        r"(?:snap|move|put|dock) (.+?) (?:to )?(?:the )?(left|right)(?: side| half)?(?: of the screen)?", t
    )
    if m:
        return Op("snap", target=_obj(m[1]), arg=m[2], text=c)
    # --- a video over the whole screen, and back
    if re.fullmatch(
        rf"(?:leave|exit|quit|end|close|stop|cancel|(?:get|go|come) out of|(?:turn|switch) off) {_FULL_SCREEN}|{_FULL_SCREEN} off|make {_VIDEO} (?:small(?:er)?|normal)(?: again)?",
        t,
    ):
        return Op("full", target="this", arg="off", text=c)
    if re.fullmatch(
        rf"(?:(?:go|switch|change) (?:in ?to |to )?|enter |turn on )?{_FULL_SCREEN}(?: {_VIDEO})?|(?:i want |i'd like )?(?:(?:put|show|watch|play|open|see|have|set|make|get) )?{_VIDEO} (?:(?:in|on|to|into) )?{_FULL_SCREEN}|"
        rf"(?:enlarge|maximi[sz]e) {_FILM}|make {_FILM} (?:bigger|larger|big|large)",
        t,
    ):
        return Op("full", target="this", arg="on", text=c)
    # --- window state (any app)
    m = re.fullmatch(r"(?:minimi[sz]e|hide|put away)(?: (.+))?", t)
    if m:
        obj = _obj(m[1])
        if re.fullmatch(r"(?:(?:this|the|that|current|my) )?(?:.+ )?tab", obj or ""):
            return Op(
                "minimize",
                target="this browser"
                if re.match(r"(?:this|the|current|my)? ?tab$", obj)
                else re.sub(r"\s*tab$", "", obj),
                text=c,
            )
        return Op("minimize", target=obj or "this", text=c)
    m = re.fullmatch(
        r"(?:maximi[sz]e|enlarge|full ?screen)(?: (.+))?|make (.+?) (?:full ?screen|bigger|maximi[sz]ed|big)", t
    )
    if m and not re.search(
        r"\b(?:text|letters?|fonts?|words?|writing|page|website|pictures?|images?|photos?|pointer|cursor|mouse|icons?|everything)$",
        m[1] or m[2] or "",
    ):  # that is no window
        obj = _obj(m[1] or m[2])
        obj = re.sub(r"\s*tab$", "", obj or "") or obj
        return Op("maximize", target=obj or "this", text=c)
    m = re.fullmatch(r"(?:restore|un-?minimi[sz]e|un-?maximi[sz]e|bring back|unhide)(?: (.+))?", t)
    if m:
        return Op("restore", target=_obj(m[1]) or "it", text=c)
    m = re.fullmatch(r"(?:close|quit|exit|shut down|shut|kill|terminate|dismiss)(?: out of)? (.+)", t)
    if m:
        obj = _obj(m[1])
        if re.search(r"\b(?:all|every|everything|other|others|and|then)\b", obj) or re.fullmatch(_PC, obj):
            return None
        return Op("close", target=obj, text=c)
    m = re.fullmatch(
        r"(switch|go|go back|change|return|jump|flip|move) (?:over |back )?to (.+)|"
        r"(focus|activate|bring up|bring forward|bring|show me|show) (.+?)(?: to (?:the )?front| up| forward)?",
        t,
    )
    if m:
        obj = _obj(m[2] or m[4])
        verb = m[1] or m[3]
        if (
            re.search(r"\b(?:tab|page|website|site|link|url|top|bottom|and|then)\b", obj)
            or re.match(r"https?:|www\.", obj)
            or re.search(r"\.[a-z]{2,24}(?:/|$)", obj)
        ):
            return None
        # An unqualified destination can be a location inside the current app.
        # Leave that choice to the planner unless the user names a window explicitly.
        if (
            verb == "switch"
            and _named(obj)
            and not any(obj in names for names in EXE_NAMES.values())
            and L.normalize(obj) not in L.APPS
            and not re.search(r"\b(?:window|app|application|program)$", t)
        ):
            return None
        if verb in ("go", "go back", "jump", "return", "move", "change", "show", "show me") and _named(obj):
            if not re.search(r"\b(?:window|app|application|program)$", t):
                return None
        site = bool(L.resolve_url(obj)) and verb in ("go", "show", "show me", "bring up")
        return Op("focus", target=obj, arg="site" if site else "", text=c)
    if re.fullmatch(
        r"switch back|go back to (?:the )?(?:previous|last|other) (?:app|window)|previous (?:app|window)|"
        r"switch (?:apps|windows)|alt tab|the other (?:app|window)",
        t,
    ):
        return Op("focus", target="the previous app", text=c)
    return None


NO_WINDOW = ("minimize_all", "settings", "answer")  # these find their window themselves
ROUTER_KINDS = {"open_app", "open_site", "new_tab", "switch", "search"}


_TABS = r"(?:tabs?|taps?|tests?)"  # “tests” is how “tabs” is heard now and then
_SHUT = r"(?:close|shut|remove|delete|clear|kill)(?: down)?"
_KEEPS = [
    re.compile(pattern, re.I)
    for pattern in (
        rf"(?:just )?{_SHUT} (?:all |every )?(?:of )?(?:the |my |these )?(?:open |browser |other )*{_TABS}(?: open)?,? ?(?:except|but|other than|apart from|besides|without)(?: for)?(?: not)? (?P<keep>.+?)",
        rf"(?:just )?{_SHUT} (?:all |every )?(?:of )?(?:the |my )?(?:other|remaining|rest of the|rest of my)(?: open| browser)* {_TABS}(?:,? except(?: for)? (?P<keep>.+?))?",
        rf"(?:just )?(?:keep|leave) (?:only |just )?(?P<keep>.+?)(?: open| alone)?,? (?:(?:and|then|also) )+{_SHUT} (?:all |every )?(?:of )?(?:the |my )?(?:other |others |remaining |rest(?: of the)? |else )?(?:open )?{_TABS}",
        # Tamil: “X மட்டும் வச்சுட்டு எல்லா tab-ஐயும் close பண்ணு”, “X தவிர …”
        r"(?P<keep>.+?)(?:-?ஐ)? (?:மட்டும்(?: \S*(?:ட்டு|சு|து))?|தவிர)\s+(?:\S+ )*?(?:tabs?|டேப்)\S*\s+(?:\S+ )*?(?:close|remove|delete|clear|மூடு|மூடிடு|க்ளோஸ்)\S*(?: \S+)?",
    )
]
_THIS_TAB = re.compile(
    r"(?:the |my )?(?:this|that|current|active|front|one i.?m on|open)(?: one| tab| page)*|(?:the )?one (?:in front|i.?m on)",
    re.I,
)


def others(text: str) -> Op | None:
    """“Close all tabs except YouTube Music”, “keep only this one and close the rest”: which tab stays, "" for the one in front. None when it is something else."""
    t = re.sub(r"\s+", " ", text.strip().rstrip(".!? ").lower())
    t = re.sub(
        r"^(?:(?:yeah|yes|okay|ok|now|so|and|then|please|just|can you|could you|i want you to|uh|um)[\s,.]+)+", "", t
    )
    for pattern in _KEEPS:
        if m := pattern.fullmatch(t):
            keep = re.sub(
                r"^(?:the|my|only|just)\s+|\s+(?:tab|page|one|open)$", "", (m["keep"] or "").strip(" ,.")
            ).strip()
            if re.search(r"\b(?:and|then|also)\b", keep):
                return None  # two tabs, or something else is wanted as well
            return Op(
                "close_others", target="browser", arg="" if not keep or _THIS_TAB.fullmatch(keep) else keep, text=text
            )
    return None


def plan(text: str, router_parse=None) -> list | None:
    """The whole request as a chain of desktop operations, optionally mixed with plain router steps
    ("open Edge and maximize it"). None when any part is something else; the request then goes
    to the other routes or the planner unchanged."""
    t = clean(text)
    if not t or len(t) > 240 or "\n" in t:
        return None
    if (one := others(t)) is not None:
        return [one]
    items: list = []
    for c in [c for c in SPLIT.split(t) if c and c.strip()]:
        c = clean(c)
        op = parse_clause(c)
        if op is not None:
            items.append(op)
            continue
        p = router_parse(c) if router_parse else None
        if p is None or p.kind not in ROUTER_KINDS or p.play or p.then:
            return None
        items.append(p)
    if not items or len(items) > 4 or not any(isinstance(i, Op) for i in items):
        return None
    return items


def parse(text: str) -> list[Op] | None:
    items = plan(text)
    return items if items and all(isinstance(i, Op) for i in items) else None


def continuation(text: str, router_parse=None) -> tuple[list | None, str]:
    """A reply to one of our questions: (chain, override name). The override applies to the first
    named target that was uncertain. An empty chain means the user said no."""
    if "\nYou asked: " not in text or "\nThe user answered: " not in text:
        return None, ""
    original, rest = text.split("\nYou asked: ", 1)[0], text.rsplit("\nYou asked: ", 1)[1]
    if "\nThe user answered: " not in rest:
        return None, ""
    question, answer = rest.split("\nThe user answered: ", 1)
    items = plan(original, router_parse)
    if items and (button := answered(answer, question)):
        n = next((n for n, i in enumerate(items) if isinstance(i, Op) and i.kind == "close"), 0)
        return [Op("answer", target=question.split(" asks: ")[0], arg=button, text=answer), *items[n + 1 :]], ""
    if not items or not re.match(r"(?:Do you mean|Which window)", question):
        return None, ""
    a = clean(answer).lower()
    if re.fullmatch(r"no|nope|cancel|never ?mind|forget it|stop|none|neither", a):
        return [], ""
    named = re.search(r'"([^"]+)"', question)
    if named and re.fullmatch(r"(?:yes|yeah|yep|yup|sure|correct|right|that one|do it|ok|okay)(?: .*)?", a):
        return items, named[1]
    return items, clean(answer)


# ---- the ways out of a window that is closed to Freefall
def local(text: str) -> bool:
    """A command that Windows carries out alone, without the model and without a look at the page."""
    from . import router

    return bool(router.parse(text) or plan(text, router.parse) is not None)


OUT = {
    "minimize",
    "minimize_all",
    "focus",
    "close",
    "settings",
    "new_tab",
    "select_tab",
    "next_tab",
    "prev_tab",
    "reopen_tab",
    "close_tab",
}
OUT_ROUTES = {"open_app", "open_site", "switch", "new_tab", "search", "app_type", "calculate", "transport"}


def leaves(text: str) -> bool:
    """A command that begins by leading away from the window in front and does nothing in it."""
    from . import router

    first = next(iter(plan(text, router.parse) or ()), None) or router.parse(text)
    return bool(first and first.kind in (OUT if isinstance(first, Op) else OUT_ROUTES))


def barrier(w: wu.Window) -> str:
    """Why nothing is done in this window, and how to leave it. For the user, not for a log."""
    reason = wu.protected_reason(w) or ""
    out = " Say “switch to” and an app, or “show the desktop”."
    if "administrator" in reason:
        return "This window runs as administrator. My clicks don't arrive there." + out
    if "shell" in reason:
        return "This is a window for typing commands to the computer. I don't work in there." + out
    if reason:
        return "This window guards passwords or the safety of this PC. I don't work in there." + out
    return "This looks like a page for signing in. That part has to stay with you. Say “go back”, or “switch to” and an app."


def _named(target: str) -> bool:
    """True for a real name ("chatgpt"), False for references ("it", "this", "the previous app")."""
    c = _content(target)
    for w in ("previous", "prior", "other", "last", "used", "before", "earlier", "back", "browser"):
        c = re.sub(r"\b" + w + r"\b", "", c)
    return bool(c.strip())


# ----------------------------------------------------------------------------- execution
class Stop(Exception):
    pass


class Asked(Exception):
    """The app has a question of its own. The text is what the user hears."""


# Buttons of a question inside an app's own window. A second window needs no such list.
_ANSWERS = re.compile(
    r"(?:do not|dont) save|save(?: all| as| changes)?|discard(?: changes| all)?|yes|no|cancel|leave|stay|quit(?: anyway)?|close(?: anyway| all| tabs)?|exit|keep(?: open)?|ok",
    re.I,
)
_CAPTION = {"close", "minimize", "maximize", "restore", "system", "system menu bar"}
_YES = re.compile(r"(?:yes|yeah|yep|sure|ok|okay|agree|do it)\b")
_NO = re.compile(r"(?:no|nope|refuse)\b")
_STAY = re.compile(r"\b(?:leave|keep|go back|cancel|stay|nothing|not now|never ?mind)\b")


def _plain(s: str) -> str:
    """ "&Don’t Save" and "do not save" as one: "dont save"."""
    return re.sub(
        r"\bdo not\b",
        "dont",
        " ".join(re.sub(r"[^\w ]", "", re.sub(r"\(&?\w\)$", "", s).replace("_", " ")).casefold().split()),
    )


def _question(name: str, text: str, buttons: list[str]) -> str:
    """What an app asks, for the ear. "Yes" and "no" are never said: the answer would be taken for an echo."""
    from .cloud import withheld

    text = "" if not text or withheld(text) else text if text[-1] in ".?!:" else text + "."
    plain = [_plain(b) for b in buttons]
    told = [f"“{b.strip('&')}”" for b, p in zip(buttons, plain) if p not in ("yes", "no", "cancel")] + (
        ["“leave it open”"] if "cancel" in plain else []
    )
    ways = " or ".join(filter(None, (", ".join(told[:-1]), *told[-1:])))
    return f"{name} asks: {text or 'It wants an answer before it closes.'} " + (
        "Shall I agree?" + (f" You can also say {ways}." if ways else "")
        if {"yes", "no"} & set(plain)
        else f"Say {ways}."
    )


def answered(text: str, question: str) -> str:
    """The button that this answer to an app's question names. "" when it names none."""
    asked = re.fullmatch(
        r".+? asks: .*?(Shall I agree\?)?(?: You can also say| Say)?((?: “[^”]+”,?(?: or)?)*)\.?", question, re.S
    )
    if not asked:
        return ""
    key = _plain(text)
    names = sorted(re.findall("“([^”]+)”", asked[2]), key=len, reverse=True)
    refused = re.search(r"\b(?:dont|not|never|without)\b", key)
    for name in names:
        plain = _plain(name)
        if plain != "leave it open" and re.search(rf"\b{re.escape(plain)}\b", key) and (not refused or "dont" in plain):
            return name
        if (
            plain == "dont save"
            and re.search(r"\bdiscard|without saving|throw (?:it|them) away", key)
            and not re.search(r"\b(?:dont|not|never)\b", key)
        ):
            return name
    if "“leave it open”" in asked[2] and _STAY.search(key):
        return "Cancel"
    return ("Yes" if _YES.match(key) else "No" if _NO.match(key) else "") if asked[1] else ""


class Runner:
    """Runs desktop operations with checks between steps and verification after each one.
    `stopped()` is the task's stop flag (Esc twice, Stop, user takeover)."""

    def __init__(
        self,
        emit,
        stopped,
        *,
        ui_pid: int = 0,
        focus_hwnd: int = 0,
        allow_close: bool = True,
        strict: bool = False,
        flight=None,
    ):
        self.emit = emit
        self.stopped = stopped
        self.flight = flight  # shows where the pointer goes, before it does
        self.desk = Desktop(ui_pid, focus_hwnd)
        self.allow_close = allow_close
        self.strict = strict  # a line of the model: a sign-in page is closed to it

    # -- guards
    def check(self) -> None:
        if self.stopped():
            raise Stop()
        if wu.input_desktop().lower() != "default":
            raise RuntimeError("Windows is showing a secure screen (UAC or lock); Freefall does not act there.")

    def _refuse(self, w: wu.Window, kind: str) -> str | None:
        if self.strict and wu.AUTH_TITLE.search(w.title):
            return "I cannot operate a sign-in or security window."
        if kind == "minimize" and not self.strict:
            return None  # out of the way: nothing is done in it
        if w.exe in wu.SHELL_EXES:
            return (
                f"{display_name(w)} is a command shell; close it yourself so no running work is lost."
                if kind == "close"
                else barrier(w)
                if kind in ("scroll", "back", "forward")
                else None
            )
        return barrier(w) if wu.protected_reason(w) else None

    def _front(self, w: wu.Window) -> bool:
        self.check()
        if wu.focus(w.hwnd, timeout=1.5):
            return True
        return False

    def _keys_to(self, w: wu.Window, *vks: int) -> None:
        """A shortcut into exactly this window: re-check it is in front and no modifier is held.

        A real key press stops the task. So a key that is still down after two quiet seconds hangs, and is let go."""
        held = lambda: any(user32.GetAsyncKeyState(v) & 0x8000 for v in (0x10, 0x11, 0x12, 0x5B, 0x5C))
        end = time.monotonic() + 2
        self.check()
        while held():
            if time.monotonic() >= end:
                wu.release_modifiers()
                if held():
                    raise RuntimeError("A key on the keyboard is stuck, so I pressed nothing.")
                break
            time.sleep(0.1)
            self.check()
        if user32.GetForegroundWindow() != w.hwnd:
            raise RuntimeError(f"{display_name(w)} is no longer in front; nothing was pressed.")
        combo(*vks)

    # -- one operation
    def resolve(self, op: Op, override: str = "") -> Resolution:
        want = (
            "browser"
            if op.kind
            in (
                "close_tab",
                "close_others",
                "new_tab",
                "next_tab",
                "prev_tab",
                "reopen_tab",
                "select_tab",
                "back",
                "forward",
            )
            else "any"
        )
        if op.kind in ("back", "forward"):
            cur = self.desk.current()
            return Resolution(cur, "current", 1.0) if cur else Resolution(None, why="no current window")
        phrase = override or op.target
        if want == "browser" and _norm(phrase) in ("browser", "this browser", "the browser", ""):
            cur = self.desk.current()
            if cur and cur.exe in L.BROWSER_EXES:
                return Resolution(cur, "current", 1.0)
            browsers = [w for w in self.desk.windows() if w.exe in L.BROWSER_EXES]
            if op.kind in ("close_tab", "close_others") and op.arg:
                # "close the Gmail tab": the browser window showing that page.
                hits = [w for w in browsers if any(similarity(op.arg, n) >= 0.85 for n in page_names(w))]
                if len(hits) == 1:
                    return Resolution(hits[0], "page", 1.0)
            if len(browsers) > 1 and op.kind == "close_tab":
                return Resolution(None, ask="Which window do you mean? Please name the browser and page.")
            return (
                Resolution(wu.last_used(browsers), "named", 1.0)
                if browsers
                else Resolution(None, why="no browser is open")
            )
        if op.kind == "minimize" and _norm(phrase) == "this browser":
            cur = self.desk.current()
            if cur and cur.exe in L.BROWSER_EXES:
                return Resolution(cur, "current", 1.0)
            phrase = "browser"
        return self.desk.resolve(phrase, want=want, strict=op.kind == "close")

    def _settle(self, op: Op, res: Resolution, override: str) -> Resolution | dict | None:
        """Decide what an unresolved or weak target means: launch an app, hand a site back, or ask."""
        content = _content(override or op.target) or op.target
        strong = res.win is not None and (res.score >= 0.85 or res.how in ("current", "last", "previous"))
        if res.ask and res.ask.startswith("Which window") and res.score == 0 and "distinctive" in res.ask:
            return {"status": "asked", "summary": res.ask}
        if op.kind == "focus" and not strong:
            if op.arg == "site":
                return {"status": "defer"}
            if L.resolve_app(content):
                return Resolution(None, why="launch")
        if op.kind == "close" and res.how == "current" and (front := wu.foreground()) and front.pid == self.desk.ui_pid:
            return {
                "status": "blocked",
                "summary": "My own window is in front, so I closed nothing. "
                f"To close the one behind it, say “close {display_name(res.win)}”.",
            }
        if res.win is not None:
            return res
        if res.ask:
            return {"status": "asked", "summary": res.ask}
        return {
            "status": "failed",
            "summary": (res.why[:1].upper() + res.why[1:] + ". Nothing changed.")
            if res.why
            else "I couldn't find that window. Nothing changed.",
        }

    def run(self, items: list, override: str = "", plan_runner=None) -> dict:
        t0 = time.monotonic()
        ms = lambda: round((time.monotonic() - t0) * 1000)
        # Named targets are resolved before anything happens, so a question comes before any action.
        # References ("it", "this", "the previous app") are resolved when their step runs.
        pre: list = []
        pending_override = override
        after_router = False
        for it in items:
            if not isinstance(it, Op):
                after_router = True
                pre.append(None)
                continue
            if it.kind in (*NO_WINDOW, "back", "forward") or not _named(it.target):
                pre.append(None)
                continue
            use = pending_override
            pending_override = ""
            res = self.resolve(it, use)
            if res.win is None and after_router:
                pre.append(("lazy", use))  # an earlier step may open it
                continue
            got = self._settle(it, res, use)
            if isinstance(got, dict):
                got["ms"] = ms()
                return got
            pre.append(got)
        done: list[str] = []
        for it, res in zip(items, pre):
            self.check()
            start = time.monotonic()
            try:
                if not isinstance(it, Op):
                    if plan_runner is None:
                        ok, msg = False, "That step needs the router."
                    else:
                        r = plan_runner(it)
                        ok, msg = r.get("status") == "done", str(r.get("summary") or "")
                        fg = wu.foreground()
                        if ok and fg and fg.pid != self.desk.ui_pid:
                            self.desk.remember(fg)  # "open Edge and maximize it": "it" is what opened
                    done.append(msg)
                    if not ok:
                        return (
                            {
                                "status": "unverified" if r.get("status") == "unverified" else "failed",
                                "summary": " ".join(done),
                                "ms": ms(),
                            }
                            if plan_runner
                            else {"status": "failed", "summary": msg, "ms": ms()}
                        )
                    continue
                if it.kind not in NO_WINDOW and (res is None or isinstance(res, tuple)):
                    use = res[1] if isinstance(res, tuple) else ""
                    got = self._settle(it, self.resolve(it, use), use)
                    if isinstance(got, dict):
                        if got["status"] == "defer":
                            got = {"status": "failed", "summary": f"{it.target} is not open."}
                        got["summary"] = " ".join(done + [got["summary"]])
                        got["ms"] = ms()
                        return got
                    res = got
                from .intent import Operation

                operation = Operation(it.kind, it.target, vars(it), it.label(), getattr(wu, "generation", 0), len(done))
                if not operation.validate(getattr(wu, "generation", 0), len(done), not self.stopped()):
                    raise Stop()
                ok, msg = self.one(it, res)
                operation.finish("done" if ok else "unverified", "window")
                self.emit(
                    "operation", path="compound", status=operation.state, step=len(done), source="window", verb=it.kind
                )
            except Asked as question:
                return {"status": "asked", "summary": " ".join(done + [str(question)]), "ms": ms()}
            except Stop:
                wu.release_modifiers()
                return {"status": "stopped", "summary": "stopped by you", "ms": ms()}
            except RuntimeError as e:
                ok, msg = False, str(e)
            self.emit(
                "action",
                line=it.label(),
                status="ok" if ok else "unverified",
                ms=round((time.monotonic() - start) * 1000),
                method="window control",
            )
            done.append(msg)
            if not ok:
                return {"status": "unverified", "summary": " ".join(done), "ms": ms()}
        return {"status": "done", "summary": " ".join(done), "ms": ms()}

    def one(self, op: Op, res: Resolution | None) -> tuple[bool, str]:
        k = op.kind
        if k == "minimize_all":
            return self.minimize_all()
        if k == "settings":
            return self.settings(op.arg)
        if k == "answer":
            return self.answer(op.target, op.arg)
        if res is not None and res.win is None:
            if res.why == "launch":
                name = _content(op.target) or op.target
                ok, msg, owner = L.launch_app(name)
                if not ok:
                    return False, msg
                w = L.wait_window(owner, timeout=8.0) if owner else None
                if w and wu.focus(w.hwnd, timeout=1.5):
                    self.desk.remember(w)
                    return True, f"{display_name(w)} wasn't open, so I started it (verified window in front)."
                return False, f"Started {name}, but no window appeared."
            return False, (res.why or "I couldn't find that window") + "."
        w = res.win
        current = wu.info(w.hwnd)
        if not current or (current.pid, current.exe, current.title) != (w.pid, w.exe, w.title):
            return False, "The target window changed. Please try again."
        self.check()
        if why := self._refuse(w, k):
            return False, why
        name = display_name(w)
        h = w.hwnd
        self.desk.remember(w)
        if k != "minimize" and user32.IsHungAppWindow(h):
            return (
                False,
                f"{name} does not answer at the moment, so I did nothing there. Wait a little, then ask me again.",
            )
        if k == "minimize":
            if user32.IsIconic(h):
                return True, f"{name} is already minimized."
            self.check()
            self._away(h)
            ok = _wait(lambda: user32.IsIconic(h) or not user32.IsWindowVisible(h), 1.5)
            return (
                ok,
                f"Minimized {name} (verified)."
                if ok
                else f"Asked Windows to minimize {name}, but it is still showing.",
            )
        if k == "maximize":
            if user32.IsZoomed(h) and not user32.IsIconic(h):
                self._front(w)
                return True, f"{name} is already maximized."
            self.check()
            user32.ShowWindow(h, SW_MAXIMIZE)
            ok = _wait(lambda: user32.IsZoomed(h) and not user32.IsIconic(h), 1.5)
            if ok:
                self._front(w)
            return ok, f"Maximized {name} (verified)." if ok else f"{name} did not maximize."
        if k == "full":
            return self.full(w, op)
        if k == "restore":
            was_min = bool(user32.IsIconic(h))
            if not was_min and not user32.IsZoomed(h):
                self._front(w)
                return True, f"{name} is already in a normal window."
            self.check()
            user32.ShowWindow(h, SW_RESTORE)
            ok = _wait(lambda: not user32.IsIconic(h) and (was_min or not user32.IsZoomed(h)), 1.5)
            if ok:
                self._front(w)
            return ok, f"Restored {name} (verified)." if ok else f"{name} did not restore."
        if k == "focus":
            ok = self._front(w)
            return ok, f"{name} is in front (verified)." if ok else f"{name} would not come to the front."
        if k == "close":
            if not whole(op.text or f"close {op.target}", w):
                tabs = self.tabs_of(w)
                if tabs is None:
                    return False, f"I couldn't read the tabs of {name}, so nothing was closed."
                if len(tabs) > 1 or tabs and w.exe in L.BROWSER_EXES:
                    return self.close_one(Op("close_tab", target="browser", text=op.text), w)
            return self.close_window(w)
        if k == "move":
            return self.move_to_monitor(w, op.arg)
        if k == "snap":
            return self.snap(w, op.arg)
        if k == "scroll":
            return self.scroll(w, op.arg, op.amount)
        if k in ("back", "forward") and w.exe not in L.BROWSER_EXES:
            from . import intent, parity

            before = intent.locations(parity.scan(w) or [])
            if not before or not self._front(w):
                return False, "I could not verify a location in the current window."
            self._keys_to(w, 0x12, 0x25 if k == "back" else 0x27)

            def changed():
                self.check()
                if user32.GetForegroundWindow() != w.hwnd:
                    return False
                now = intent.locations(parity.scan(w) or [])
                return bool(now and before != now)

            ok = _wait(changed, 2)
            return ok, "Verified a location change." if ok else "I could not verify a location change."
        return self.browser(op, w)

    # -- window operations
    @staticmethod
    def _away(h: int) -> None:
        """An app that hangs would keep ShowWindow waiting."""
        (user32.ShowWindowAsync if user32.IsHungAppWindow(h) else user32.ShowWindow)(h, SW_MINIMIZE)

    def minimize_all(self) -> tuple[bool, str]:
        wins = [w for w in self.desk.windows() if not user32.IsIconic(w.hwnd) and not self._refuse(w, "minimize")]
        for w in wins:
            self.check()
            self._away(w.hwnd)
        ok = _wait(lambda: all(user32.IsIconic(w.hwnd) or not user32.IsWindow(w.hwnd) for w in wins), 2.0)
        left = [display_name(w) for w in wins if user32.IsWindow(w.hwnd) and not user32.IsIconic(w.hwnd)]
        if locked := [display_name(w) for w in wins if display_name(w) in left and wu.is_elevated(w.pid)]:
            return (
                False,
                f"{locked[0]} runs as administrator, so I can't move it away. The other windows are minimized. Say “switch to” and an app.",
            )
        if ok:
            return True, f"Minimized {len(wins)} window{'s' if len(wins) != 1 else ''} (verified)."
        return False, "Some windows stayed open: " + ", ".join(left[:4]) + "."

    def tabs_of(self, w: wu.Window) -> list | None:
        """The tabs of a window that can be closed one by one: (name, place, whether it is in front). A browser has them, an editor, the file
        manager. [] when there are none, None when that cannot be told."""
        if w.exe in L.BROWSER_EXES:
            from . import browser_actions as B

            try:
                return B.tabs(w) or []
            except (OSError, ValueError, TimeoutError):
                return None
        from .names import BUTTON, TAB

        rows = self._rows(w)
        shuts = [r["rect"] for r in rows if r["kind"] == BUTTON and SHUTS_ONE.match(r["title"])]

        def on(b, t):
            return t[0] <= b[0] + b[2] / 2 <= t[0] + t[2] and t[1] <= b[1] + b[3] / 2 <= t[1] + t[3]

        return [
            (r["title"], r["rect"], bool(r.get("selected")))
            for r in rows
            if r["kind"] == TAB and any(on(b, r["rect"]) for b in shuts)
        ]

    def close_one(self, op: Op, w: wu.Window) -> tuple[bool, str]:
        """The tab in front, or the one that is named. The window itself stays."""
        if w.exe in L.BROWSER_EXES:
            return self.browser(op, w)
        name, tabs = display_name(w), self.tabs_of(w) or []
        if not self._front(w):
            return False, f"{name} would not come to the front."
        seen = {_plain(r["title"]) for r in self._rows(w)}
        self.check()
        self._keys_to(w, VK_CONTROL, ord("W"))
        if _wait(lambda: not user32.IsWindow(w.hwnd) or len(self.tabs_of(w) or tabs) < len(tabs), 2.0, 0.1):
            return True, f"Closed the tab in {name} (verified)."
        text, buttons = self._asks([r for r in self._rows(w) if _plain(r["title"]) not in seen], _ANSWERS)
        if 1 < len(buttons) <= 5:
            raise Asked(_question(name, text, buttons))
        return False, "I couldn't verify that the tab closed. I didn't press the shortcut again."

    def last_tab(self, w, label, guard, chord) -> tuple[bool, str]:
        """With its last tab the whole browser would be gone, and nobody asked for that. So there is an empty tab first."""
        from . import browser_actions as B

        if re.match(r"(?:new tab|neuer tab|nouvel onglet|nueva pestaña|nova guia)\b", label, re.I):
            return True, "Only an empty tab is left."

        def tabs():
            try:
                return B.tabs(w) or []
            except (OSError, ValueError, TimeoutError):
                return []

        guard()
        chord(VK_CONTROL, ord("T"))
        if not _wait(lambda: len(tabs()) == 2, 2.5, 0.08):
            return False, "I couldn't open an empty tab first, so nothing was closed."
        guard()
        chord(VK_CONTROL, ord("1"))
        if not _wait(lambda: any(t[2] and t[0] == label for t in tabs()), 1.5, 0.08):
            return False, "I couldn't go back to that tab, so nothing was closed."
        guard()
        chord(VK_CONTROL, ord("W"))
        ok = _wait(lambda: len(now := tabs()) == 1 and now[0][0] != label, 2.0, 0.08)
        return (
            ok,
            f'Closed the "{label[:50]}" tab. The browser stays open with an empty one (verified).'
            if ok
            else "I couldn't verify the tab closed. I didn't press the shortcut again.",
        )

    def close_window(self, w: wu.Window) -> tuple[bool, str]:
        if not self.allow_close:
            return False, "The request did not ask to close anything, so nothing was closed."
        name = display_name(w)
        h = w.hwnd
        before = {x.hwnd for x in wu.top_windows()}
        inside = w.exe not in L.BROWSER_EXES  # these ask in a second window, and their pages are long
        seen = {_plain(r["title"]) for r in self._rows(w)} if inside else ()
        self.check()
        user32.PostMessageW(h, WM_CLOSE, 0, 0)
        gone = _wait(lambda: not user32.IsWindow(h) or not user32.IsWindowVisible(h), 3.0)
        # Still there: did the app ask something (unsaved changes, close all tabs)? That choice is the user's.
        asking = [x for x in wu.top_windows() if x.hwnd not in before and x.pid == w.pid]
        owned = user32.GetWindow(h, 6)  # GW_ENABLEDPOPUP
        if owned and owned != h and not any(x.hwnd == owned for x in asking):
            asking += filter(None, [wu.info(owned)])
        for x in asking:
            text, buttons = self._asks(self._rows(x))
            if 0 < len(buttons) <= 5:
                raise Asked(_question(name, text, buttons))
        if asking or (owned and owned != h):
            return (
                False,
                f"{name} is asking a question before it closes (maybe about unsaved work). I left that choice to you.",
            )
        if gone:
            return True, f"Closed {name} (verified window disappearance)."
        # The new Notepad asks inside its own window.
        text, buttons = self._asks(
            [r for r in self._rows(w) if _plain(r["title"]) not in seen] if inside else [], _ANSWERS
        )
        if 1 < len(buttons) <= 5:
            raise Asked(_question(name, text, buttons))
        return False, f"Asked {name} to close, but its window is still open."

    @staticmethod
    def _rows(w: wu.Window) -> list[dict]:
        from . import names

        try:
            return names.visible(w)
        except (OSError, ValueError, TimeoutError):
            return []

    @staticmethod
    def _asks(rows: list[dict], known=None) -> tuple[str, list[str]]:
        """The words and the buttons of a question."""
        from .names import BUTTON, TEXT

        buttons = [
            r["title"].strip()
            for r in rows
            if r["kind"] == BUTTON
            and r["enabled"]
            and (plain := _plain(r["title"]))
            and plain not in _CAPTION
            and (not known or known.fullmatch(plain))
        ]
        said = dict.fromkeys(
            r["title"].strip()
            for r in rows
            if r["kind"] == TEXT and len(r["title"].strip()) > 3 and r["title"].strip() not in buttons
        )
        return " ".join(said)[:200].strip(), list(dict.fromkeys(buttons))

    def answer(self, app: str, button: str) -> tuple[bool, str]:
        """Press the button that the user named in the question of an app."""
        from . import names

        want = _plain(button)
        pick = lambda rows, area=None: next(
            (
                dict(r, fit=4, row=None)
                for r in rows
                if r["kind"] == names.BUTTON and r["enabled"] and _plain(r["title"]) == want
            ),
            None,
        )
        behind = False
        for w in [w for w in self.desk.windows() if display_name(w) == app]:
            for x in (*wu.popups(w), w):
                if self._refuse(x, "answer") or not pick(self._rows(x)):
                    continue
                self.check()
                if not wu.focus(x.hwnd, timeout=1.5):
                    behind = True  # it waits for its own question, which is another window
                    continue
                pressed = names.click(
                    button,
                    self.emit,
                    self.stopped,
                    ui_pid=self.desk.ui_pid,
                    pick=pick,
                    named_apps=(w.exe,),
                    agreed=True,
                )
                self.check()
                gone = _wait(
                    lambda: (
                        not user32.IsWindow(x.hwnd) or not user32.IsWindowVisible(x.hwnd) or not pick(self._rows(x))
                    ),
                    3.0,
                )
                if not pressed or not gone:
                    return False, f"I could not press “{button}” in {app}."
                return True, f"{app} stays open." if want == "cancel" else f"Pressed “{button}” in {app}."
        return (
            False,
            f"{app} would not come to the front, so I pressed nothing."
            if behind
            else f"The question of {app} is gone. I pressed nothing.",
        )

    def settings(self, page: str) -> tuple[bool, str]:
        """One page of Windows' settings. Needs no internet, so it is the way back to it."""
        name = PAGES[page][0]
        shown = lambda: next(
            (
                w
                for w in wu.top_windows()
                if w.exe == "systemsettings.exe"
                or w.exe == "applicationframehost.exe"
                and re.match(r"(?:settings|einstellungen)\b", w.title, re.I)
            ),
            None,
        )
        if not wu.shell_open("ms-settings:" + page) or not _wait(shown, 6.0):
            return False, f"Windows did not open the {name} settings."
        w = shown()
        self.desk.remember(w)
        return self._front(w), f"The {name} settings are open. Say “show numbers”" + (
            f", or “click {name}”." if page in _SWITCHES else ", or what to click."
        )

    def full(self, w: wu.Window, op: Op) -> tuple[bool, str]:
        """A video over the whole screen and back. Where there is none, "full screen" is about the window."""
        from . import onpage

        if not self._front(w):
            return False, f"{display_name(w)} would not come to the front."
        if op.arg == "on":
            if over := onpage.full(w, self.emit, self.stopped, ui_pid=self.desk.ui_pid, flight=self.flight):
                return over
            if re.search(rf"\b{_FILM}\b", op.text.lower()):
                return False, "I see no button for full screen here."
            return self.one(Op("maximize", target=op.target, text=op.text), Resolution(w, "current", 1.0))
        if not onpage._fills(w):
            if w.exe in L.BROWSER_EXES or not user32.IsZoomed(w.hwnd):
                return True, "Nothing fills the screen now."
            return self.one(Op("restore", target=op.target, text=op.text), Resolution(w, "current", 1.0))
        for key in (0x1B, 0x7A):  # Escape ends that of a video, F11 that of the browser itself
            self._keys_to(w, key)
            if _wait(lambda: not onpage._fills(w), 1.5):
                return True, "Left full screen."
        return False, "It still fills the screen."

    def move_to_monitor(self, w: wu.Window, which: str) -> tuple[bool, str]:
        mons = monitors()
        name = display_name(w)
        if len(mons) < 2:
            return False, "Only one monitor is connected."
        cur_h = monitor_of(w.hwnd)
        idx = next((i for i, m in enumerate(mons) if m["h"] == cur_h), 0)
        words = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1, "3": 2, "4": 3}
        if which in ("left",):
            j = max(0, idx - 1)
        elif which in ("right",):
            j = min(len(mons) - 1, idx + 1)
        elif which in ("primary", "main"):
            j = next((i for i, m in enumerate(mons) if m["primary"]), 0)
        elif which in words:
            j = min(words[which], len(mons) - 1)
        else:
            j = (idx + 1) % len(mons)
        if j == idx:
            return True, f"{name} is already on that monitor."
        src, dst = mons[idx]["work"], mons[j]["work"]
        was_max = bool(user32.IsZoomed(w.hwnd))
        if was_max or user32.IsIconic(w.hwnd):
            self.check()
            user32.ShowWindow(w.hwnd, SW_RESTORE)
            time.sleep(0.15)
        r = wintypes.RECT()
        user32.GetWindowRect(w.hwnd, ctypes.byref(r))
        width = min(r.right - r.left, dst[2] - dst[0])
        height = min(r.bottom - r.top, dst[3] - dst[1])
        fx = (r.left - src[0]) / max(1, (src[2] - src[0]))
        fy = (r.top - src[1]) / max(1, (src[3] - src[1]))
        x = int(dst[0] + fx * (dst[2] - dst[0]))
        y = int(dst[1] + fy * (dst[3] - dst[1]))
        x = max(dst[0], min(x, dst[2] - width))
        y = max(dst[1], min(y, dst[3] - height))
        self.check()
        user32.SetWindowPos(w.hwnd, None, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE)
        if was_max:
            self.check()
            user32.ShowWindow(w.hwnd, SW_MAXIMIZE)
        ok = _wait(lambda: monitor_of(w.hwnd) == mons[j]["h"], 1.5)
        if ok:
            self._front(w)
        return ok, f"Moved {name} to monitor {j + 1} (verified)." if ok else f"{name} did not move to monitor {j + 1}."

    def snap(self, w: wu.Window, side: str) -> tuple[bool, str]:
        name = display_name(w)
        mon = next((m for m in monitors() if m["h"] == monitor_of(w.hwnd)), None)
        if not mon:
            return False, "Couldn't read the monitor layout."
        l, t, r, b = mon["work"]
        half = (r - l) // 2
        x = l if side == "left" else l + half
        if user32.IsZoomed(w.hwnd) or user32.IsIconic(w.hwnd):
            self.check()
            user32.ShowWindow(w.hwnd, SW_RESTORE)
            time.sleep(0.15)
        self.check()
        user32.SetWindowPos(w.hwnd, None, x, t, half, b - t, SWP_NOZORDER)

        def placed():
            rr = wintypes.RECT()
            user32.GetWindowRect(w.hwnd, ctypes.byref(rr))
            return abs(rr.left - x) < 24 and abs((rr.right - rr.left) - half) < 40

        ok = _wait(placed, 1.2)
        if ok:
            self._front(w)
        return ok, f"Snapped {name} to the {side} half (verified)." if ok else f"{name} did not move to the {side}."

    def scroll(self, w: wu.Window, direction: str, amount: str) -> tuple[bool, str]:
        name = display_name(w)
        if not self._front(w):
            return False, f"{name} would not come to the front to scroll."

        def guard():
            self.check()
            if wu.foreground() != w:
                raise RuntimeError("The scrolling target changed.")

        got, msg = _uia_scroll(w, direction, amount or "page", guard)
        if got is False:
            return False, msg
        if got:
            return True, msg.replace("Scrolled", f"Scrolled {name}", 1) if msg.startswith("Scrolled") else msg
        # For wheel-only panes verify a common displacement of identifiable rows.
        rect = wu.window_rect(w.hwnd)
        cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2 + 30
        hit = wu.window_at(cx, cy)
        if not hit or hit.hwnd != w.hwnd:
            return False, f"Something covers {name}; nothing was scrolled."
        from . import parity, evidence

        guard()
        initial = parity.scan(w)
        shot = _grab(rect)
        self.check()
        if not wu.glide(cx, cy, should_stop=self.stopped):
            raise Stop()
        notches = {"bit": 2, "page": 5, "lot": 12, "top": -60, "bottom": 60}.get(amount or "page", 5)
        if amount not in ("top", "bottom"):
            notches = notches if direction == "down" else -notches
        if user32.GetForegroundWindow() != w.hwnd:
            return False, f"{name} lost focus; nothing was scrolled."
        guard()
        hit = wu.window_at(cx, cy)
        if not hit or hit.hwnd != w.hwnd:
            return False, "The scrolling target is covered."
        wheel(notches)
        time.sleep(0.35)
        guard()
        fresh = parity.scan(w)
        guard()
        from .eyes import differs

        if differs(shot, _grab(rect)):  # what the app says about itself is not everything: here it can be seen
            return True, f"Scrolled {name} {'to the ' + amount if amount in ('top', 'bottom') else direction}."
        if (
            initial
            and fresh
            and amount not in ("top", "bottom")
            and evidence.scrolled(initial, fresh, (cx, cy), direction)
        ):
            return True, f"Verified movement in {name}."
        if not initial or not fresh or initial != fresh:
            return False, "I could not verify scrolling in the intended pane."
        return False, f"{name} did not move; it may already be at the {'bottom' if direction == 'down' else 'top'}."

    # -- browser operations (shortcuts are the browser's own; results read from the tab strip)
    def browser(self, op: Op, w: wu.Window) -> tuple[bool, str]:
        from . import browser_actions as B

        name = display_name(w)
        if not self._front(w):
            return False, f"{name} would not come to the front."
        k = op.kind

        def guard():
            self.check()
            if user32.GetForegroundWindow() != w.hwnd:
                raise RuntimeError(f"{name} is no longer in front; stopped.")

        def chord(mod, vk):
            self._keys_to(w, mod, vk)

        def strip():
            try:
                return B.tabs(w)
            except (OSError, ValueError, TimeoutError):
                return None

        if k == "close_tab":
            try:
                ok, msg = self.close_tab(w, op.arg, guard, chord)
            except (OSError, ValueError, TimeoutError):
                return False, "I couldn't read the browser's tabs. Nothing closed."
            return ok, msg.replace(
                "Closed the active tab.", f"Closed the {op.arg + ' ' if op.arg else ''}tab (verified)."
            )
        if k == "close_others":
            return self.close_others(w, op.arg, guard, strip)
        before = strip()
        active = [t for t in (before or []) if t[2]]
        if k == "new_tab":
            title0 = wu.info(w.hwnd).title
            self._keys_to(w, VK_CONTROL, ord("T"))

            def opened():
                s = strip()
                if s is not None and before is not None and len(s) == len(before) + 1:
                    return True
                now = (wu.info(w.hwnd).title or "").lower()
                return "new tab" in now and now != title0.lower()

            ok = _wait(opened, 2.0, 0.1)
            return ok, "Opened a new tab (verified)." if ok else "Pressed Ctrl+T, but no new tab showed up."
        if k in ("next_tab", "prev_tab"):
            if not before or len(before) < 2:
                return False, "There is only one tab."
            self._keys_to(w, VK_CONTROL, VK_NEXT if k == "next_tab" else VK_PRIOR)
            ok = _wait(lambda: (s := strip()) is not None and [t for t in s if t[2]] != active, 1.5, 0.1)
            now = [t for t in (strip() or []) if t[2]]
            label = now[0][0] if now else "the tab"
            return ok, f"Switched to {label} (verified)." if ok else "The active tab did not change."
        if k == "reopen_tab":
            self._keys_to(w, VK_CONTROL, VK_SHIFT, ord("T"))
            ok = _wait(
                lambda: (s := strip()) is not None and before is not None and len(s) == len(before) + 1, 2.0, 0.1
            )
            return ok, "Reopened the last closed tab (verified)." if ok else "No closed tab came back."
        if k == "select_tab":
            if not before:
                return False, "I couldn't read the browser's tabs."
            scored = sorted(
                (
                    (max(similarity(op.arg, t[0]), similarity(op.arg, (_title_parts(t[0]) or [""])[0])), t)
                    for t in before
                ),
                key=lambda x: -x[0],
            )
            if not scored or scored[0][0] < 0.6 or (len(scored) > 1 and scored[0][0] - scored[1][0] < 0.1):
                names = ", ".join(t[0][:30] for t in before[:6])
                return False, f'No single tab matches "{op.arg}". Open tabs: {names}.'
            target = scored[0][1]
            if target[2]:
                return True, f"{target[0][:60]} is already the active tab."
            ok = self.select_tab(w, target, guard)
            return ok, f"Switched to {target[0][:60]} (verified)." if ok else "That tab didn't become active."
        if k in ("back", "forward"):
            title0 = wu.info(w.hwnd).title
            from . import media

            addr0 = media.address(w)
            self._keys_to(w, VK_MENU, VK_LEFT if k == "back" else VK_RIGHT)
            ok = _wait(
                lambda: (
                    (wu.info(w.hwnd).title != title0) or (addr0 is not None and media.address(w) not in (None, addr0))
                ),
                2.5,
                0.15,
            )
            return ok, (
                f"Went {k} a page (verified)." if ok else f"The page didn't change; there may be nothing to go {k} to."
            )
        return False, "Unknown browser action."

    def close_others(self, w, name, guard, strip) -> tuple[bool, str]:
        """Only one tab stays: the one that is named, else the one in front. The others are closed by their own buttons, all in a tenth of a second."""
        from . import uia

        tabs = strip()
        if not tabs:
            return False, "I couldn't read the browser's tabs. Nothing closed."
        keep, count = (
            next((t for t in tabs if t[2]), None),
            dict(first=1, second=2, third=3, fourth=4, fifth=5, last=len(tabs)).get(name, 0),
        )
        if 0 < count <= len(tabs):
            keep = tabs[count - 1]
        elif name:
            scored = sorted(
                (
                    (
                        max(similarity(name, t[0]), max((similarity(name, p) for p in _title_parts(t[0])), default=0)),
                        t[2],
                        t,
                    )
                    for t in tabs
                ),
                key=lambda x: (-x[0], not x[1]),
            )
            if scored[0][0] < 0.6:
                return (
                    False,
                    f'No tab here matches "{name}", so I closed nothing. Open tabs: {", ".join(t[0][:30] for t in tabs[:6])}.',
                )
            keep = scored[0][2]
        if not keep:
            return False, "I couldn't tell which tab is active. Nothing closed."
        if len(tabs) == 1:
            return True, f"“{keep[0][:50]}” is the only tab already."
        if not keep[2]:
            if not self.select_tab(w, keep, guard):
                return False, "The tab that should stay could not be selected. Nothing closed."
            tabs = strip() or []
            keep = next((t for t in tabs if t[2]), None)
            if not keep:
                return False, "I couldn't tell which tab is active. Nothing closed."
        kept = [False]

        def goes(title):
            if not kept[0] and re.split(r" - Memory usage", title, flags=re.I)[0] == keep[0]:
                kept[0] = True  # of two with the same name one stays
                return False
            return True

        guard()
        try:
            uia.close_tabs(w, goes, guard)
        except (OSError, ValueError):
            return False, "The browser did not let me press the buttons of its tabs."
        end, left = time.monotonic() + 8, 0
        while time.monotonic() < end and len(now := strip() or tabs) > 1:
            self.check()
            front = wu.foreground()
            if (
                front and front.hwnd != w.hwnd and front.pid == w.pid and _LEAVE.search(front.title)
            ):  # “Leave site?”: they want all of them closed
                try:
                    stay = next(
                        r for r in uia.on_screen(front) if r["kind"] == 50000 and _LEAVES.match(r["title"].strip())
                    )
                    left += uia.press(front, stay["kind"], stay["title"], stay["rect"])
                except (StopIteration, OSError, ValueError):
                    break
            time.sleep(0.12)
        now = strip() or tabs
        if len(now) > 1:
            return (
                False,
                f"{len(tabs) - len(now)} tabs are closed, and {len(now)} are still open: {', '.join(t[0][:30] for t in now[:6])}.",
            )
        return (
            True,
            f"Closed {len(tabs) - 1} tab{'s' * (len(tabs) > 2)}. Only “{now[0][0][:50]}” is open now (verified).",
        )

    def close_tab(self, w, name, guard, chord) -> tuple[bool, str]:
        from . import browser_actions as B

        tabs = B.tabs(w)
        if not tabs:
            return False, "I couldn't read the browser's tabs. Nothing closed."
        active = [t for t in tabs if t[2]]
        if name:
            scored = sorted(
                (
                    (max(similarity(name, t[0]), max((similarity(name, p) for p in _title_parts(t[0])), default=0)), t)
                    for t in tabs
                ),
                key=lambda x: -x[0],
            )
            best = scored[0]
            if best[0] < 0.6 or (len(scored) > 1 and scored[1][0] >= best[0] - 0.05 and scored[1][1][0] != best[1][0]):
                return False, f'No single tab matches "{name}". Nothing closed.'
            if not best[1][2]:
                if not self.select_tab(w, best[1], guard):
                    return False, "The requested tab could not be selected. Nothing closed."
                tabs = B.tabs(w)
                active = [t for t in tabs if t[2]]
            if len(active) != 1 or active[0][0] != best[1][0]:
                return False, "The active tab doesn't match the requested tab. Nothing closed."
        if len(active) != 1:
            return False, "I couldn't tell which tab is active. Nothing closed."
        label = active[0][0]
        if len(tabs) < 2:
            return self.last_tab(w, label, guard, chord)
        guard()
        chord(VK_CONTROL, ord("W"))
        ok = _wait(
            lambda: (
                (s := B.tabs(w)) is not None
                and len(s) == len(tabs) - 1
                and sum(t[0] == label for t in s) < sum(t[0] == label for t in tabs)
            ),
            2.0,
            0.08,
        )
        if ok:
            return True, f'Closed the "{label[:50]}" tab (verified).'
        return False, "I couldn't verify the tab closed. I didn't press the shortcut again."

    def select_tab(self, w, target, guard) -> bool:
        from . import browser_actions as B
        from . import uia

        label, rect, _ = target

        def choose(e, el):
            if e["layer"] is not None or e["role"] != "AXTab" or e["rect"] != rect or not e["enabled"]:
                return False
            if re.split(r" - Memory usage", e["title"], flags=re.I)[0] != label:
                return False
            pattern = uia.interface(el, 16, (uia.I,), 10010)  # SelectionItem
            if not pattern:
                return False
            try:
                guard()
                uia.call(pattern, 3)
                return True
            finally:
                uia.release(pattern)

        try:
            if not uia.inspect(w, table=True, documents=True, chrome_only=True, visit=choose)[2]:
                return False
        except (OSError, ValueError, TimeoutError):
            return False
        return _wait(lambda: any(t[2] and t[0] == label for t in (B.tabs(w) or [])), 1.2, 0.08)


# ----------------------------------------------------------------------------- for the planner
PLANNER_LINE = (
    'open "minimize ChatGPT" / open "close tab" / open "scroll down" / open "switch to Notepad"  '
    "(window control for any app: minimize, maximize, restore, close, switch to, scroll, "
    "new/next/close tab, move to other monitor)\n"
)
CLOSE_WORDS = re.compile(r"\b(close|quit|exit|shut|kill|terminate|dismiss)\b", re.I)


def planner_action(text: str, task: str, emit, stopped, *, ui_pid: int = 0, focus_hwnd: int = 0) -> dict | None:
    """Run an `open "..."` line from the planner when it is a desktop operation. Returns None when
    the text is not one (the caller then opens an app or site as before). Closing is allowed only
    when the user's own request asked to close something."""
    ops = parse(text)
    if not ops or len(ops) != 1:
        return None
    r = Runner(
        emit,
        stopped,
        ui_pid=ui_pid,
        focus_hwnd=focus_hwnd,
        allow_close=bool(CLOSE_WORDS.search(task or "")),
        strict=True,
    )
    if ops[0].kind in ("close", "close_tab") and not r.allow_close:
        return {"status": "failed", "summary": "refused: the user did not ask to close anything"}
    res = r.run(ops)
    if res["status"] == "asked":
        res["status"] = "failed"
    return res


# ----------------------------------------------------------------------------- unclear requests
ACTION = re.compile(
    r"^(?:open|close|quit|exit|play|pause|resume|stop|search|find|look|type|write|enter|click|press|scroll|"
    r"minimi[sz]e|maximi[sz]e|restore|go|switch|show|bring|move|snap|send|reply|forward|download|save|copy|paste|"
    r"cut|undo|redo|select|delete|remove|calculate|compute|read|tell|what|what's|whats|how|why|who|when|where|"
    r"which|is|are|can|could|do|does|summari[sz]e|explain|describe|check|help|make|create|add|refresh|reload|"
    r"next|previous|back|zoom|mute|unmute|turn|set|change|drag|fill|launch|start|run|new|skip|rename|sort|"
    r"translate|write|draft|compose|email|mail|call|book|watch|listen|navigate|visit|focus|activate|hide|"
    r"reopen|print|share|upload|attach|install|uninstall|lock|log|sign)\b",
    re.I,
)
GREETING = re.compile(
    r"(?:hi|hello|hey|hey there|hiya|good (?:morning|afternoon|evening)|thanks|thank you|"
    r"thanks a lot|cool|nice|great|ok|okay|yes|no|yeah|nope|hmm+|um+|uh+)",
    re.I,
)
CLARIFY_PREFIX = 'I heard "'


def starts_request(text: str) -> bool:
    """Recognize a fresh instruction while preserving short clarification answers."""
    request = clean(text)
    if not request or not ACTION.match(request):
        return False
    return len(request.split()) > 1 or request.casefold() in {
        "back",
        "pause",
        "resume",
        "refresh",
        "reload",
        "undo",
        "redo",
    }


def unclear(text: str) -> tuple[str, str] | None:
    """A short utterance with no request in it (often a stray or misheard phrase): reply instead of
    letting the planner guess an action. Returns (status, message) or None."""
    if "\n" in text:
        return None
    t = clean(text)
    raw = (text or "").strip().rstrip("?.! ")
    if not t:
        if GREETING.fullmatch(raw or "") or not raw:
            return "done", "Hi! What would you like me to do?"
        return None
    if GREETING.fullmatch(t):
        return "done", "Hi! What would you like me to do?"
    words = re.findall(r"[\w']+", t)
    if (
        len(words) <= 2
        and not ACTION.match(t)
        and not L.resolve_app(t)
        and not L.resolve_url(t)
        and _norm(t) not in L.SITES
    ):
        return "asked", f'{CLARIFY_PREFIX}{t}". What would you like me to do?'
    return None
