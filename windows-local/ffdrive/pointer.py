"""The mouse for steps that the user points at: click a place, drag from one to another, scroll until told to stop.

A place is dict(x, y, hwnd), for a control with a number also title, role and rect. Nothing here asks a model, no picture
leaves the PC, and the names of controls go into no log.
"""

from __future__ import annotations

import time

from . import steps, uia, winutil as wu
from .router import _Unexpected
from .steps import VK, _key

PACES = (0.8, 0.4, 0.15)  # seconds between two notches of the wheel: slow, normal, fast
TICK = 0.04
ASKS = 0.7  # seconds after a click in which a question may come up
LIMIT = 120  # seconds. Somebody who fell asleep does not want to be at the end of the internet
HOW = {"click": (0x0002, 0x0004), "double": (0x0002, 0x0004) * 2, "right": (0x0008, 0x0010), "move": ()}
DID = {"click": "Clicked.", "double": "Double clicked.", "right": "Right clicked.", "move": "The pointer is there."}


def _mouse(flag):
    item = wu._INPUT()
    item.type = wu.INPUT_MOUSE
    item.mi = wu._MI(0, 0, 0, flag, 0, wu.OUR_TAG)
    return item


def picture(win):
    """What the window looks like now, in grey. Only compared, never kept."""
    from .names import _picture

    return _picture(win.rect)


def same(before, after):
    """Nothing but a blinking cursor is different."""
    from PIL import ImageChops

    if before.size != after.size:
        return False
    changed = ImageChops.difference(before, after).point([0] * 14 + [255] * 242).histogram()[255]
    return changed <= 0.0002 * after.width * after.height


class Hands(steps.Hands):
    word = staticmethod(lambda name: None)  # what the user says while a step runs. The task process puts its own here

    def reach(self, x, y, hwnd, title="", role=0, rect=None, **_):
        """The window that is meant, when a click would really arrive there. Else nothing is done."""
        self._check()
        win = wu.window_at(x, y)
        if wu.input_desktop().lower() != "default":
            raise _Unexpected("Windows shows a screen that no app may touch")
        if not win or win.hwnd != hwnd or win.pid == self.ui_pid:
            raise _Unexpected(
                "it moved. Say “show numbers” again"
                if rect
                else "something else is there now, so I did nothing. Please look again"
            )
        if wu.protected_reason(win):
            raise _Unexpected("that window is protected, and I must not work there")
        if rect and not self.there(win, title, role, rect):
            raise _Unexpected("it moved. Say “show numbers” again")
        return win

    @staticmethod
    def there(win, title, role, rect):
        try:
            return any(
                row["title"] == title
                and row["kind"] == role
                and all(abs(a - b) <= 3 for a, b in zip(row["rect"], rect))
                for row in uia.on_screen(win)
            )
        except (OSError, ValueError):
            return False

    def go(self, x, y):
        if not wu.glide(x, y, speed_px_s=6500, min_s=0.07, max_s=0.2, should_stop=self.stopped):
            self._check()
            raise _Unexpected("the pointer did not get there")

    def shown(self, win):
        try:
            return uia.on_screen(win) if win else []
        except (OSError, ValueError):
            return []

    def do_point(self, _, how="click", hold=(), **place):
        self.reach(**{**place, "rect": None})
        self.step(how)
        self.go(place["x"], place["y"])
        before = self.shown(wu.foreground()) if how == "click" and not hold else None
        self.reach(**place)  # last of all, right before the click: is it still the same?
        self._check()
        keys = [VK[key] for key in hold if key in ("ctrl", "alt", "shift")] if how != "move" else []
        if keys:
            # All of it in one go: if this process ends now, no key stays down.
            wu._send(
                [_key(key, False) for key in keys]
                + [_mouse(flag) for flag in HOW[how]]
                + [_key(key, True) for key in reversed(keys)]
            )
        else:
            for flag in HOW[how]:
                wu._send([_mouse(flag)])
                time.sleep(0.04)  # some programs miss a click that takes no time
        if before:
            from .names import question

            end = time.monotonic() + ASKS
            while time.monotonic() < end:
                time.sleep(TICK * 3)
                self._check()
                if asks := question(before, self.shown(wu.foreground())):
                    return dict(status="done", say=True, summary=DID[how] + asks)
        return dict(status="done", summary=DID[how])

    def do_drag(self, _, start, end):
        a, b = (start["x"], start["y"]), (end["x"], end["y"])
        self.reach(**end)
        self.go(*a)
        win = self.reach(**start)
        self.step("drag")
        good = False
        wu._send([_mouse(0x0002)])
        try:
            time.sleep(0.12)
            near = a[0] + (8 if b[0] >= a[0] else -8), a[1] + (8 if b[1] >= a[1] else -8)
            if wu.glide(*near, should_stop=self.stopped) and wu.glide(
                *b, speed_px_s=1200, min_s=0.35, max_s=1.2, should_stop=self.stopped
            ):
                time.sleep(0.15)  # a list needs a moment to show where it would drop
                self.reach(**{**end, "rect": None})
                good = True
            self._check()
        finally:
            if not good:
                # Escape first, or it would be dropped wherever the pointer is now. After “stop” _send() lets no key through, so not with it.
                escape = (wu._INPUT * 2)(_key(0x1B, False), _key(0x1B, True))
                wu.user32.SendInput(2, escape, wu.ctypes.sizeof(wu._INPUT))
            wu._send([_mouse(0x0004)])
        if not good:
            raise _Unexpected("the pointer did not get there, so I dropped nothing")
        time.sleep(0.3)
        if start.get("rect") and self.there(win, start["title"], start["role"], start["rect"]):
            return dict(
                status="done", say=True, summary="I dragged it, but it is still where it was. Please have a look."
            )
        return dict(status="done", summary="Dragged.")

    def do_roll(self, _, way, x, y, hwnd):
        from .window_actions import wheel

        self.reach(x, y, hwnd)
        self.go(x, y)
        self.step("scroll " + way)
        pace, rests, on, moved, end = 1, 0, True, False, time.monotonic() + LIMIT
        before = picture(self.reach(x, y, hwnd))
        while time.monotonic() < end:
            win = self.reach(*wu.cursor(), hwnd)
            wheel(1 if way == "down" else -1)
            began = time.monotonic()
            while time.monotonic() < min(end, began + PACES[pace]) or not on and time.monotonic() < end:
                self._check()
                said = (self.word("pace") or {}).get("text", "")
                if said == "stop":
                    return dict(status="done", summary="I stopped scrolling.")
                pace = min(max(pace + {"faster": 1, "slower": -1}.get(said, 0), 0), len(PACES) - 1)
                on = {"hold": False, "go": True}.get(said, on)
                way, rests = (said, 0) if said in ("up", "down") else (way, rests)
                time.sleep(TICK)
            now = picture(win)
            rests = rests + 1 if same(before, now) else 0
            moved, before = moved or not rests, now
            if rests >= 3:
                return dict(
                    status="done",
                    say=True,
                    summary="This is the end." if moved else "Nothing moves here. Maybe this is the end already.",
                )
        return dict(
            status="done", say=True, summary="I stopped scrolling after two minutes. Say “start scrolling” to go on."
        )
