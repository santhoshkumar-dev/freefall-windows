"""Win32 helpers for Freefall Drive on Windows (ctypes only, no new dependencies).

Everything works in physical pixels: the process is per-monitor DPI aware v2
(freefall._win32.ensure_dpi_aware), so window rects, monitor rects, the cursor
and SendInput share one coordinate space on any scaling and any monitor layout.
"""

from __future__ import annotations

import ctypes
import math
import os
import re
import struct
import time
from ctypes import wintypes
from dataclasses import dataclass

from freefall._win32 import OUR_TAG, ensure_dpi_aware

ensure_dpi_aware()

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumChildWindows.argtypes = [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindow.restype = wintypes.HWND
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = LRESULT
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.GetUserObjectInformationW.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
shell32.ShellExecuteW.argtypes = [
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    ctypes.c_int,
]
shell32.ShellExecuteW.restype = wintypes.HINSTANCE

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MONITOR_DEFAULTTONEAREST = 2
GA_ROOT = 2
DWMWA_CLOAKED = 14
DWMWA_EXTENDED_FRAME_BOUNDS = 9
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
SMTO_ABORTIFHUNG = 0x0002
SW_RESTORE = 9
SW_SHOWNORMAL = 1


@dataclass
class Window:
    hwnd: int
    title: str
    cls: str
    pid: int
    exe: str  # lower-case file name, e.g. "msedge.exe"
    rect: tuple[int, int, int, int]  # left, top, right, bottom (physical px)

    @property
    def app(self) -> str:
        return self.exe[:-4] if self.exe.endswith(".exe") else self.exe


def _text(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 255)
    return buf.value


def pid_of(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def exe_of(pid: int) -> str:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def is_elevated(pid: int) -> bool | None:
    """True when the process runs elevated (input to it is blocked by UIPI)."""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return None
        elev = wintypes.DWORD()
        ret = wintypes.DWORD()
        ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(elev), 4, ctypes.byref(ret))  # TokenElevation
        return bool(elev.value) if ok else None
    finally:
        if token:
            kernel32.CloseHandle(token)
        kernel32.CloseHandle(h)


def _cloaked(hwnd) -> bool:
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(v), 4)
    return bool(v.value)


def window_rect(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    if (
        dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
        )
        != 0
    ):
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def info(hwnd) -> Window | None:
    if not hwnd:
        return None
    pid = pid_of(hwnd)
    return Window(int(hwnd), _text(hwnd), _class(hwnd), pid, exe_of(pid), window_rect(hwnd))


HIDDEN: set[int] = set()  # windows a benchmark must not see or touch. Always empty in ordinary use


def top_windows() -> list[Window]:
    """Visible, uncloaked, titled top-level windows in Z order (front first)."""
    found: list[Window] = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or _cloaked(hwnd):
            return True
        if user32.GetWindow(hwnd, 4) or hwnd in HIDDEN:  # GW_OWNER: skip owned tool windows
            return True
        title = _text(hwnd)
        if not title:
            return True
        w = info(hwnd)
        if w and (user32.IsIconic(hwnd) or (w.rect[2] - w.rect[0] > 40 and w.rect[3] - w.rect[1] > 40)):
            found.append(w)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def foreground() -> Window | None:
    h = user32.GetForegroundWindow()
    h = h and user32.GetAncestor(h, GA_ROOT) or h
    return info(h) if h and h not in HIDDEN else None


def windows_of(exe: str) -> list[Window]:
    exe = exe.lower()
    if not exe.endswith(".exe"):
        exe += ".exe"
    return [w for w in top_windows() if w.exe == exe]


def last_used(wins: list[Window]) -> Window | None:
    """The window a person means by an app's name: the one in front, else the one used last.
    `wins` is in Z order (front first). Minimised and sign-in windows are the last choice."""
    front = user32.GetForegroundWindow()
    return min(
        wins,
        key=lambda w: (w.hwnd != front, bool(AUTH_TITLE.search(w.title)), bool(user32.IsIconic(w.hwnd))),
        default=None,
    )


# --- input (tagged so the Esc/takeover hook knows it is ours) -----------------

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000
KEYEVENTF_KEYUP, KEYEVENTF_EXTENDEDKEY = 0x0002, 0x0001


class _MI(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KI(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HI(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", _MI), ("ki", _KI), ("hi", _HI)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]


# One task per host process. Never suppress an input release on cancellation.
cancelled = lambda: False


def _send(items: list[_INPUT]) -> bool:
    if cancelled() and not all(
        (i.type == INPUT_KEYBOARD and i.ki.dwFlags & KEYEVENTF_KEYUP)
        or (i.type == INPUT_MOUSE and i.mi.dwFlags in (4, 16, 64))
        for i in items
    ):
        raise RuntimeError("Stopped before input")
    arr = (_INPUT * len(items))(*items)
    return user32.SendInput(len(items), arr, ctypes.sizeof(_INPUT)) == len(items)


def virtual_screen() -> tuple[int, int, int, int]:
    m = user32.GetSystemMetrics
    return m(76), m(77), m(78), m(79)


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _move_input(x: float, y: float) -> _INPUT:
    left, top, w, h = virtual_screen()
    nx = max(0, min(65535, round((x - left) * 65535 / max(1, w - 1))))
    ny = max(0, min(65535, round((y - top) * 65535 / max(1, h - 1))))
    i = _INPUT()
    i.type = INPUT_MOUSE
    i.mi = _MI(nx, ny, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, OUR_TAG)
    return i


last_glide = None


def glide(
    x: float, y: float, *, speed_px_s: float = 2600.0, min_s: float = 0.12, max_s: float = 0.45, should_stop=None
) -> bool:
    """Move the real cursor visibly to (x, y) along an eased path.

    Returns False if stopped, if Windows refused the input, or if the cursor is not
    where it was sent. last_glide holds what the OS cursor actually did."""
    global last_glide
    sx, sy = cursor()
    dist = math.hypot(x - sx, y - sy)
    trace = last_glide = dict(start=(sx, sy), target=(round(x), round(y)), path=[], sent=True, landed=None)

    def arrive():
        # SendInput is asynchronous: give the cursor a moment to reach the last point.
        end = time.perf_counter() + 0.1
        while True:
            at = trace["landed"] = cursor()
            if math.hypot(at[0] - x, at[1] - y) <= 3:
                return True
            if time.perf_counter() > end:
                return False
            time.sleep(0.005)

    if dist < 2:
        trace["sent"] = _send([_move_input(x, y)])
        return trace["sent"] and arrive()
    dur = max(min_s, min(max_s, dist / speed_px_s))
    steps = max(6, int(dur / 0.008))
    t0 = time.perf_counter()
    for i in range(1, steps + 1):
        if should_stop and should_stop():
            return False
        f = i / steps
        e = 1 - (1 - f) ** 3  # ease-out cubic
        if not _send([_move_input(sx + (x - sx) * e, sy + (y - sy) * e)]):
            trace["sent"] = False
            return False
        at = cursor()
        if not trace["path"] or trace["path"][-1] != at:
            trace["path"].append(at)
        target = t0 + dur * f
        delay = target - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
    return arrive()


def chord(vk_mod: int, vk: int) -> bool:
    """Tagged modifier+key (e.g. Ctrl+A): mod down, key down, key up, mod up."""
    items = []
    for code, up in ((vk_mod, False), (vk, False), (vk, True), (vk_mod, True)):
        i = _INPUT()
        i.type = INPUT_KEYBOARD
        i.ki = _KI(code, user32.MapVirtualKeyW(code, 0) & 0xFF, KEYEVENTF_KEYUP if up else 0, 0, OUR_TAG)
        items.append(i)
    return _send(items)


def left_click() -> bool:
    """Tagged left button down + up at the current cursor position (our own input, never counted as the user's)."""
    items = []
    for flag in (0x0002, 0x0004):  # LEFTDOWN, LEFTUP
        i = _INPUT()
        i.type = INPUT_MOUSE
        i.mi = _MI(0, 0, 0, flag, 0, OUR_TAG)
        items.append(i)
    ok = _send(items[:1])
    time.sleep(0.04)
    return _send(items[1:]) and ok


def _button(flag: int) -> bool:
    i = _INPUT()
    i.type = INPUT_MOUSE
    i.mi = _MI(0, 0, 0, flag, 0, OUR_TAG)
    return _send([i])


def right_click() -> bool:
    ok = _button(0x0008)
    time.sleep(0.04)
    return _button(0x0010) and ok


def drag(start, end, should_stop=None) -> bool:
    """Press at one place, move to another, let go. The button is released whatever happens."""
    if not glide(*start, should_stop=should_stop):
        return False
    _button(0x0002)
    try:
        time.sleep(0.12)
        near = start[0] + (8 if end[0] >= start[0] else -8), start[1] + (8 if end[1] >= start[1] else -8)
        moved = glide(*near, should_stop=should_stop) and glide(
            *end, speed_px_s=1200, min_s=0.35, max_s=1.2, should_stop=should_stop
        )
        time.sleep(0.15)  # a list needs a moment to show where it would drop
        return moved
    finally:
        _button(0x0004)


def trace(points, should_stop=None) -> bool:
    """Press at the first place, follow the path, let go at the last one: a line in a paint program. The button is released whatever happens."""
    if not glide(*points[0], should_stop=should_stop):
        return False
    _button(0x0002)
    try:
        time.sleep(0.06)
        return all(
            glide(*point, speed_px_s=1500, min_s=0.02, max_s=0.5, should_stop=should_stop) for point in points[1:]
        )
    finally:
        time.sleep(0.05)
        _button(0x0004)


class _Bar(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("edge", wintypes.UINT),
        ("rect", wintypes.RECT),
        ("param", wintypes.LPARAM),
    ]


def taskbar() -> tuple[Window | None, int, bool]:
    """(the taskbar, its edge of the screen: 0 left, 1 top, 2 right, 3 bottom, whether it hides itself)"""
    one = _Bar()
    one.size = ctypes.sizeof(one)
    ask = ctypes.windll.shell32.SHAppBarMessage
    ask.restype = ctypes.c_size_t
    hides = bool(ask(4, ctypes.byref(one)) & 1)  # ABM_GETSTATE
    edge = one.edge if ask(5, ctypes.byref(one)) else 3  # ABM_GETTASKBARPOS
    return info(user32.FindWindowW("Shell_TrayWnd", None)), edge, hides


def dialog_folder(front: Window) -> str:
    """The folder that an open or save dialog of Windows shows, "" without one. It stands behind "Address: "."""
    found: list[str] = []

    def cb(hwnd, _):
        if _class(hwnd) == "ToolbarWindow32" and ": " in (text := _text(hwnd)):
            found.append(text.split(": ", 1)[1])
        return True

    for box in [w for w in (front, *popups(front)) if w.cls == "#32770"]:
        user32.EnumChildWindows(box.hwnd, WNDENUMPROC(cb), 0)
    return found[0].rstrip("\\").rsplit("\\", 1)[-1] if found else ""


def popups(front: Window) -> list[Window]:
    """Menus, lists and small windows that `front` has opened, front first."""
    found: list[Window] = []

    def cb(hwnd, _):
        if (
            hwnd != front.hwnd
            and user32.IsWindowVisible(hwnd)
            and pid_of(hwnd) == front.pid
            and not _cloaked(hwnd)
            and hwnd not in HIDDEN
        ):
            w = Window(int(hwnd), _text(hwnd), _class(hwnd), front.pid, front.exe, window_rect(hwnd))
            if (
                w.rect[2] - w.rect[0] > 20
                and w.rect[3] - w.rect[1] > 12
                and "tooltip" not in w.cls.lower()
                and part_of(w, front)
            ):
                found.append(w)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def _key(vk: int, up: bool) -> _INPUT:
    ext = KEYEVENTF_EXTENDEDKEY if vk in (0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x5B, 0x5C) else 0
    item = _INPUT()
    item.type = INPUT_KEYBOARD
    item.ki = _KI(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, ext | (KEYEVENTF_KEYUP if up else 0), 0, OUR_TAG)
    return item


def key_tap(vk: int, *, up_only: bool = False) -> None:
    _send([_key(vk, up) for up in ((True,) if up_only else (False, True))])


def release_modifiers() -> None:
    """Key-up for every modifier and mouse button that reads as down: a last-resort cleanup."""
    for vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            key_tap(vk, up_only=True)
    for vk, flag in ((0x01, 0x0004), (0x02, 0x0010), (0x04, 0x0040)):  # L/R/M button up
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = _INPUT()
            i.type = INPUT_MOUSE
            i.mi = _MI(0, 0, 0, flag, 0, OUR_TAG)
            _send([i])


_products: dict[str, str] = {}


def _image(pid: int) -> str:
    """The whole path of a program."""
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(h)


def product(pid: int) -> str:
    """What the maker calls this program: "DaVinci Resolve" for resolve.exe. "" when it says nothing of use."""
    path = _image(pid)
    if not path:
        return ""
    if path not in _products:
        _products[path] = _told_by(path)
    return _products[path]


def _told_by(path: str) -> str:
    ver, name = ctypes.WinDLL("version"), ""
    size = ver.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size or 1)
    at, length = ctypes.c_void_p(), ctypes.c_uint()
    if (
        not size
        or not ver.GetFileVersionInfoW(path, 0, size, data)
        or not ver.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(at), ctypes.byref(length))
        or length.value < 4
    ):
        return ""
    lang, code = (ctypes.c_uint16 * 2).from_address(at.value)
    for field in ("FileDescription", "ProductName"):
        if (
            ver.VerQueryValueW(
                data, f"\\StringFileInfo\\{lang:04x}{code:04x}\\{field}", ctypes.byref(at), ctypes.byref(length)
            )
            and length.value
        ):
            name = re.sub(r"\s*(?:[®™©]|\((?:R|TM|C)\)|\.exe$)", "", ctypes.wstring_at(at.value), flags=re.I).strip()
            if 1 < len(name) < 40 and not HOST.search(name):
                return name
    return ""


# Such a program shows the apps of others, and its own name says nothing about them
HOST = re.compile(
    r"^(?:electron|java\b.*|openjdk.*|python.*|application frame host|microsoft windows.*|windows explorer|setup.*|installer|.* host(?: process)?)$",
    re.I,
)


def is_tool(hwnd: int) -> bool:
    """A palette or a panel that the taskbar does not show either."""
    style = user32.GetWindowLongW(hwnd, -20)
    return bool(style & 0x80 and not style & 0x40000)


def minimised(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def put_away(hwnd: int) -> bool:
    """Minimise a window, and see whether it is gone. An app that hangs is not waited for."""
    if cancelled():
        return False
    (user32.ShowWindowAsync if user32.IsHungAppWindow(hwnd) else user32.ShowWindow)(hwnd, 6)
    end = time.monotonic() + 1.5
    while not (gone := minimised(hwnd) or not user32.IsWindowVisible(hwnd)) and time.monotonic() < end:
        time.sleep(0.02)
    return gone


OVERLAY = {"XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "TaskListThumbnailWnd", "ForegroundStaging"}
OVERLAY_EXES = {"startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe", "shellexperiencehost.exe"}


def shell_over() -> bool:
    """Whether something of Windows itself lies over the windows and holds the keyboard: the task view, Start, the search, a list of the taskbar."""
    front = info(user32.GetForegroundWindow())
    return bool(front and (front.cls in OVERLAY or front.exe in OVERLAY_EXES))


def _is_front(hwnd: int) -> bool:
    fg = user32.GetForegroundWindow()
    return bool(fg) and (fg == hwnd or user32.GetAncestor(fg, GA_ROOT) == hwnd)


def focus(hwnd: int, timeout: float = 2.0) -> bool:
    """Bring a top-level window to the foreground (restoring it if minimised)."""
    if cancelled():
        return False
    if shell_over():  # nothing comes forward as long as that is there
        key_tap(0x1B)
        end = time.monotonic() + 0.4
        while shell_over() and time.monotonic() < end:
            time.sleep(0.02)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        end = time.monotonic() + 0.15
        while user32.IsIconic(hwnd) and time.monotonic() < end:
            time.sleep(0.01)
    end = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < end:
        if cancelled():
            return False
        if _is_front(hwnd) and not user32.IsIconic(hwnd):
            return True
        attempt += 1
        # A tagged Alt tap gives this process the right to set the foreground window. The key without a meaning
        # in between keeps Alt from opening the menu of the window that is left: it would take the next text typed there.
        _send([_key(0x12, False), _key(0xE8, False), _key(0xE8, True), _key(0x12, True)])
        if attempt > 1:
            # Fallback: share input state with the current foreground thread for one call.
            fg = user32.GetForegroundWindow()
            me = kernel32.GetCurrentThreadId()
            other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
            if other and other != me:
                user32.AttachThreadInput(me, other, True)
            user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else 5)  # SW_SHOW
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
            if other and other != me:
                user32.AttachThreadInput(me, other, False)
            if attempt > 2 and not _is_front(hwnd):
                user32.SwitchToThisWindow(hwnd, True)  # what alt+tab itself uses
        else:
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
        wait = time.monotonic() + 0.1
        while time.monotonic() < wait and not (_is_front(hwnd) and not user32.IsIconic(hwnd)):
            time.sleep(0.01)
    return _is_front(hwnd)


def shell_open(target: str, args: str | None = None) -> bool:
    if cancelled():
        return False
    r = shell32.ShellExecuteW(None, "open", target, args, None, SW_SHOWNORMAL)
    return (r or 0) > 32


def input_desktop() -> str:
    """Name of the desktop receiving input: "Default" normally, "Winlogon" on UAC / lock screens."""
    h = user32.OpenInputDesktop(0, False, 0x0001)  # DESKTOP_READOBJECTS
    if not h:
        return "Winlogon"  # cannot open it: the secure desktop is up
    try:
        buf = ctypes.create_unicode_buffer(256)
        need = wintypes.DWORD()
        user32.GetUserObjectInformationW(h, 2, buf, ctypes.sizeof(buf), ctypes.byref(need))  # UOI_NAME
        return buf.value or "Default"
    finally:
        user32.CloseDesktop(h)


def window_at(x: int, y: int) -> Window | None:
    h = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not h:
        return None
    return info(user32.GetAncestor(h, GA_ROOT) or h)


def floats(front: Window | None, own: int = 0) -> list[Window]:
    """The small windows that stay on top of `front`, front first: a film in its own little window, a call, a timer. They belong to nobody's
    work and lie over it. `own`: the process of Freefall itself."""
    if not front:
        return []
    l, t, r, b = monitor_rect_for(front.hwnd)
    room = max(1, (r - l) * (b - t))
    return [
        w
        for w in top_windows()
        if w.hwnd != front.hwnd
        and w.pid != own
        and not user32.IsIconic(w.hwnd)
        and user32.GetWindowLongW(w.hwnd, -20) & 8
        and (w.rect[2] - w.rect[0]) * (w.rect[3] - w.rect[1]) < 0.3 * room
        and min(w.rect[2], r) - max(w.rect[0], l) > 20
        and min(w.rect[3], b) - max(w.rect[1], t) > 20
    ]


def is_float(w: Window | None) -> bool:
    """Whether this window is such a small one that stays on top."""
    if not w or not user32.GetWindowLongW(w.hwnd, -20) & 8:
        return False
    l, t, r, b = monitor_rect_for(w.hwnd)
    return (w.rect[2] - w.rect[0]) * (w.rect[3] - w.rect[1]) < 0.3 * max(1, (r - l) * (b - t))


user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]


def bare_frame(w: Window) -> bool:
    """A window without a title bar. A dialog has one, a film in a little window has none."""
    return user32.GetWindowLongW(w.hwnd, -16) & 0x00C00000 != 0x00C00000


def put_at(w: Window, x: int, y: int) -> bool:
    """Move a window without giving it the keyboard."""
    return bool(user32.SetWindowPos(w.hwnd, None, int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010))


def part_of(under: Window | None, front: Window) -> bool:
    """The window at a point is `front`, or a menu or list that `front` has opened."""
    if not under or under.hwnd == front.hwnd:
        return bool(under)
    if under.pid != front.pid:
        return False
    owner = user32.GetWindow(under.hwnd, 4)
    if owner:
        return (user32.GetAncestor(owner, GA_ROOT) or owner) == front.hwnd
    style = user32.GetWindowLongW(under.hwnd, -16) & 0xFFFFFFFF
    return (
        bool(style & 0x80000000) and style & 0x00C00000 != 0x00C00000 and not under.title
    )  # a popup without a title bar


def monitor_rect_for(hwnd: int) -> tuple[int, int, int, int]:
    class MI(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = MI()
    mi.cbSize = ctypes.sizeof(MI)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcMonitor
    return r.left, r.top, r.right, r.bottom


def window_text_deep(hwnd: int, max_chars: int = 20000) -> str:
    """Text of edit-like child controls (Notepad's RichEdit / Edit), via WM_GETTEXT."""
    out: list[str] = []

    def cb(child, _):
        cls = _class(child)
        if "edit" in cls.lower():  # Edit, RichEdit50W, RichEditD2DPT
            n = ctypes.c_size_t()
            user32.SendMessageTimeoutW(child, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 500, ctypes.byref(n))
            size = min(int(n.value), max_chars) + 1
            buf = ctypes.create_unicode_buffer(size + 1)
            res = ctypes.c_size_t()
            user32.SendMessageTimeoutW(
                child,
                WM_GETTEXT,
                size,
                ctypes.cast(buf, ctypes.c_void_p).value,
                SMTO_ABORTIFHUNG,
                500,
                ctypes.byref(res),
            )
            if buf.value:
                out.append(buf.value)
        return True

    user32.EnumChildWindows(hwnd, WNDENUMPROC(cb), 0)
    return "\n".join(out)


# --- places Drive must never act -------------------------------------------------

# Credential, UAC, lock and security surfaces: never automated (they also often run
# on the secure desktop or elevated, where SendInput cannot reach anyway).
AI_CHAT_EXES = {"claude.exe", "chatgpt.exe"}  # typed text there becomes a prompt: only when the task names the app
PROTECTED_EXES = {
    "consent.exe",
    "credentialuibroker.exe",
    "logonui.exe",
    "lockapp.exe",
    "securityhealthsystray.exe",
    "securityhealthhost.exe",
    "windowsdefender.exe",
    "secedit.exe",
    "mmc.exe",
    "regedit.exe",
    "useraccountcontrolsettings.exe",
    "keepass.exe",
    "keepassxc.exe",
    "1password.exe",
    "bitwarden.exe",
}
PROTECTED_CLASSES = {"Credential Dialog Xaml Host", "#32770 Credential"}
# Shells: the model must never get a command line (no arbitrary command execution).
SHELL_EXES = {
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "wt.exe",
    "conhost.exe",
    "openconsole.exe",
    "wsl.exe",
    "bash.exe",
    "mintty.exe",
}

import re as _re

AUTH_TITLE = _re.compile(
    r"\b(sign[\s-]?in|log[\s-]?in|password|passcode|verify (it'?s|that it'?s) you|two[- ]step|2-?step|"
    r"authenticat\w*|credential\w*|windows security|user account control|payment details|enter payment|card details|security dialog)\b",
    _re.I,
)


# Codes that Windows gives no key. Some programs press one now and then to look busy or to get the focus.
EMPTY_KEYS = {
    0x07,
    0x0A,
    0x0B,
    0x0E,
    0x0F,
    *range(0x3A, 0x41),
    0x5E,
    *range(0x88, 0x90),
    *range(0x97, 0xA0),
    0xB8,
    0xB9,
    0xE0,
    0xE8,
    0xFC,
}


def ignore_empty_keys():
    """Such a key from a program is not the person taking over. Every real key still is, and so is every key with a meaning, whoever sends it."""
    from freefall.act import interrupt_win as hook

    if hasattr(hook.key_event, "all"):
        return
    every = hook.key_event

    def key_event(wparam, info):
        return None if info.flags & 0x10 and info.vkCode in EMPTY_KEYS else every(wparam, info)

    key_event.all = every
    hook.key_event = key_event


HANGS = 30  # seconds an app may be silent, as while it saves something big


def answers(hwnd, ms=300) -> bool:
    """Whether the app reacts at all. Windows itself calls it "not responding" only after five seconds."""
    out = ctypes.c_size_t()
    ctypes.set_last_error(0)
    if user32.SendMessageTimeoutW(hwnd, 0, 0, 0, SMTO_ABORTIFHUNG, ms, ctypes.byref(out)):
        return True
    return ctypes.get_last_error() != 1460 and not user32.IsHungAppWindow(hwnd)


def wait_for_app(hwnd, stopped, told) -> bool:
    """False when it still does not answer after HANGS seconds. `told` is called once, when there is something to wait for."""
    since = None
    while not answers(hwnd):
        if since is None:
            since = time.monotonic()
            told()
        if stopped() or time.monotonic() > since + HANGS:
            return False
        time.sleep(0.1)
    # Windows shows a picture of a silent app in a window of its own, class “Ghost”, and takes a moment to give the real one back.
    end = time.monotonic() + 4
    while (
        since is not None
        and time.monotonic() < end
        and not stopped()
        and _class(user32.GetForegroundWindow()) == "Ghost"
    ):
        time.sleep(0.1)
    return True


PERMITTED: set[str] = (
    set()
)  # programs that the user has opened to Freefall with a yes. It lasts until Freefall is closed
UNREACHABLE = {
    "consent.exe",
    "logonui.exe",
    "lockapp.exe",
}  # Windows lets no program work there, whatever anybody allows


def liftable(w: Window | None) -> str:
    """What the user should know before their yes opens this window to Freefall. "" when it is open already, or when no yes can open it."""
    if (
        not w
        or w.exe in PERMITTED
        or w.exe in UNREACHABLE
        or not (w.exe in SHELL_EXES or w.exe in PROTECTED_EXES or w.cls in PROTECTED_CLASSES)
        or is_elevated(w.pid)
    ):
        return ""
    return (
        "What is typed there runs on this PC"
        if w.exe in SHELL_EXES
        else "It guards passwords or the safety of this PC, and what stands there then goes to the AI"
    )


def protected_reason(w: Window | None) -> str | None:
    if w is None:
        return None
    if w.exe not in PERMITTED or w.exe in UNREACHABLE:
        if w.exe in PROTECTED_EXES or w.cls in PROTECTED_CLASSES:
            return f"{w.app} is a security or credential window; Freefall never operates it"
        if w.exe in SHELL_EXES:
            return f"{w.app} is a command shell; Drive never types into shells"
    el = is_elevated(w.pid)
    if el:
        return f"{w.app} runs as administrator; Windows (UIPI) blocks input to it and Freefall will not bypass UAC"
    return None


# What belongs to the desktop itself. Everything else with a title bar is a window to work in
DESKTOP = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "XamlExplorerHostIslandWindow",
    "Windows.UI.Core.CoreWindow",
    "ForegroundStaging",
    "MultitaskingViewFrame",
    "TaskListThumbnailWnd",
    "#32768",
}


def folder(w: Window | None) -> bool:
    """A window of the Explorer that somebody works in: a folder, or one of its dialogs, such as “Replace or skip files” or “Extract all”. Not the desktop or the taskbar."""
    return (
        bool(w)
        and w.exe == "explorer.exe"
        and w.cls not in DESKTOP
        and (
            w.cls in ("CabinetWClass", "ExploreWClass", "#32770", "OperationStatusWindow")
            or bool(w.title)
            and user32.GetWindowLongW(w.hwnd, -16) & 0x00C00000 == 0x00C00000
        )
    )


gdi = ctypes.WinDLL("gdi32")
_I = ctypes.c_int
for _function, _result, _takes in (
    (user32.GetDC, wintypes.HDC, [wintypes.HWND]),
    (user32.ReleaseDC, _I, [wintypes.HWND, wintypes.HDC]),
    (gdi.CreateCompatibleDC, wintypes.HDC, [wintypes.HDC]),
    (gdi.CreateCompatibleBitmap, wintypes.HBITMAP, [wintypes.HDC, _I, _I]),
    (gdi.SelectObject, wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
    (gdi.SetStretchBltMode, _I, [wintypes.HDC, _I]),
    (gdi.StretchBlt, wintypes.BOOL, [wintypes.HDC, _I, _I, _I, _I, wintypes.HDC, _I, _I, _I, _I, wintypes.DWORD]),
    (
        gdi.GetDIBits,
        _I,
        [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT],
    ),
    (gdi.DeleteObject, wintypes.BOOL, [wintypes.HGDIOBJ]),
    (gdi.DeleteDC, wintypes.BOOL, [wintypes.HDC]),
):
    _function.restype, _function.argtypes = _result, _takes


def shrunk(rect, size):
    """A part of the screen, made smaller by Windows while it is copied: four bytes for each dot, from the top left on."""
    left, top, right, bottom = rect
    wide, high = size
    screen = user32.GetDC(None)
    if not screen:
        raise OSError("no screen")
    copy, dots = gdi.CreateCompatibleDC(screen), gdi.CreateCompatibleBitmap(screen, wide, high)
    try:
        if not copy or not dots:
            raise OSError("no room for a copy of the screen")
        before = gdi.SelectObject(copy, dots)
        gdi.SetStretchBltMode(copy, 3)  # the quick way: it leaves dots out
        good = gdi.StretchBlt(copy, 0, 0, wide, high, screen, left, top, right - left, bottom - top, 0x00CC0020)
        gdi.SelectObject(copy, before)
        head = struct.pack("<IiiHHIIiiII", 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0)
        out = ctypes.create_string_buffer(wide * high * 4)
        if not good or gdi.GetDIBits(copy, dots, 0, high, out, ctypes.create_string_buffer(head, 64), 0) != high:
            raise OSError("the screen could not be copied")
        return out
    finally:
        gdi.DeleteObject(dots)
        gdi.DeleteDC(copy)
        user32.ReleaseDC(None, screen)
