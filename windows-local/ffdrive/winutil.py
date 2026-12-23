"""Win32 helpers for Freefall Drive on Windows (ctypes only, no new dependencies).

Everything works in physical pixels: the process is per-monitor DPI aware v2
(freefall._win32.ensure_dpi_aware), so window rects, monitor rects, the cursor
and SendInput share one coordinate space on any scaling and any monitor layout.
"""

from __future__ import annotations

import ctypes
import math
import os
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
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = LRESULT
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                            ctypes.POINTER(wintypes.DWORD)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
shell32.ShellExecuteW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                  wintypes.LPCWSTR, ctypes.c_int]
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
    if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                    ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def info(hwnd) -> Window | None:
    if not hwnd:
        return None
    pid = pid_of(hwnd)
    return Window(int(hwnd), _text(hwnd), _class(hwnd), pid, exe_of(pid), window_rect(hwnd))


def top_windows() -> list[Window]:
    """Visible, uncloaked, titled top-level windows in Z order (front first)."""
    found: list[Window] = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or _cloaked(hwnd):
            return True
        if user32.GetWindow(hwnd, 4):  # GW_OWNER: skip owned tool windows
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
    return info(user32.GetAncestor(h, GA_ROOT) or h) if h else None


def windows_of(exe: str) -> list[Window]:
    exe = exe.lower()
    if not exe.endswith(".exe"):
        exe += ".exe"
    return [w for w in top_windows() if w.exe == exe]


# --- input (tagged so the Esc/takeover hook knows it is ours) -----------------

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000
KEYEVENTF_KEYUP, KEYEVENTF_EXTENDEDKEY = 0x0002, 0x0001


class _MI(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _HI(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", _MI), ("ki", _KI), ("hi", _HI)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]


# One task per host process. Never suppress an input release on cancellation.
cancelled=lambda:False


def _send(items: list[_INPUT]) -> bool:
    if cancelled() and not all((i.type==INPUT_KEYBOARD and i.ki.dwFlags & KEYEVENTF_KEYUP) or
                               (i.type==INPUT_MOUSE and i.mi.dwFlags in (4,16,64)) for i in items):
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


def glide(x: float, y: float, *, speed_px_s: float = 2600.0, min_s: float = 0.12, max_s: float = 0.45,
          should_stop=None) -> bool:
    """Move the real cursor visibly to (x, y) along an eased path.

    Returns False if stopped, if Windows refused the input, or if the cursor is not
    where it was sent. last_glide holds what the OS cursor actually did."""
    global last_glide
    sx, sy = cursor()
    dist = math.hypot(x - sx, y - sy)
    trace = last_glide = dict(start=(sx, sy), target=(round(x), round(y)), path=[], sent=True, landed=None)

    def arrive():
        # SendInput is asynchronous: give the cursor a moment to reach the last point.
        end = time.perf_counter() + .1
        while True:
            at = trace["landed"] = cursor()
            if math.hypot(at[0] - x, at[1] - y) <= 3:
                return True
            if time.perf_counter() > end:
                return False
            time.sleep(.005)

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


def key_tap(vk: int, *, up_only: bool = False) -> None:
    scan = user32.MapVirtualKeyW(vk, 0) & 0xFF
    ext = KEYEVENTF_EXTENDEDKEY if vk in (0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x5B, 0x5C) else 0
    items = []
    if not up_only:
        d = _INPUT(); d.type = INPUT_KEYBOARD; d.ki = _KI(vk, scan, ext, 0, OUR_TAG); items.append(d)
    u = _INPUT(); u.type = INPUT_KEYBOARD; u.ki = _KI(vk, scan, ext | KEYEVENTF_KEYUP, 0, OUR_TAG); items.append(u)
    _send(items)


def release_modifiers() -> None:
    """Key-up for every modifier and mouse button that reads as down: a last-resort cleanup."""
    for vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            key_tap(vk, up_only=True)
    for vk, flag in ((0x01, 0x0004), (0x02, 0x0010), (0x04, 0x0040)):  # L/R/M button up
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = _INPUT(); i.type = INPUT_MOUSE; i.mi = _MI(0, 0, 0, flag, 0, OUR_TAG)
            _send([i])


def _is_front(hwnd: int) -> bool:
    fg = user32.GetForegroundWindow()
    return bool(fg) and (fg == hwnd or user32.GetAncestor(fg, GA_ROOT) == hwnd)


def focus(hwnd: int, timeout: float = 2.0) -> bool:
    """Bring a top-level window to the foreground (restoring it if minimised)."""
    if cancelled():
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.15)
    end = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < end:
        if cancelled():
            return False
        if _is_front(hwnd) and not user32.IsIconic(hwnd):
            return True
        attempt += 1
        # A tagged Alt tap gives this process the right to set the foreground window.
        key_tap(0x12)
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
        else:
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
        time.sleep(0.1)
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


def monitor_rect_for(hwnd: int) -> tuple[int, int, int, int]:
    class MI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    mi = MI(); mi.cbSize = ctypes.sizeof(MI)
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
            user32.SendMessageTimeoutW(child, WM_GETTEXT, size, ctypes.cast(buf, ctypes.c_void_p).value,
                                       SMTO_ABORTIFHUNG, 500, ctypes.byref(res))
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
    "consent.exe", "credentialuibroker.exe", "logonui.exe", "lockapp.exe", "securityhealthsystray.exe",
    "securityhealthhost.exe", "windowsdefender.exe", "secedit.exe", "mmc.exe", "regedit.exe",
    "useraccountcontrolsettings.exe", "keepass.exe", "keepassxc.exe", "1password.exe", "bitwarden.exe",
}
PROTECTED_CLASSES = {"Credential Dialog Xaml Host", "#32770 Credential"}
# Shells: the model must never get a command line (no arbitrary command execution).
SHELL_EXES = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe",
              "openconsole.exe", "wsl.exe", "bash.exe", "mintty.exe"}

import re as _re

AUTH_TITLE = _re.compile(
    r"\b(sign[\s-]?in|log[\s-]?in|password|passcode|verify (it'?s|that it'?s) you|two[- ]step|2-?step|"
    r"authenticat\w*|credential\w*|windows security|user account control|payment details|enter payment|card details|security dialog)\b", _re.I)


def protected_reason(w: Window | None) -> str | None:
    if w is None:
        return None
    if w.exe in PROTECTED_EXES or w.cls in PROTECTED_CLASSES:
        return f"{w.app} is a security or credential window; Freefall never operates it"
    if w.exe in SHELL_EXES:
        return f"{w.app} is a command shell; Drive never types into shells"
    el = is_elevated(w.pid)
    if el:
        return f"{w.app} runs as administrator; Windows (UIPI) blocks input to it and Freefall will not bypass UAC"
    return None
