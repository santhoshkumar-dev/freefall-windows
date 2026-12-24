"""One grounded click: ask the local vision model where a named control is, click it visibly
with the same safety checks as Drive, then verify the effect. Used for fixed steps such as
"play the top search result", where a small model locates well but plans poorly.

Everything stays on 127.0.0.1: the screenshot goes only to the loopback llama-server.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
import time
import urllib.request

from . import winutil as wu

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _post(url: str, body: dict, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with _OPENER.open(req, timeout=timeout) as r:
        return json.load(r)


flight = None


def grab(rect):
    from .parity import Capture
    return Capture().image(rect)


def _data_url(img, max_edge: int) -> str:
    im = img.copy()
    im.thumbnail((max_edge, max_edge))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def locate(url: str, model: str, img, target: str, max_edge: int) -> tuple[float, float] | None:
    """-> (fx, fy) as fractions of the image, or None when the model gives no usable point."""
    if model.lower().startswith("holo"):
        # Holo's trained localisation prompt: answers {"x": .., "y": ..} on a 0-1000 grid.
        prompt = f"Localize {target}. Output its center point."
    else:
        prompt = (f"Reply with only the coordinates of the center of {target} on a 0-1000 grid over the image "
                  f"(0 0 top-left, 1000 1000 bottom-right), as: x y. If it is not visible, reply: none")
    body = {"model": model, "max_tokens": 24, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": _data_url(img, max_edge)}}, {"type": "text", "text": prompt}]}]}
    out = (_post(url, body)["choices"][0]["message"].get("content") or "").strip()
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", out)]
    if "none" in out.lower() or len(nums) < 2:
        return None
    if len(nums) >= 4:  # a box: use its centre
        x, y = (nums[0] + nums[2]) / 2, (nums[1] + nums[3]) / 2
    else:
        x, y = nums[0], nums[1]
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        return None
    return x / 1000, y / 1000


def yes_no(url: str, model: str, img, question: str, max_edge: int) -> float | None:
    body = {"model": model, "max_tokens": 3, "temperature": 0, "logprobs": True, "top_logprobs": 8,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": _data_url(img, max_edge)}},
                {"type": "text", "text": question + " Answer with one word: yes or no."}]}]}
    ch = _post(url, body)["choices"][0]
    try:
        tops = ch["logprobs"]["content"][0]["top_logprobs"]
        yes = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower().startswith("yes"))
        no = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower().startswith("no"))
        if yes + no > 0.2:
            return yes / (yes + no)
    except (KeyError, IndexError, TypeError):
        pass
    a = (ch.get("message", {}).get("content") or "").strip().lower()
    return 0.9 if a.startswith("yes") else 0.1 if a.startswith("no") else None


def _patch_diff(a, b, x: int, y: int, r: int = 28) -> float:
    from PIL import ImageChops, ImageStat
    box = (max(0, x - r), max(0, y - r), x + r, y + r)
    return ImageStat.Stat(ImageChops.difference(a.crop(box).convert("L"), b.crop(box).convert("L"))).mean[0]


def grounded_click(emit, stopped, *, url: str, model: str, target: str, expect_exe: str, max_edge: int,
                   ui_pid: int = 0, stale_diff: float = 30.0, page_only: bool = False, point=None, validate=None, how: str = "click") -> dict:
    """Locate `target` in the foreground window of `expect_exe` and click it once. `how`: click, double or right."""
    if wu.input_desktop() != "Default":
        return {"ok": False, "why": "secure desktop is showing; stopped"}
    fg = wu.foreground()
    if not fg or fg.exe != expect_exe:
        return {"ok": False, "why": f"expected {expect_exe[:-4]} in front, found {fg.app if fg else 'nothing'}"}
    if (why := wu.protected_reason(fg)):
        return {"ok": False, "why": why}
    rect = wu.monitor_rect_for(fg.hwnd)
    if point is not None:
        # The place is known: only its surroundings are compared, which takes a tenth of the time.
        l, t, r, b = rect
        rect = max(l, point[0] - 80), max(t, point[1] - 60), min(r, point[0] + 80), min(b, point[1] + 60)
        if rect[2] - rect[0] < 40 or rect[3] - rect[1] < 40:
            return {"ok": False, "why": "the control is outside the screen"}
    t0 = time.perf_counter()
    img = grab(rect)
    emit("phase",phase="capture",ms=round((time.perf_counter()-t0)*1000))
    if point is not None:
        x,y = point
        if not validate(fg):
            return {"ok":False,"why":"Result changed","stale":True}
    else:
        t0 = time.perf_counter()
        pt = locate(url, model, img, target, max_edge)
        emit("infer", ms=round((time.perf_counter() - t0) * 1000), reply=f"locate {target}: {pt}")
        if pt is None:
            return {"ok": False, "why": f"could not find {target} on screen"}
        x = round(rect[0] + pt[0] * (rect[2] - rect[0]))
        y = round(rect[1] + pt[1] * (rect[3] - rect[1]))
    if page_only:
        # A page control is never in the browser's own tab strip / address bar / bookmarks bar.
        dpi = wu.user32.GetDpiForWindow(fg.hwnd) or 96
        if y < fg.rect[1] + round(125 * dpi / 96):
            return {"ok": False, "why": f"the model pointed at the browser toolbar ({x}, {y}), not the page", "stale": True}
    if stopped():
        return {"ok": False, "why": "stopped"}
    # The same pre-click checks as Drive: right window under the point, screen unchanged there.
    under = wu.window_at(x, y)
    if not wu.part_of(under, fg) or (ui_pid and under.pid == ui_pid):
        return {"ok": False, "why": f"the point ({x}, {y}) is not inside the {fg.app} window"}
    now = grab(rect)
    d = _patch_diff(img, now, x - rect[0], y - rect[1])
    if d > stale_diff:
        return {"ok": False, "why": f"stale: the screen under ({x}, {y}) changed (diff {d:.0f}); not clicked", "stale": True}
    if wu.foreground() is None or wu.foreground().hwnd != fg.hwnd:
        return {"ok": False, "why": "the window in front changed; not clicked"}
    if flight:
        if not flight(x,y,"click"):
            return {"ok":False,"why":"Preview interrupted"}
    else:
        emit("target", x=x, y=y, label=target)
    if not wu.glide(x, y, speed_px_s=6500, min_s=.07, max_s=.2, should_stop=stopped):
        return {"ok": False, "why": "stopped"}
    from .parity import Capture
    guard = Capture(ui_pid=ui_pid)
    if validate and not validate(fg):
        return {"ok":False,"why":"Result changed during flight","stale":True}
    latest = guard.image(rect)
    under = wu.window_at(x,y)
    if (stopped() or not wu.part_of(under,fg) or wu.protected_reason(under)
            or wu.AUTH_TITLE.search(under.title) or not guard.safe_point(x,y)
            or wu.user32.GetForegroundWindow()!=fg.hwnd or wu.input_desktop().lower()!="default"
            or _patch_diff(img, latest, x-rect[0], y-rect[1])>stale_diff):
        return {"ok":False,"why":"Target changed before click","stale":True}
    if how == "right":
        wu.right_click()
    else:
        wu.left_click()
        if how == "double":
            time.sleep(.06)
            wu.left_click()
    emit("action", line=f"{how} {target} at {x} {y}", status="ok")
    return {"ok": True, "x": x, "y": y, "hwnd": fg.hwnd, "rect": rect}


def wait_title(test, timeout: float = 8.0) -> bool:
    """Wait until the foreground window's title (lower-case) passes `test`."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        fg = wu.foreground()
        if fg and test(fg.title.lower()):
            return True
        time.sleep(0.2)
    return False


def play_top_result(emit, stopped, *, query, browser=None, ui_pid=0, stale_diff=30, **unused):
    from . import media, launcher
    expected = launcher.search_url("youtube music",query)
    def phase(name,start):
        emit("phase",phase=name,ms=round((time.monotonic()-start)*1000))

    filter_requested = False
    restored = False
    def observe():
        nonlocal filter_requested,restored
        w = wu.foreground()
        if (browser and filter_requested and not restored and w and w.hwnd!=browser
                and w.exe=="msedge.exe" and w.title=="YouTube Music" and not wu.protected_reason(w)):
            original=wu.info(browser)
            if (original and original.pid==w.pid and not wu.protected_reason(original)
                    and not wu.AUTH_TITLE.search(original.title) and media.address(w) is None
                    and media.loaded(original,expected) and not stopped() and wu.input_desktop().lower()=="default"):
                restored=True
                if wu.focus(browser,timeout=.6):
                    w=wu.foreground()
        if (not w or w.exe!="msedge.exe" or (browser and w.hwnd!=browser)
                or "youtube music" not in w.title.lower() or wu.protected_reason(w)):
            return None
        try:
            start = time.monotonic()
            entries = media.loaded(w,expected)
            if entries and not any(e.get("selected") for e in entries):
                if not filter_requested:
                    filter_requested=True
                    def guard():
                        return (not stopped() and wu.input_desktop().lower()=="default"
                                and wu.user32.GetForegroundWindow()==w.hwnd and not wu.AUTH_TITLE.search(w.title))
                    if media.select_songs(w,expected,guard):
                        emit("action",line="select Songs filter",status="ok")
                return None
            point = media.result(entries,query,w.rect,identity=True)
            phase("grounding",start)
            return (w.hwnd,point) if point else None
        except (OSError,TimeoutError,ValueError):
            return None

    def check(request=query):
        start = time.monotonic()
        state = media.status(media.sessions(),request)
        phase("verification",start)
        emit("verify",method="Edge GSMTC",state=state)
        return state

    def finish(reason,ok=False):
        if stopped():
            return dict(status="stopped",summary="Stopped by you")
        return dict(status="done" if ok else "unverified",summary=reason)

    start = time.monotonic()
    state = check()
    if state=="Playing":
        return finish(f'Edge reports "{query}" playing.',True)
    if state in ("Unavailable","Ambiguous"):
        return finish("Cannot identify media session safely.")
    while not stopped() and time.monotonic()-start < 10:
        hit = observe()
        if hit:
            break
        time.sleep(.2)
    else:
        phase("search_wait",start)
        return finish("No matching accessible YouTube Music result confirmed.")
    phase("search_wait",start)
    state = check()
    if state=="Playing":
        return finish(f'Edge reports "{query}" playing.',True)
    if stopped() or state in ("Unavailable","Ambiguous","Changing","Buffering"):
        return finish("Media state uncertain. No click.")
    start = time.monotonic()
    r = grounded_click(emit,stopped,url="",model="",max_edge=0,target="matching search result",
        expect_exe="msedge.exe",ui_pid=ui_pid,stale_diff=stale_diff,page_only=True,
        point=hit[1][0],validate=lambda w:w.hwnd==hit[0] and observe()==hit)
    phase("execution",start)
    if not r["ok"]:
        return finish(r["why"])
    end = time.monotonic()+7
    while not stopped() and time.monotonic()<end:
        if check(f"{hit[1][1]} by {hit[1][2]}")=="Playing":
            return finish(f'Edge reports "{query}" playing.',True)
        time.sleep(.25)
    return finish("Could not confirm requested playback. No repeat click.")
