"""Reaching what has no name: numbers on everything that can be pressed, a grid, dragging, scrolling on, held keys.

All of it works without a model and without internet. What is shown is never taken into a picture, lets the mouse through and
never takes the keyboard. A held key is only remembered here, so that none stays down after “stop” or a crash.
"""

import re
import time
from types import SimpleNamespace

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication

from ffdrive import intent, names, uia, winutil as wu
from ffdrive.mind import AGAIN, GO, HOLD, MODIFIERS, Step, bare, keys, tidy
from ffdrive.names import BUTTON, CHECK, COMBO, CUSTOM, EDIT, IMAGE, LINK, PRESSABLE, ROWS, TAB
from . import plan as planning
from .overlay import Surface
from .watch import record

SLIDER, DOCUMENT, HEADER = 50015, 50030, 50035
PAGE = 150  # so many numbers at once. More would hide the window
PATIENCE = 4  # seconds until a window that does not list its controls is given up
HELD = 60  # seconds after its last use until a held key is forgotten
MINE = ("point", "drag", "roll")
PAPER, INK = QColor("#ffe14d"), QColor("#000000")

UNITS = {
    word: n
    for n, words in enumerate(
        (
            "zero null oh",
            "one won",
            "two to too",
            "three tree free",
            "four for fore",
            "five fife",
            "six sicks",
            "seven",
            "eight ate hate",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        )
    )
    for word in words.split()
}
TENS = {word: 10 * n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
PLACES = {"first": 1, "second": 2, "third": 3, "fourth": 4, "left": 1, "right": -1, "last": -1}

HIDE = re.compile(
    r"(?:hide|remove|close|clear|turn off|no more)(?: the| all| these| those)*(?: mouse)?(?: numbers?| grid)|hide (?:them|these|those)|none(?: of (?:them|those|these))?|no"
)
SHOW = re.compile(
    r"(?:show|display)(?: me)?(?: all| the)*(?: the)? numbers(?P<bar> on (?:the )?task ?bar)?(?: here| on (?:the )?(?:screen|window|page))?"
)
GRID = re.compile(
    r"(?:(?:show|open|display)(?: me)? )?(?:the |a )?(?:mouse ?)?grid(?: on)?(?: the| my)?(?P<rest>(?: [\w]+)*)"
)
HOW = re.compile(
    r"(?P<how>double ?click|right ?click|click|tap|choose|pick|select|mark|number|move(?: the (?:mouse|pointer))?(?: to)?)?(?: on)?(?: (?:number|field))?\s*(?P<n>[\w ]*)"
)
PLACES = {
    word: n for n, word in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)
} | {"last": -1}
PLACED = re.compile(
    rf"(?:(?:play|open|click|tap|take|choose|pick|select|i mean|i meant|i want|its) )?(?:(?:the )?(?P<place>{'|'.join(PLACES)})(?: one)?|(?:number )?(?P<n>[\w ]+))"
)
CLICK = re.compile(r"(double|right|)[ -]?(?:click|tap)(?: on)?\s+(.{1,80})", re.I)
DRAG = re.compile(r"drag(?: and drop)?\s+(.+?)\s+(?:to|into|onto|on|over)\s+(.+)", re.I)
ROLL = re.compile(
    r"(?:start|keep|keep on|begin|go on)(?: with)? scrolling(?: the page)?(?: (?P<way>up|down)(?:wards?)?)?"
)
PACE = {
    **dict.fromkeys(("faster", "go faster", "scroll faster", "speed up", "quicker", "a bit faster"), "faster"),
    **dict.fromkeys(("slower", "go slower", "scroll slower", "slow down", "not so fast", "a bit slower"), "slower"),
    **dict.fromkeys(("stop scrolling", "stop there", "stop here", "thats far enough"), "stop"),
    **dict.fromkeys(HOLD, "hold"),
    **dict.fromkeys(GO, "go"),
}
KEY = r"(?:shift|control|ctrl|alt|option|windows|win)"
HOLDING = re.compile(
    rf"(?:hold|keep|press and hold)(?: down)?(?: the)? ({KEY}(?:(?: and| plus)?(?: the)? {KEY})*)(?: keys?)?(?: down| pressed)?"
)
RELEASE = re.compile(
    rf"(?:release|let go(?: of)?)(?: the)? ({KEY}(?:(?: and| plus)?(?: the)? {KEY})*|everything|all|all keys|it|keys?|them)(?: keys?)?"
)
PRESS = re.compile(r"(?:press|hit|tap)(?: the)?\s+(.{1,40})", re.I)
BIN = re.compile(r"\b(?:recycle bin|trash|bin)\b", re.I)


def digits(text):
    """ "five three" and "fifty-three" -> "53", "one hundred and twelve" -> "112". "" when something else is said."""
    said = []
    for word in text.split():
        n = int(word) if word.isdigit() and len(word) < 9 else UNITS.get(word, TENS.get(word))
        if word == "and" and said and said[-1] >= 100:
            continue
        if word == "hundred" and said and 0 < said[-1] < 10:
            said[-1] *= 100
        elif n is None:
            return ""
        elif said and (said[-1] >= 100 and said[-1] % 100 == 0 and n < 100 or said[-1] in TENS.values() and 0 < n < 10):
            said[-1] += n
        elif said and said[-1] >= 100 and said[-1] % 100 in TENS.values() and 0 < n < 10:
            said[-1] += n
        else:
            said.append(n)
    return "".join(map(str, said))


# ---- places. Rectangles of controls and tags are (x, y, width, height), those of windows, monitors and fields (left, top, right, bottom)


def cell(area, path):
    """The field after these digits: 1 to 9 like on a phone, one inside the other."""
    l, t, r, b = area
    for digit in path:
        row, column = divmod(int(digit) - 1, 3)
        l, r = l + (r - l) * column // 3, l + (r - l) * (column + 1) // 3
        t, b = t + (b - t) * row // 3, t + (b - t) * (row + 1) // 3
    return l, t, r, b


def monitors():
    """(place in real pixels, scale, Qt's screen) of each monitor, from left to right."""
    found = []
    for screen in QApplication.screens():
        g, k = screen.geometry(), screen.devicePixelRatio()  # Qt: the corner in real pixels, the size not
        found.append(((g.x(), g.y(), g.x() + round(g.width() * k), g.y() + round(g.height() * k)), k, screen))
    return sorted(found, key=lambda one: one[0][:2])


def within(x, y, area):
    return area[0] <= x < area[2] and area[1] <= y < area[3]


def shared(a, b):
    """How many pixels two rectangles have in common."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def size(text, k):
    """A tag with 12 points of text, in real pixels."""
    return round((10 * len(text) + 8) * k), round(20 * k)


def places(rects, area, k):
    """Where the numbers go: beside the control or on its corner, never on more than half of it nor on each other."""
    tags, far = [], 40 * k
    for n, rect in enumerate(rects, 1):
        x, y, w, h = rect
        tw, th = size(str(n), k)
        near = [
            r
            for r in rects
            if r is not rect
            and r[0] < x + w + far
            and r[0] + r[2] > x - far
            and r[1] < y + h + far
            and r[1] + r[3] > y - far
        ]
        close = [
            t
            for t in tags
            if t[0] < x + w + far * 3
            and t[0] + t[2] > x - far * 3
            and t[1] < y + h + far * 3
            and t[1] + t[3] > y - far * 3
        ]
        best = None
        left, right, up, down, middle = x - tw // 2, x + w - tw // 2, y - th // 2, y + h - th // 2, y + (h - th) // 2
        spots = [
            (left, up),
            (left, down),
            (right, up),
            (right, down),
            (x - tw, middle),
            (x + w, middle),
            (x, y - th),
            (x, y + h),
            (x + 2, y + 2),
        ]
        spots += [
            (x + dx, y + dy) for dy in (-2 * th, h + th, 0) for dx in (-2 * tw, w + tw, 0)
        ]  # it is crowded: a little further away
        for sx, sy in spots:
            tag = min(max(sx, area[0]), area[2] - tw), min(max(sy, area[1]), area[3] - th), tw, th
            own = shared(tag, rect) / (w * h)
            cost = (
                own
                + sum(shared(tag, r) for r in near) / (tw * th) * 0.7
                + 20 * (own > 0.5)
                + sum(10 for t in close if shared(tag, t))
            )
            if best is None or cost < best[0]:
                best = cost, tag
            if cost < 0.3:
                break
        tags.append(best[1])
    return tags


# ---- what can be pressed


def norm(text):
    return names._norm(text)


def redundant(inner, outer):
    """A press on the inner control does what a press on the one around it does."""
    a, b = inner["kind"], outer["kind"]
    if (
        a == IMAGE
        and b not in (DOCUMENT, CUSTOM)
        or a == EDIT
        and b in ROWS | {COMBO}
        or norm(inner["title"]) == norm(outer["title"]) != ""
    ):
        return True
    if a == LINK and inner["title"] and norm(outer["title"]).startswith(norm(inner["title"])):
        return True
    return not inner["title"] and inner["rect"][2] * inner["rect"][3] > 0.6 * outer["rect"][2] * outer["rect"][3]


def around(outer, inner):
    a, b = outer["rect"], inner["rect"]
    return a[0] - 2 <= b[0] and a[1] - 2 <= b[1] and b[0] + b[2] <= a[0] + a[2] + 2 and b[1] + b[3] <= a[1] + a[3] + 2


def web(win):
    return win.cls.startswith("Chrome_WidgetWin")


def targets(win):
    """Everything in a window that can be pressed, from top to bottom: dict(title, kind, rect, hwnd, x, y)."""
    k = (wu.user32.GetDpiForWindow(win.hwnd) or 96) / 96
    page = web(win)
    l, t, sw, sh = wu.virtual_screen()
    l, t, r, b = max(l, win.rect[0]), max(t, win.rect[1]), min(l + sw, win.rect[2]), min(t + sh, win.rect[3])
    found = []
    for row in uia.on_screen(win):
        (x, y, w, h), kind, title = row["rect"], row["kind"], row["title"]
        # Only the part that can be seen.
        x, y, w, h = max(x, l), max(y, t), min(x + w, r) - max(x, l), min(y + h, b) - max(y, t)
        if min(w, h) < 4 or not (
            row["enabled"] or kind == EDIT and not title
        ):  # a password field says nothing about itself
            continue
        if (
            kind in PRESSABLE | {COMBO, EDIT, SLIDER, HEADER}
            and (title or not page or kind not in ROWS)  # nameless rows of a page are its bullet points
            or kind == DOCUMENT
            and not page
            or kind == IMAGE
            and 10 * k <= min(w, h)
            and max(w, h) <= 72 * k
            or kind == CUSTOM
            and title
            and w * h < 0.02 * (r - l) * (b - t)
        ):
            grip = (
                min(w // 2, h * 3 // 2) if win.exe == "explorer.exe" and kind in ROWS else w // 2
            )  # a file is held by its name, not by the empty rest of its line
            found.append(
                dict(
                    title=title,
                    kind=kind,
                    rect=tuple(row["rect"]),
                    seen=(x, y, w, h),
                    hwnd=win.hwnd,
                    x=x + grip,
                    y=y + h // 2,
                )
            )
    kept = []
    for one in found:  # the control around another one comes first
        if not any(around(other, one) and redundant(one, other) for other in kept):
            kept.append(one)
    kept = [
        one
        for one in kept
        if one["title"]
        or one["kind"] not in ROWS | {CUSTOM}
        or not any(other is not one and around(one, other) for other in kept)
    ]
    if len(kept) > PAGE:
        small = [
            one
            for one in kept
            if any(
                other is not one and other["kind"] in ROWS and around(other, one) and other["rect"] != one["rect"]
                for other in kept
            )
        ]
        kept = [one for one in kept if one not in small] if len(small) < len(kept) else kept
    return [one for one in kept if (top := wu.window_at(one["x"], one["y"])) and top.hwnd == win.hwnd]


def in_order(found, k=1):
    """Line by line, from left to right."""
    lines = []
    for one in sorted(found, key=lambda one: one["y"]):
        if not lines or one["y"] - lines[-1][0]["y"] > 12 * k:
            lines.append([])
        lines[-1].append(one)
    return [one for line in lines for one in sorted(line, key=lambda one: one["x"])]


def taskbar():
    find = wu.user32.FindWindowW
    find.restype = wu.wintypes.HWND
    return wu.info(find("Shell_TrayWnd", None))


def on_view(hwnd):
    return bool(wu.user32.IsWindowVisible(hwnd))


def front(own):
    """The window the user works in. It may be the desktop or the Start menu."""
    win = wu.foreground()
    if not win or win.pid == own:
        win = planning.front_window(own)
    return win if win and not wu.user32.IsIconic(win.hwnd) else None


def look(own, bar=False):
    """(window, what can be pressed there and in its menus, why not). It may take a while: not on the window's thread."""
    win = taskbar() if bar else front(own)
    if not win:
        return None, [], "There is no open window. Try “show numbers on the taskbar”."
    if wu.protected_reason(win):
        return (
            win,
            [],
            (
                "This window runs as administrator. My clicks don't arrive there."
                if wu.is_elevated(win.pid)
                else "This is a protected window, and I must not work there."
            )
            + " Say “switch to” and the name of an app.",
        )
    found = []
    for one in [*([] if bar else wu.popups(win)), win]:
        try:
            found += targets(one)
            if one is win and web(win) and len(found) < 25:
                time.sleep(0.35)  # a browser lists its page only after it was asked once
                again = targets(one)
                found = found[: len(found) - sum(t["hwnd"] == win.hwnd for t in found)] + again
        except (OSError, ValueError):
            pass
    return win, in_order(found, (wu.user32.GetDpiForWindow(win.hwnd) or 96) / 96), ""


def called(found, name, what):
    """The controls that answer to a spoken name equally well."""
    fits = [(round(names._fit(name, one["title"], one["kind"]), 1), one) for one in found]
    if what == "exact":
        fits = [(fit, one) for fit, one in fits if fit >= 4]
    kinds = names.WHAT[what][1] if what in names.WHAT else set()
    if kinds and any(fit >= 0.8 and one["kind"] in kinds for fit, one in fits):
        fits = [(fit, one) for fit, one in fits if one["kind"] in kinds]
    best = max((fit for fit, _ in fits), default=0)
    hits = [one for fit, one in fits if fit == best >= 0.8]
    return [one for one in hits if one["kind"] in ROWS] or hits  # the chat in the list, not its name above the messages


def asks(one, how="click"):
    """What has to be asked before this is clicked: "", "ask", or what the answer has to name. A chat is only opened by it."""
    title, kind = one.get("title", ""), one.get("role", one.get("kind"))
    if (
        how in ("right", "move")
        or kind in ROWS | {TAB, EDIT, COMBO, DOCUMENT}
        or kind not in (BUTTON, CHECK)
        and len(title.split()) > 6
    ):
        return ""
    return intent.act(title)


# ---- what is shown


class Badges(Surface):
    """What lies over one monitor: numbers beside the controls, or the grid. Painted in real pixels, whatever the scaling is."""

    def __init__(self, area, k, screen):
        super().__init__(True)
        self.area, self.k, self.tags, self.field, self.mark = area, k, [], None, None
        self.setGeometry(screen.geometry())

    def number(self, rects, texts):
        self.tags = [SimpleNamespace(text=text, rect=rect) for text, rect in zip(texts, rects)]

    def grid(self, field):
        """Lines and digits. A small field stays free, and the digits stand beside it."""
        self.field, k = field, self.k
        l, t, r, b = field
        tw, th = size("9", k)
        self.small = r - l < 9 * tw or b - t < 6 * th
        if self.small:
            w, h = 3 * (tw + round(10 * k)), 3 * (th + round(8 * k))
            left = r + round(24 * k) if r + round(24 * k) + w <= self.area[2] else l - round(24 * k) - w
            top = min(max((t + b - h) // 2, self.area[1]), self.area[3] - h)
            l, t, r, b = left, top, left + w, top + h
        inset = round((5 if self.small else 4) * k)
        self.number(
            [(x + inset, y + inset, tw, th) for x, y, _, _ in (cell((l, t, r, b), str(n)) for n in range(1, 10))],
            "123456789",
        )

    def line(self, p, *ends):
        for color, width in ((INK, 4), (PAPER, 2)):
            p.setPen(QPen(color, max(1, width * self.k)))
            p.drawLine(*ends)

    def paintEvent(self, event):
        p, k = QPainter(self), self.k
        p.scale(1 / k, 1 / k)
        p.translate(-self.area[0], -self.area[1])
        if self.field:
            l, t, r, b = self.field
            out = round(4 * k) if self.small else 0
            xs, ys = [l + (r - l) * n // 3 for n in range(4)], [t + (b - t) * n // 3 for n in range(4)]
            for n, (x, y) in enumerate(zip(xs, ys)):
                if n in (0, 3):
                    x, y = x + (out if n else -out), y + (out if n else -out)
                    self.line(p, x, t - out, x, b + out)
                    self.line(p, l - out, y, r + out, y)
                elif self.small:  # only marks at the edge, so that what is under it can be seen
                    for a, z in ((t - 3 * out, t - out), (b + out, b + 3 * out)):
                        self.line(p, x, a, x, z)
                    for a, z in ((l - 3 * out, l - out), (r + out, r + 3 * out)):
                        self.line(p, a, y, z, y)
                else:
                    self.line(p, x, t, x, b)
                    self.line(p, l, y, r, y)
        p.setRenderHint(QPainter.Antialiasing)
        if self.mark:
            for color, width in ((INK, 5), (PAPER, 2)):
                p.setPen(QPen(color, width * k))
                p.drawEllipse(QRectF(self.mark[0] - 11 * k, self.mark[1] - 11 * k, 22 * k, 22 * k))
        font = QFont()
        font.setFamilies(["Segoe UI", "Arial"])
        font.setPixelSize(round(16 * k))  # 12 points
        font.setBold(True)
        p.setFont(font)
        for tag in self.tags:
            box = QRectF(*tag.rect)
            p.setPen(QPen(INK, 1.5 * k))
            p.setBrush(PAPER)
            p.drawRoundedRect(box.adjusted(k * 0.75, k * 0.75, -k * 0.75, -k * 0.75), 3 * k, 3 * k)
            p.drawText(box, Qt.AlignCenter, tag.text)
        p.end()


class Reach:
    """Listens for all of this. `on`: a number or a field is expected, or it scrolls."""

    def __init__(self, desk):
        self.d = desk
        self.boards, self.found, self.shown, self.page = [], [], [], 0
        self.area = self.path = self.scale = None  # the grid: monitor, digits so far
        self.how, self.mark, self.last = "click", None, None
        self.held, self.sign = [], None
        self.turn, self.looking, self.gone = 0, False, 0.0
        self.watched = ()
        self.clock = QTimer(desk, interval=200, timeout=self.check)
        self.release = QTimer(desk, singleShot=True, timeout=self.forget)

    @property
    def on(self):
        return bool(self.boards or self.rolling)

    @property
    def rolling(self):
        step = self.d.plan.active
        return bool(step and step.kind == "roll")

    def tell(self, text):
        self.d.listener.tell(text)

    def stop(self):
        """“Stop”: everything is hidden, forgotten and released."""
        self.turn += 1
        self.looking = False
        self.mark, self.gone = None, 0.0
        self.hide()
        self.hold([])

    # ---- hearing
    def hear(self, text):
        """True when the phrase was for this. Quick: whatever takes time runs in a thread."""
        plan = self.d.plan
        key = re.sub(r"\b(show|hide|open|mouse)(grid|numbers)\b", r"\1 \2", bare(text.replace("-", " ")))
        if self.rolling and self.pace(key, text):
            return True
        if m := HOLDING.fullmatch(key):
            if self.may():
                self.take(m[1])
            return True
        if (m := RELEASE.fullmatch(key)) and (self.held or m[1] not in ("it", "them", "all", "key", "keys")):
            return self.let_go(m[1])
        if self.held and (m := PRESS.fullmatch(tidy(text))) and keys(m[1], own=True):
            return self.press(m[1], text)
        if m := SHOW.fullmatch(key):
            if self.may() and self.free(text):
                self.numbers(bool(m["bar"]))
            return True
        if (m := GRID.fullmatch(key)) and (rest := self.where(m["rest"].strip())) is not None:
            if self.may() and self.free(text):
                self.grid(*rest)
            return True
        if m := ROLL.fullmatch(key):
            if self.may() and self.free(text):
                self.roll(m["way"] or "down")
            return True
        if key in AGAIN and self.last and plan.steps and plan.steps[-1].kind in MINE and not plan.busy:
            self.last()
            return True
        if self.boards and self.choose(key):
            return True
        if not self.boards and re.fullmatch(
            r"(?:hide|close|turn off)(?: the| all| these| those)*(?: mouse)?(?: numbers?| grid)", key
        ):
            self.tell("There are no numbers on the screen.")
            return True
        if not self.boards and self.gone and time.monotonic() - self.gone < 10 and digits(key):
            self.tell("The window has changed. Say “show numbers” again.")
            return True
        if key in ("drag", "drag here", "drag it here", "drop it here") and self.mark:
            self.tell("Say “show grid” and go to the second place first.")
            return True
        return self.by_name(text)

    def may(self):
        if self.d.mode() == "drive":
            return True
        self.tell("I am in view mode. Say “drive mode” first.")
        return False

    def free(self, text):
        """One thing after the other. What was started here is over in a moment, then the phrase is heard once more."""
        plan = self.d.plan
        if plan.active and plan.active.kind in MINE:
            if self.rolling:
                self.send("stop")
            turn = self.turn
            QTimer.singleShot(150, lambda: turn == self.turn and self.hear(text))
        elif plan.let_go():
            self.after(text, self.turn)
        elif plan.active or plan.todo and not plan.hold:
            self.tell("I am still working. Say “stop” first, or wait a moment.")
        else:
            return True
        return False

    def after(self, text, turn):
        """Hear it once more as soon as the task that only watched something is gone."""
        if turn == self.turn:
            QTimer.singleShot(50, lambda: self.after(text, turn)) if self.d.task else self.hear(text)

    def choose(self, key):
        """A word for the numbers or the grid on the screen."""
        grid = self.area is not None
        if HIDE.fullmatch(key) and not (
            key == "no" and (self.d.plan.asked or self.d.pending_q)
        ):  # that “no” answers a question
            self.mark = None
            self.hide()
            return True
        if not grid and key in ("more numbers", "next numbers", "other numbers", "more", "the other numbers"):
            self.page += PAGE
            if self.page >= len(self.found):
                self.page = 0
            self.draw()
            return True
        if grid and key in ("undo that", "undo", "undo it", "back", "go back", "one back", "previous"):
            self.path = self.path[:-1]
            self.draw()
            return True
        if m := re.fullmatch(r"(?:drag|drop)(?: it| that)?(?: here| there)?(?: to (?:number |field )?([\w ]+))?", key):
            if m[1] is None or digits(m[1]):
                return self.drag_here(digits(m[1] or ""))
        if (
            (m := re.fullmatch(r"drag (?:number )?(.+?) (?:to|onto|on|into) (?:number )?(.+)", key))
            and not grid
            and digits(m[1])
            and digits(m[2])
        ):
            ends = [self.numbered(digits(n)) for n in m.groups()]
            if all(ends):
                self.drag(*ends, "drag")
            return True
        m = HOW.fullmatch(re.sub(r" (?:there|here|it|that|this)$", "", key))
        n = digits(m["n"]) if m else ""
        if not grid and not n and (one := self.placed(key)):
            self.act(one, self.how, key)
            return True
        if not m or m["n"] and not n or not n and not m["how"]:
            return False
        how = {"right": "right", "doubl": "double", "move": "move", "mark": "mark", "move ": "move"}.get(
            (m["how"] or "")[:5], "click" if m["how"] in ("click", "tap") else ""
        )
        if grid:
            if n and not self.deeper(n) or not how:
                return True
            l, t, r, b = self.field()
            self.at((l + r) // 2, (t + b) // 2, how)
        elif not n:
            if not how:
                return False
            self.how = how
            self.tell("Which number?")
        elif one := self.numbered(n):
            self.act(
                one,
                how or self.how,
                f"{ {'double': 'double click', 'right': 'right click'}.get(how or self.how, how or self.how) } {n}",
            )
        return True

    def placed(self, key):
        """“The second one”, “play number two”, “the last”: one of these numbers, said as people say it."""
        m = PLACED.fullmatch(key)
        n = m and (PLACES.get(m["place"]) or int(digits(m["n"] or "") or 0))
        return self.shown[n - 1 if n > 0 else n] if n and abs(n) <= len(self.shown) else None

    def numbered(self, n):
        if 0 < int(n) <= len(self.shown):
            return self.shown[int(n) - 1]
        self.tell("There is no such number.")

    def act(self, one, how, label):
        if how == "mark":
            self.mark = one
            self.draw()
            self.tell("Marked. Now show me the second place.")
        else:
            self.point(one, how, label)

    # ---- numbers
    def read(self, work, then, late, slow=None):
        """Ask the windows in a thread. One that hangs must not make Freefall hang. `slow`: what to do when they answer with an error."""
        self.turn += 1
        turn, self.looking = self.turn, True

        def over(result, error=None):
            if turn != self.turn or not self.looking:
                return
            self.looking = False
            if error and not isinstance(error, (OSError, ValueError)):
                record(error)
            try:
                then(result) if error is None or slow is None else slow()
            except Exception as problem:  # nobody would hear that anything went wrong
                record(problem)
                self.tell("That did not work. Please say it again.")

        self.d.plan.job(work, over)
        QTimer.singleShot(
            int(PATIENCE * 1000),
            lambda: turn == self.turn and self.looking and (setattr(self, "looking", False), late()),
        )

    def numbers(self, bar=False):
        own = self.d.plan.own()

        def then(result):
            win, found, why = result or (None, [], "")
            if why or not found:
                return self.tell(why or "I can't see any controls here. Try “show grid”.")
            self.show(found)
            if self.boards:
                self.tell("Say a number." if len(found) <= PAGE else "There are more. Say a number, or “more numbers”.")

        self.hide()
        self.read(lambda: look(own, bar), then, lambda: self.tell("This window does not answer. Try “show grid”."))

    def show(self, rows, how="click"):
        """Numbers on just these controls: dict(title, kind, rect) each, as `targets` or `names` found them."""
        win = front(self.d.plan.own())
        self.hide()
        self.found = [
            row
            if "x" in row
            else dict(
                row,
                hwnd=row.get("hwnd") or (win.hwnd if win else 0),
                x=row["rect"][0] + row["rect"][2] // 2,
                y=row["rect"][1] + row["rect"][3] // 2,
            )
            for row in rows
        ]
        self.how, self.page = how, 0
        self.watch(win)
        self.draw()

    def watch(self, win):
        """What must stay as it is for the numbers to be true."""
        popups = {one["hwnd"] for one in self.found} - {win and win.hwnd}
        self.watched = (win.hwnd if win else 0, wu.window_rect(win.hwnd) if win else None, popups)

    def check(self):
        """The numbers go with the window they belong to, and when something else is done."""
        plan, now = self.d.plan, wu.foreground()
        busy = self.d.task and not (plan.active and plan.active.kind in MINE)
        hwnd, rect, popups = self.watched or (0, None, ())
        moved = (
            self.area is None
            and hwnd
            and (
                now
                and now.pid != plan.own()
                and now.hwnd != hwnd
                and now.hwnd not in popups
                or wu.window_rect(hwnd) != rect
                or not all(on_view(one) for one in popups)
            )
        )
        if busy or moved:
            self.gone = time.monotonic() if self.area is None else 0.0
            self.hide(False)

    def hide(self, forget=True):
        for board in self.boards:
            board.close()
            board.deleteLater()
        self.boards, self.found, self.shown, self.area, self.path, self.how = [], [], [], None, None, "click"
        self.clock.stop()
        if forget:
            self.gone = 0.0

    def draw(self):
        """Put it on the monitors: the numbers of this page, or the grid."""
        boards = []
        self.shown = self.found[self.page : self.page + PAGE]
        for area, k, screen in monitors():
            mine = (
                [(n, one) for n, one in enumerate(self.shown, 1) if within(one["x"], one["y"], area)]
                if self.area is None
                else []
            )
            marked = self.mark and within(self.mark["x"], self.mark["y"], area)
            if not mine and not marked and self.area != area:
                continue
            board = next((one for one in self.boards if one.area == area and one.k == k), None) or Badges(
                area, k, screen
            )
            board.field = None
            if self.area == area:
                board.grid(self.field())
            else:
                board.number(
                    places([one.get("seen") or one["rect"] for _, one in mine], area, k), [str(n) for n, _ in mine]
                )
            board.mark = (self.mark["x"], self.mark["y"]) if marked else None
            boards.append(board)
        for old in self.boards:
            if old not in boards:
                old.close()
                old.deleteLater()
        self.boards = boards
        try:
            for board in boards:
                board.reveal()  # never without being left out of pictures
                board.update()
        except RuntimeError:
            self.hide()
            return self.tell("Windows does not let me show that here.")
        self.gone = 0.0
        self.clock.start()

    # ---- the grid
    def where(self, rest):
        """(monitor or None for the one in use, digits) from what follows “grid”. None: it was about something else."""
        if not rest:
            return None, ""
        if n := digits(rest):
            return None, n
        m = re.fullmatch(
            r"(?:(?:screen|monitor|display) (?P<a>\w+)|(?P<b>\w+) (?:screen|monitor|display))(?: (?P<n>[\w ]+))?", rest
        )
        if not m or m["n"] and not digits(m["n"]):
            return None
        word = m["a"] or m["b"]
        if word not in ("other", "next", "this") and word not in PLACES and not digits(word):
            return None
        return (word if word in ("other", "next", "this") else PLACES.get(word) or int(digits(word))), digits(
            m["n"] or ""
        )

    def grid(self, which, path):
        screens = monitors()
        win = front(self.d.plan.own())
        x, y = ((win.rect[0] + win.rect[2]) // 2, (win.rect[1] + win.rect[3]) // 2) if win else wu.cursor()
        used = next(
            (n for n, one in enumerate(screens) if one[0] == self.area or self.area is None and within(x, y, one[0])), 0
        )
        if which in ("other", "next"):
            used = (used + 1) % len(screens)
        elif isinstance(which, int):
            if not -1 <= which <= len(screens):
                return self.tell(
                    f"There {'is only one screen' if len(screens) == 1 else f'are {len(screens)} screens'}."
                )
            used = which - 1 if which > 0 else len(screens) - 1
        self.hide()
        self.area, self.scale, self.path = screens[used][0], screens[used][1], ""
        if not path or self.deeper(path):
            self.draw()

    def field(self):
        return cell(self.area, self.path)

    def deeper(self, path):
        if "0" in path:
            self.tell("There is no such field.")
            self.draw()
            return False
        for digit in path:
            l, t, r, b = cell(self.area, self.path + digit)
            if min(r - l, b - t) < 8 * self.scale:  # 6 points
                self.tell("It does not get smaller. Say “click”.")
                break
            self.path += digit
        self.draw()
        return True

    # ---- clicking and dragging
    def place(self, one):
        return dict(
            x=one["x"],
            y=one["y"],
            hwnd=one["hwnd"],
            **(dict(title=one["title"], role=one["kind"], rect=one["rect"]) if one.get("rect") else {}),
        )

    def at(self, x, y, how):
        """A place without a name. What lies there is looked up, because it may be a “Pay” button."""

        def unsure():
            self.ask(
                "I can't tell what lies there. Click it anyway",
                "" if how in ("right", "move") else "ask",
                lambda yes=True: then(None) if yes else self.tell("Okay, I left it."),
            )

        def then(one):
            if one == "nothing listed":
                return unsure()
            self.act(
                dict(spot, under=one),
                how,
                f"{ {'double': 'double click', 'right': 'right click'}.get(how, how) } in the grid",
            )

        if not (spot := self.spot(x, y)):
            return
        if how == "mark":
            self.path = ""
            return self.act(spot, how, "")
        self.read(
            lambda: self.under(spot),
            then,
            lambda: self.ask(
                "I can't tell in time what lies there. Click it anyway",
                "" if how in ("right", "move") else "ask",
                lambda yes=True: then(None) if yes else self.tell("Okay, I left it."),
            ),
            unsure,
        )

    def spot(self, x, y):
        win = wu.window_at(x, y)
        if not win:
            return self.tell("There is nothing at this place.")
        return dict(x=x, y=y, hwnd=win.hwnd, title="", kind=0, rect=None)

    @staticmethod
    def under(spot):
        """The smallest control at this place."""
        win = wu.window_at(spot["x"], spot["y"])
        if win and not (all_ := targets(win)):
            return "nothing listed"  # a game or a remote desktop: nobody knows whether “Pay” is there
        over = [one for one in all_ if around(one, dict(rect=(spot["x"], spot["y"], 1, 1)))] if win else []
        return min(over, key=lambda one: one["seen"][2] * one["seen"][3], default=None)

    def point(self, one, how, label):
        self.hide()
        if how == "click" and one.get("request"):  # a song is played and checked, not only clicked
            return self.d.plan.extend([Step("run", one["request"])], one["request"], first=True)
        named = one.get("under") or one
        act = asks(named, how)
        there = {
            **self.place(named if act else one),
            "x": one["x"],
            "y": one["y"],
        }  # what was asked about must still be there

        def go(yes=True):
            if yes:
                self.last = lambda: self.point(one, how, label)
                self.do("point", label, how=how, hold=list(self.held), **there)
            else:
                self.tell("Okay, I left it.")

        self.ask(f"Click “{' '.join(named['title'].split())[:60]}”", act, go)

    def ask(self, what, act, go):
        if not act:
            return go()
        act = "" if act in ("ask", "deaf") else act
        self.d.question(f"{what}. Shall I?", go, act)

    def drag_here(self, n):
        """From the marked place to this one."""
        if not self.mark:
            self.tell("Say “mark” at the first place, then go to the second one and say “drag”.")
        elif self.area is None and n:
            if one := self.numbered(n):
                self.drag(self.mark, one, "drag")
        elif self.area is None:
            self.tell("Say “drag to” and a number.")
        elif not n or self.deeper(n):
            l, t, r, b = self.field()
            if spot := self.spot((l + r) // 2, (t + b) // 2):
                start = self.mark
                self.read(
                    lambda: self.under(spot),
                    lambda one: self.drag(start, dict(spot, under=None if one == "nothing listed" else one), "drag"),
                    lambda: self.drag(start, spot, "drag"),
                )
        return True

    def drag(self, start, end, label):
        if self.held:
            return self.tell(f"I can't hold {self.spelled()} while I drag. Say “release everything” first.")
        self.hide()

        def go(yes=True):
            if yes:
                self.mark, self.last = None, lambda: self.drag(start, end, label)
                self.do("drag", label, start=self.place(start), end=self.place(end))
            else:
                self.tell("Okay, I left it.")

        self.ask("This goes into the Recycle Bin", "ask" if BIN.search((end.get("under") or end)["title"]) else "", go)

    def do(self, kind, label, **order):
        plan = self.d.plan
        paused = plan.hold
        if not self.may():
            return

        def over(outcome):
            if paused and plan.todo:
                plan.hold = paused  # a paused task waits for “continue”, not for a click in between
            if outcome.get("status") != "done" and not outcome.get("say"):
                self.tell(str(outcome.get("summary") or "That did not work."))

        self.used()
        plan.local(kind, label, over, **order)

    def by_name(self, text):
        """“Right click voice test”, “drag it to Documents”, and “click Save” when there are several."""
        d, plan, said = self.d, self.d.plan, tidy(text)
        click, drag = CLICK.fullmatch(said), DRAG.fullmatch(said)
        if not (click or drag) or d.mode() != "drive" or not plan.enabled():
            return False
        if plan.active or plan.todo or plan.unplanned or plan.asked or plan.more or d.pending_q:
            return False  # it belongs to what is being done
        if drag:
            from ffdrive import router, window_actions

            if window_actions.plan(text, router.parse) is not None:
                return False  # a window, not something in it
        wanted = [names.request("click " + name) for name in (drag.groups() if drag else (click[2],))]
        if not all(wanted):
            return False
        how, own = click and click[1].lower() or "click", plan.own()

        def then(result):
            win, found, why = result or (None, [], "")
            hits = [called(found, *one) for one in wanted]
            if drag:
                missing = next((one[0] for one, hit in zip(wanted, hits) if len(hit) != 1), "")
                if not missing:
                    return self.drag(hits[0][0], hits[1][0], said)
                if plan.eyes:
                    return plan.hear(text, True)  # the AI sees where these things are
                if not found:
                    return self.tell(
                        why or "I can't see any controls here. Say “show grid”, go to the thing and say “mark”."
                    )
                self.show(found)
                return self.tell(
                    f"I am not sure where {missing} is. Say “drag”, the number of the thing, “to”, and the number of the place."
                )
            if len(hits[0]) > 1 and not plan.eyes:  # the AI sees which of them is meant, and asks when it does not
                self.show(hits[0], how)
                return self.tell("I see several. Which number?")
            one = next(iter(hits[0]), None)
            if one and (how != "click" or self.held or one["hwnd"] != win.hwnd or not names.usable(win, own)):
                return self.point(one, how, said)
            plan.hear(text, True)  # one thing with that name: the plan clicks it and checks what happened

        self.hide()
        self.read(lambda: look(own), then, lambda: plan.hear(text, True))
        return True

    # ---- scrolling on
    def roll(self, way):
        if self.area is not None:
            l, t, r, b = self.field()
        elif win := front(self.d.plan.own()):
            l, t, r, b = win.rect
        else:
            return self.tell("There is no open window.")
        if spot := self.spot((l + r) // 2, (t + b) // 2):
            self.hide()
            self.last = lambda: self.roll(way)
            self.do("roll", f"scroll {way}", way=way, x=spot["x"], y=spot["y"], hwnd=spot["hwnd"])

    def pace(self, key, text):
        """A word for the scrolling. Another command ends it, talk in the room does not."""
        word = PACE.get(key)
        if m := ROLL.fullmatch(key) or re.fullmatch(
            r"(?:scroll |go )?(?:the other way|(?P<way>up|down))(?: again)?", key
        ):
            word = m["way"] or word or ("down" if m.re is ROLL else None)
        if word:
            self.send(word)
        elif planning.REQUEST.search(text):
            self.send("stop")
        return bool(word)

    def send(self, word):
        self.d.send(dict(cmd="reply", id="pace", text=word))

    # ---- held keys
    def take(self, words):
        wanted = self.named(words)
        self.hold([key for key in MODIFIERS if key in {*self.held, *wanted}])
        self.tell(f"{self.spelled()} is held." if len(self.held) == 1 else f"{self.spelled()} are held.")

    @staticmethod
    def named(words):
        return {
            {"control": "ctrl", "option": "alt", "windows": "win"}.get(word, word) for word in re.findall(KEY, words)
        }

    def let_go(self, words):
        gone = self.named(words) or set(self.held)
        had = self.held
        self.hold([key for key in had if key not in gone])
        self.tell("Released." if had else "No key is held.")
        return True

    def press(self, what, text):
        combo = keys("+".join(self.held) + "+" + keys(what, own=True), own=True)
        if not combo:
            self.tell("I must not press that.")
        elif re.fullmatch(r"shift\+delete(?: x\d+)?", combo):
            self.d.question(
                "Shift is held, so this would delete it for good. Shall I?",
                lambda ok: self.combine(combo, text) if ok else self.tell("Okay, I left it."),
                "delete",
            )
        else:
            self.combine(combo, text)
        return True

    def combine(self, combo, text):
        self.used()
        self.d.plan.extend([Step("press", combo, said=text)], text)

    def hold(self, held):
        self.held = held
        self.d.pill.sign(self.spelled() if held else "")
        self.used()

    def used(self):
        self.release.start(int(HELD * 1000)) if self.held else self.release.stop()

    def forget(self):
        gone = self.spelled()
        self.hold([])
        self.tell(f"I released {gone}.")

    def spelled(self):
        return " and ".join({"ctrl": "Control", "win": "the Windows key"}.get(key, key.title()) for key in self.held)
