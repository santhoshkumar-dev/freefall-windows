"""Correlate a requested HTTPS file with a new Edge download and a completed file."""

import os
import re
import time
import winreg
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from . import uia, winutil as wu


def destination(url):
    u = urlsplit(url)
    name = unquote(u.path.split("/")[-1])
    github = re.fullmatch(r"/[^/]+/([^/]+)/archive/refs/(?:heads|tags)/([^/]+\.zip)", u.path)
    if u.hostname == "github.com" and github:
        name = "-".join(github.groups())
    return named_path(name) if u.scheme == "https" else None


def named_path(name):
    if not re.fullmatch(r"[\w][\w .()-]{0,140}\.(?:txt|csv|pdf|zip|png|jpg|json)", name, re.I):
        return
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    ) as k:
        folder = os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    path = Path(folder) / name
    if path.drive and not folder.startswith("\\\\") and not path.exists():
        return path


def save_button(win, path):
    entries = uia.inspect(win, table=True, documents=True, timeout=2)[1]
    dialog = [e for e in entries if e["layer"] == "dialog"]
    prompt = f"What do you want to do with {path.name}?"
    buttons = [
        e
        for e in dialog
        if e["role"] == "AXButton"
        and e["title"] == "Save"
        and e["enabled"]
        and e.get("parent_row")
        and e["parent_row"][0] == prompt
    ]
    if len(buttons) == 1:
        return buttons[0]


def complete(path):
    try:
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            return False
        if path.suffix.lower() == ".zip":
            return zipfile.is_zipfile(path)
        return True
    except OSError:
        return False


def finish(router, win, path, pending, guard):
    from .router import download_prompts

    deadline = time.monotonic() + 12
    invoked = False
    while time.monotonic() < deadline:
        router._check()
        if path and complete(path):
            router.emit("verify", method="new file in Downloads", size=path.stat().st_size)
            return dict(status="done", summary=f"Verified {path.name} in Downloads.")
        if not invoked:
            prompts = download_prompts(win)
            if prompts and pending is not None and prompts - pending:
                router.emit(
                    "verify",
                    method="Edge download prompt",
                    count=len(prompts),
                    auto=router.auto_verified,
                    matched=bool(path and f"What do you want to do with {path.name}?" in prompts),
                )
                button = None
                if path and router.auto_verified:
                    expected = f"What do you want to do with {path.name}?"
                    matched = expected in prompts - pending
                    for _ in range(4):
                        router._check()
                        if expected in prompts - pending:
                            button = save_button(win, path)
                            if button:
                                break
                        time.sleep(0.18)
                        prompts = download_prompts(win) or set()

                    if matched and not button and not path.exists():
                        # Edge can announce the row before exposing the native Save control.
                        guard()
                        router._chord(0x11, ord("J"))
                        router.step("show Edge downloads for matching file")
                        for _ in range(6):
                            router._check()
                            time.sleep(0.2)
                            button = save_button(win, path)
                            if button:
                                break
                if not button or path.exists():
                    return dict(status="unverified", summary="Review the download in Edge. No save confirmed.")

                def save_guard():
                    router._check()
                    fg = wu.foreground()
                    if (
                        not fg
                        or fg.pid != win.pid
                        or wu.input_desktop().lower() != "default"
                        or wu.protected_reason(fg)
                        or wu.AUTH_TITLE.search(fg.title)
                        or path.exists()
                    ):
                        return False
                    if fg.hwnd == win.hwnd:
                        return guard()
                    x, y, width, height = button["rect"]
                    under = wu.window_at(x + width // 2, y + height // 2)
                    return bool(under and under.hwnd == fg.hwnd and wu.user32.GetAncestor(fg.hwnd, 3) == win.hwnd)

                from .parity import Capture
                from .ground import _patch_diff

                x, y, width, height = button["rect"]
                x += width // 2
                y += height // 2
                rect = wu.monitor_rect_for(win.hwnd)
                cap = Capture(ui_pid=router.ui_pid)

                def ready():
                    hit = wu.window_at(x, y)
                    return (
                        hit
                        and hit.pid == win.pid
                        and not wu.protected_reason(hit)
                        and (hit.hwnd == win.hwnd or wu.user32.GetAncestor(hit.hwnd, 3) == win.hwnd)
                        and save_guard()
                        and cap.safe_point(x, y)
                    )

                image = cap.image(rect)
                if not ready() or not router.flight(x, y, "click") or not wu.glide(x, y, should_stop=router.stopped):
                    return router.fail("Save target unavailable or interrupted.")
                current = save_button(win, path)
                latest = cap.image(rect)
                if (
                    current != button
                    or not ready()
                    or _patch_diff(image, latest, x - rect[0], y - rect[1]) > router.stale_diff
                ):
                    return router.fail("Save target changed. No click.")
                wu.left_click()
                invoked = True
                router.step("click Save for requested download")
        time.sleep(0.25)
    return dict(status="unverified", summary="Download requested. No new completed file verified.")
