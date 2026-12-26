"""One click on a place that is known: the screen is compared before it, the pointer is seen on its way, and whatever lies there now is checked once more.
Nothing here asks a model, and no picture leaves the PC.
"""

from __future__ import annotations

import time

from . import winutil as wu

flight = None


def grab(rect):
    from .parity import Capture

    return Capture().image(rect)


def _patch_diff(a, b, x: int, y: int, r: int = 28) -> float:
    from PIL import ImageChops, ImageStat

    box = (max(0, x - r), max(0, y - r), x + r, y + r)
    return ImageStat.Stat(ImageChops.difference(a.crop(box).convert("L"), b.crop(box).convert("L"))).mean[0]


def grounded_click(
    emit,
    stopped,
    *,
    target: str,
    expect_exe: str,
    point,
    validate,
    ui_pid: int = 0,
    stale_diff: float = 30.0,
    how: str = "click",
) -> dict:
    """Click `point` once, in the window of `expect_exe`, which has to be in front. `target` is only a word for the log, `how` is click, double or right.
    `validate(window)` says whether what is meant still lies there."""
    if wu.input_desktop() != "Default":
        return {"ok": False, "why": "secure desktop is showing; stopped"}
    fg = wu.foreground()
    if not fg or fg.exe != expect_exe:
        return {"ok": False, "why": f"expected {expect_exe[:-4]} in front, found {fg.app if fg else 'nothing'}"}
    if why := wu.protected_reason(fg):
        return {"ok": False, "why": why}
    l, t, r, b = wu.monitor_rect_for(fg.hwnd)
    x, y = point
    rect = (
        max(l, x - 80),
        max(t, y - 60),
        min(r, x + 80),
        min(b, y + 60),
    )  # only the surroundings are compared: that takes a tenth of the time
    if rect[2] - rect[0] < 40 or rect[3] - rect[1] < 40:
        return {"ok": False, "why": "the control is outside the screen"}
    t0 = time.perf_counter()
    img = grab(rect)
    emit("phase", phase="capture", ms=round((time.perf_counter() - t0) * 1000))
    if not validate(fg):
        return {"ok": False, "why": "Result changed", "stale": True}
    if stopped():
        return {"ok": False, "why": "stopped"}
    # The same pre-click checks as Drive: right window under the point, screen unchanged there.
    under = wu.window_at(x, y)
    if ui_pid and under and under.pid == ui_pid:
        emit("aside")  # Freefall's own status bar lies over this place, such as a tab of the browser: it steps aside
        end = time.monotonic() + 0.8
        while under and under.pid == ui_pid and time.monotonic() < end:
            time.sleep(0.02)
            under = wu.window_at(x, y)
    if not wu.part_of(under, fg) or (ui_pid and under.pid == ui_pid):
        return {
            "ok": False,
            "why": f"the point ({x}, {y}) is not inside the {fg.app} window",
            "over": under.app if under else "",
        }
    now = grab(rect)
    d = _patch_diff(img, now, x - rect[0], y - rect[1])
    if d > stale_diff:
        return {
            "ok": False,
            "why": f"stale: the screen under ({x}, {y}) changed (diff {d:.0f}); not clicked",
            "stale": True,
        }
    if wu.foreground() is None or wu.foreground().hwnd != fg.hwnd:
        return {"ok": False, "why": "the window in front changed; not clicked"}
    if flight:
        if not flight(x, y, "click"):
            return {"ok": False, "why": "Preview interrupted"}
    else:
        emit("target", x=x, y=y, label=target)
    if not wu.glide(x, y, speed_px_s=6500, min_s=0.07, max_s=0.2, should_stop=stopped):
        return {"ok": False, "why": "stopped"}
    from .parity import Capture

    guard = Capture(ui_pid=ui_pid)
    if not validate(fg):
        return {"ok": False, "why": "Result changed during flight", "stale": True}
    latest = guard.image(rect)
    under = wu.window_at(x, y)
    if (
        stopped()
        or not wu.part_of(under, fg)
        or wu.protected_reason(under)
        or wu.AUTH_TITLE.search(under.title)
        or not guard.safe_point(x, y)
        or wu.user32.GetForegroundWindow() != fg.hwnd
        or wu.input_desktop().lower() != "default"
        or _patch_diff(img, latest, x - rect[0], y - rect[1]) > stale_diff
    ):
        return {"ok": False, "why": "Target changed before click", "stale": True}
    if how == "right":
        wu.right_click()
    else:
        wu.left_click()
        if how == "double":
            time.sleep(0.06)
            wu.left_click()
    emit("action", line=f"{how} {target} at {x} {y}", status="ok")
    return {"ok": True, "x": x, "y": y, "hwnd": fg.hwnd, "rect": rect}
