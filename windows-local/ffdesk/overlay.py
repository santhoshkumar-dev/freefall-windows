"""The glass over the screen: the pointer of the agent, its pen, everything it writes and draws, and the ring before something is sent.

No click lands on it and no picture of the screen shows it. What is drawn stays until it is changed or erased.
"""

import ctypes
import math
import re
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from . import cursors, glass
from .status import FLAGS
from .theme import arc_lift, flight_duration, protect

SIZE = 22.0  # the pointer
HOME = 45.0  # seconds without work until the pointer goes back into the blossom
LETTERS = 38.0  # that many a second
_user = ctypes.windll.user32


def logical(x, y):
    # Per-monitor aware Qt uses physical top-lefts and logical extents on Windows.
    for screen in QApplication.screens():
        g = screen.geometry()
        k = screen.devicePixelRatio()
        if 0 <= x - g.x() < g.width() * k and 0 <= y - g.y() < g.height() * k:
            return QPointF(g.x() + (x - g.x()) / k, g.y() + (y - g.y()) / k)
    return None


def ratio(point):
    screen = QApplication.screenAt(point.toPoint()) or QApplication.primaryScreen()
    return screen.devicePixelRatio() if screen else 1.0


def physical(point):
    """The other way round."""
    screen = QApplication.screenAt(point.toPoint()) or QApplication.primaryScreen()
    g, k = screen.geometry(), screen.devicePixelRatio()
    return round(g.x() + (point.x() - g.x()) * k), round(g.y() + (point.y() - g.y()) * k)


class Flight:
    """The way of the pointer: a light arc."""

    def __init__(self, start, end, now, speed="normal"):
        self.start, self.end, self.time = start, end, now
        delta = end - start
        dx, dy = delta.x(), delta.y()
        d = max(0.001, math.hypot(dx, dy))
        normal = QPointF(-dy / d, dx / d)
        if dx > 0 or (dx == 0 and dy < 0):
            normal *= -1
        self.control = (start + end) * 0.5 + normal * arc_lift(d)
        self.duration = flight_duration(d, speed)

    def at(self, now):
        e = glass.ease((now - self.time) / self.duration)
        return self.start * (1 - e) ** 2 + self.control * (2 * e * (1 - e)) + self.end * e**2


POINT = re.compile(r"\s*(?:[-•*–]|\d{1,3}[.)])\s+")  # a point of a list


def wrapped(text, metrics, wide):
    """A text with its lines broken so that none is wider than that. The lines of one point stand below each other."""
    out, blank = [], max(1.0, metrics.horizontalAdvance(" "))
    for line in text.split("\n"):
        if metrics.horizontalAdvance(line) <= wide:
            out.append(line)
            continue
        head = POINT.match(line)
        room = " " * round(metrics.horizontalAdvance(head[0]) / blank) if head else ""
        now = head[0].rstrip() if head else ""
        for word in line[head.end() if head else 0 :].split():
            longer = f"{now} {word}" if now.strip() else now + word
            if now.strip() and metrics.horizontalAdvance(longer) > wide:
                out.append(now)
                longer = room + word
            while metrics.horizontalAdvance(longer) > wide and len(longer) > 8:  # an address without a single space
                cut = max(4, int(len(longer) * wide / metrics.horizontalAdvance(longer)) - 1)
                out.append(longer[:cut])
                longer = room + longer[cut:]
            now = longer
        out.append(now)
    return "\n".join(out)


class Thing:
    """Something that is drawn: words, a line, an arrow, a circle, a box."""

    def __init__(
        self,
        kind,
        name,
        *,
        at=None,
        points=(),
        text="",
        size=30.0,
        ink="",
        width=3.0,
        filled=False,
        capsule=False,
        radius=0.0,
        wide=0.0,
        high=0.0,
        bold=False,
        italic=False,
        font="",
    ):
        self.kind, self.name, self.at, self.points = kind, name, at or QPointF(), list(points)
        self.text, self.size, self.ink, self.width = text, float(size), QColor(ink), float(width)
        self.whole = text  # as it was given, before its lines were broken
        self.filled, self.capsule, self.radius, self.wide, self.high = (
            filled,
            capsule,
            float(radius),
            float(wide),
            float(high),
        )
        self.bold, self.italic, self.font = bold, italic, font
        self.since, self.long, self.old, self.kept, self.gone = 0.0, 0.0, None, 0, 0.0

    def fit(self, wide, high):
        """Break the lines of a long text. When it is too high it gets broader first, and then smaller, until all of it can be seen.
        `wide`, `high`: the room there is."""
        while True:
            for letters in (34, 46, 62):
                self.text = wrapped(
                    self.whole, QFontMetricsF(self.face()), min(wide - 1.6 * self.size, letters * self.size)
                )
                if self.box().height() <= high:
                    return
            if self.size <= 12:
                return
            self.size = max(12.0, self.size * 0.93)

    def face(self, size=None):
        return glass.face(size or self.size, 700 if self.bold else 430, self.italic, self.font)

    # ---- words
    def lines(self, letters=None):
        return (self.text if letters is None else self.text[:letters]).split("\n")

    def block(self, size=None, letters=None):
        """(width, height, height of a line) of the words."""
        size = size or self.size
        metrics = QFontMetricsF(self.face(size))
        lines = self.lines(letters)
        apart = size * (1.32 if len(lines) == 1 or self.capsule else 1.55)
        return max(metrics.horizontalAdvance(line) for line in lines), len(lines) * apart, apart

    def box(self, size=None):
        """What the finished words cover, with their capsule."""
        size = size or self.size
        wide, high, _ = self.block(size)
        air = (size * 0.74, size * 0.36) if self.capsule else (size * 0.1, 0)
        return QRectF(
            self.at.x() - wide / 2 - air[0], self.at.y() - high / 2 - air[1], wide + 2 * air[0], high + 2 * air[1]
        )

    # ---- shapes
    def path(self):
        if self.kind in ("line", "arrow"):
            return glass.smooth(self.points)
        path = QPainterPath()
        if self.kind == "circle":
            r = self.radius
            path.moveTo(self.at.x(), self.at.y() - r)
            path.arcTo(QRectF(self.at.x() - r, self.at.y() - r, 2 * r, 2 * r), 90, -360)
        else:
            path.addRoundedRect(
                QRectF(self.at.x() - self.wide / 2, self.at.y() - self.high / 2, self.wide, self.high), 3, 3
            )
        return path

    def area(self):
        if self.kind == "text":
            r = self.box()
            if self.old:
                r = r.united(self.old.box())
            grow = max(self.size, self.old.size if self.old else 0) * 0.9 + 34
            return r.adjusted(-grow, -grow, grow + self.size, grow)
        r = glass.reach(self.path(), self.width + (self.width * 8 if self.kind == "arrow" else 0)).adjusted(
            -10, -10, 10, 10
        )
        return r.united(self.old.area()) if self.old else r

    def first(self):
        """Where the pen begins."""
        if self.kind == "text":
            wide, high, line = self.block()
            before = self.text[: self.kept]
            edge = QFontMetricsF(self.face()).horizontalAdvance(before.split("\n")[-1])
            return QPointF(self.at.x() - wide / 2 + edge, self.at.y() - high / 2 + line * (before.count("\n") + 0.5))
        return self.points[0] if self.points else QPointF(self.at.x(), self.at.y() - (self.radius or self.high / 2))

    def begin(self, now, haste=1.0):
        """`haste`: many things at once are drawn faster."""
        self.since = now
        if self.kind == "text":
            letters = len(self.text) - self.kept
            self.long = min(1.6, max(0.12, letters / LETTERS)) / haste if letters else 0.32
        else:
            self.long = min(0.8, max(0.09, self.path().length() / 1700)) / haste
        return self

    def share(self, now):
        return 1.0 if not self.since else min(1.0, max(0.0, (now - self.since) / max(0.001, self.long)))

    def same(self, other):
        """What changes without being written anew: another colour, size or place."""
        self.old, self.kept = other, 0
        if self.kind == other.kind == "text":
            while self.kept < min(len(self.text), len(other.text)) and self.text[self.kept] == other.text[self.kept]:
                self.kept += 1

    def draw(self, p, now):
        """Draw it as far as it is. Where the pen is now, or None when it is done."""
        u = self.share(now)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if self.gone:
            p.setOpacity(max(0.0, 1 - (now - self.gone) / 0.22))
        try:
            return self.words(p, u, now) if self.kind == "text" else self.shape(p, u)
        finally:
            p.restore()

    def words(self, p, u, now):
        old = self.old if self.old and self.old.kind == "text" else None
        change = glass.ease(min(1.0, (now - self.since) / 0.34)) if old and self.since else 1.0
        size = old.size + (self.size - old.size) * change if old else self.size
        ink = glass.between(old.ink, self.ink, min(1.0, change * 3)) if old else self.ink
        grows = bool(old and abs(old.size - self.size) > 0.5)
        at = old.at + (self.at - old.at) * change if old else self.at
        writes = self.kept < len(self.text)
        letters = self.kept + math.ceil((len(self.text) - self.kept) * u) if writes else len(self.text)
        font = self.face(size)
        metrics = QFontMetricsF(font)
        full, high, line = self.block(size)
        shown = self.lines(letters)
        left, top = at.x() - full / 2, at.y() - high / 2
        dot = size * (0.36 if self.capsule else 0.4)
        end = QPointF(left + metrics.horizontalAdvance(shown[-1]) + dot * 1.45, top + line * (len(shown) - 0.5))
        writing = u < 1
        if self.capsule:
            now_wide = max(metrics.horizontalAdvance(one) for one in shown)
            r = QRectF(left - size * 0.74, top - size * 0.36, now_wide + size * 1.48, line * len(shown) + size * 0.72)
            if writing and writes and len(shown) == 1:
                r.setRight(r.right() - size * 0.3)
                end = QPointF(r.right() + size * 0.12, end.y())
            elif writing:  # only its colour changes: the pen touches it from outside
                end = QPointF(
                    r.right() + size * 0.34 * math.sin(math.pi * u), end.y() if len(shown) > 1 else r.center().y()
                )
                dot = size * 0.27
            glass.capsule(p, r, size * 1.02)
            if writing and not grows:
                glass.drip(p, r, end, dot)
        p.setPen(QPen(ink))
        p.setFont(font)
        for n, one in enumerate(shown):
            p.drawText(QPointF(left, top + line * (n + 0.5) + metrics.capHeight() / 2), one)
        if grows and change < 1:
            wide, tall = full + size * (1.48 if self.capsule else 0.2), high + size * (0.72 if self.capsule else 0)
            across, down = size * 0.72 + 8, size * 0.5 + 6
            glass.marquee(
                p, QRectF(at.x() - wide / 2 - across, at.y() - tall / 2 - down, wide + 2 * across, tall + 2 * down), now
            )
        if not writing or grows and not writes:
            return None
        # A changed colour is only touched with the pen, new words are written with it
        glass.pen(p, end, dot, ink, 1.0 if writes else 0.34 if self.capsule else 0.35 + 0.5 * math.sin(math.pi * u))
        return end

    def shape(self, p, u):
        path, pen = self.path(), QPen(self.ink, self.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        if self.old and u < 1:  # the one before makes room
            p.save()
            p.setOpacity(p.opacity() * (1 - u))
            self.old.shape(p, 1.0)
            p.restore()
        if self.filled:
            fill = QColor(self.ink)
            fill.setAlphaF(fill.alphaF() * glass.ease(u))
            p.fillPath(path, fill)
            return self.first() if u < 1 else None
        line, end = glass.part(path, glass.ease(u))
        p.strokePath(line, pen)
        if self.kind == "arrow" and u > 0.82 and len(self.points) > 1:
            p.strokePath(
                glass.head(
                    self.points[-1],
                    path.pointAtPercent(max(0.0, 1 - 14 / max(15.0, path.length()))),
                    self.width * 3.6 + 5,
                ),
                pen,
            )
        return end if u < 1 else None


class Surface(QWidget):
    """A clear window over everything that never takes the keyboard."""

    def __init__(self, through):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput if through else FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        if through:
            self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def reveal(self):
        if not self.isVisible():
            protect(self)
            self.show()


class Glass(Surface):
    """One for each screen."""

    def __init__(self, owner, screen):
        super().__init__(True)
        self.owner, self.monitor, self.dirty = owner, screen, QRect()
        self.setGeometry(screen.geometry())

    def renew(self, areas, any_):
        """Paint anew what has changed on this screen."""
        corner = self.geometry().topLeft()
        area = QRect()
        for one in areas:
            area |= one.toAlignedRect().translated(-corner) & self.rect()
        if not any_:
            if self.isVisible():
                self.hide()
        elif not self.isVisible():
            self.reveal()
        elif not (area | self.dirty).isEmpty():
            self.update(area | self.dirty)
        self.dirty = area

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        corner = QPointF(self.geometry().topLeft())
        p.translate(-corner)
        self.owner.paint(p, QRectF(event.rect()).translated(corner), time.monotonic())
        p.end()


class Overlay:
    def __init__(self, desk):
        self.d = desk
        self.surfaces, self.trail = [], []
        self.things, self.queue, self.now, self.going = (
            {},
            [],
            None,
            [],
        )  # drawn, still to be drawn, being drawn, fading away
        self.pos = QPointF()
        self.mode = "home"  # the pointer: home in the blossom, rest, fly, pen, or hand: then it is the pointer of Windows itself
        self.word = "idle"
        self.until = self.worked = self.touched = 0.0
        self.flight = self.after = self.token = self.yours = self.count = None
        self.ripples = []
        self.esc = self.shown = False
        self.lay = ()  # where the pointers were painted last
        self.timer = QTimer(desk, interval=16, timerType=Qt.PreciseTimer, timeout=self.step)
        if not desk.preview:
            cursors.undress(always=True)  # whatever happened before
            app = QApplication.instance()
            app.screenAdded.connect(self.rebuild)
            app.screenRemoved.connect(self.rebuild)
            app.aboutToQuit.connect(lambda: cursors.undress())
            self.rebuild()
            self.timer.start()

    def rebuild(self, *_):
        for surface in self.surfaces:
            surface.close()
            surface.deleteLater()
        self.surfaces = [Glass(self, s) for s in QApplication.screens()]
        for surface in self.surfaces:
            surface.monitor.geometryChanged.connect(surface.setGeometry)

    @property
    def away(self):
        """The pointer is not in the blossom."""
        return self.mode != "home"

    @property
    def marks(self):
        return list(self.things.values())

    def state(self, word):
        self.word = word
        self.until = time.monotonic() + 1.5 if word in ("done", "error") else 0
        if word == "working":
            self.worked = time.monotonic()
        elif word in ("idle", "done", "error", "waiting", "paused"):
            self.release()

    # ---- the pointer
    def start(self):
        """Where the pointer sets out."""
        if self.mode == "home":
            return self.d.pill.centre() if self.d.pill.isVisible() else QPointF(QCursor.pos())
        return QPointF(self.pos)

    def go(self, target, after=None, slow=False):
        """The drawn pointer flies there."""
        now = time.monotonic()
        self.flight = Flight(self.start(), target, now, "slow" if slow else "normal")
        if not slow:
            self.flight.duration = min(0.26, max(0.12, self.flight.duration * 1.5))
        if self.d.theme.reduce or not self.d.s.get("buddy", True):
            self.flight.duration = 0.001
        self.mode, self.after, self.worked = "fly", after, now

    def fly(self, e):
        """The task process is about to move the real pointer there, or to click. That pointer looks like the agent's meanwhile."""
        target = logical(e["x"], e["y"])
        self.worked = self.touched = time.monotonic()
        self.token = e.get("flight")
        if target is None:
            if self.token:
                self.d.send(dict(cmd="landed", id=self.token, ok=False))
            self.token = None
            return
        if self.token:  # the click waits for the pointer that is drawn
            return self.go(target, self.landed, slow=True)
        if not self.d.s.get("buddy", True):
            return
        if self.mode != "hand":
            place = logical(e["from_x"], e["from_y"]) if "from_x" in e else QPointF(QCursor.pos())
            if cursors.dress(SIZE, ratio(target)):
                self.yours, self.mode, self.flight = place, "hand", None
        self.pos = target
        if self.mode != "hand":
            return self.go(target)
        if e.get("verb") not in ("scroll", "drag", "ahead"):
            self.ripples.append((target, self.touched + 0.1))

    def landed(self):
        if self.token:
            self.d.send(dict(cmd="landed", id=self.token, ok=True))
        self.token = None

    def release(self, back=True):
        """The pointer of Windows belongs to the user again, and is where they had left it. The agent's stays where it was, drawn."""
        if self.mode != "hand":
            return
        cursors.undress()
        if back and self.yours is not None:
            _user.SetCursorPos(*physical(self.yours))
        self.yours, self.mode = None, "rest"

    # ---- drawing
    def ink(self, e):
        """Something to draw, change or erase. Places and sizes come in pixels of the screen."""
        now = time.monotonic()
        if e.get("do") == "erase":
            return self.erase(e.get("name") or "all")
        if not self.d.s.get("drawing", True) or self.d.preview and not e.get("shown"):
            return
        made = self.thing(e)
        if not made:
            return
        old = self.things.get(made.name) or next((one for one in reversed(self.queue) if one.name == made.name), None)
        if made.name == "answer" and not old:
            old = self.d.handsfree.panel.lend()  # the reply on the screen: it is changed where it stands
        if old:
            made.same(old)
        self.queue = [one for one in self.queue if one.name != made.name] + [made]
        self.worked = now
        self.release()

    def thing(self, e):
        kind = e.get("kind")
        at = logical(e["x"], e["y"]) if "x" in e else None
        points = [q for q in (logical(*point) for point in e.get("points") or ()) if q]
        if kind in ("line", "arrow") and len(points) < 2 or kind not in ("line", "arrow") and at is None:
            return None
        k = ratio(at or points[0])
        made = Thing(
            kind,
            str(e.get("name") or kind),
            at=at,
            points=points,
            text=str(e.get("text") or ""),
            size=max(9.0, min(220.0, float(e.get("size") or 30) / k)),
            ink=glass.colour(e.get("color"), glass.PAPER if e.get("capsule") else "#0b0b0c"),
            width=max(1.0, float(e.get("width") or 3) / k),
            filled=bool(e.get("filled")),
            capsule=bool(e.get("capsule")),
            radius=float(e.get("radius") or 0) / k,
            wide=float(e.get("w") or 0) / k,
            high=float(e.get("h") or 0) / k,
            bold=bool(e.get("bold")),
            italic=bool(e.get("italic")),
            font=str(e.get("font") or "")[:40],
        )
        if kind == "text":  # all of it stays on the screen
            g = QRectF((QApplication.screenAt(at.toPoint()) or QApplication.primaryScreen()).geometry()).adjusted(
                6, 6, -6, -6
            )
            made.fit(g.width() * 0.94, g.height() * 0.84)
            r = made.box()
            made.at += QPointF(
                max(0.0, g.left() - r.left()) - max(0.0, r.right() - g.right()),
                max(0.0, g.top() - r.top()) - max(0.0, r.bottom() - g.bottom()),
            )
            over = self.d.pill.cover().adjusted(-8, 0, 8, 16)
            if made.box().intersects(over):  # not below the pill
                made.at += QPointF(0, over.bottom() - made.box().top())
        return made

    def erase(self, name):
        """One thing, all whose names begin like that, or everything."""
        now, name = time.monotonic(), str(name).strip().casefold()
        for key in [
            key
            for key in self.things
            if name in ("all", "everything", key.casefold()) or key.casefold().startswith(name + "-")
        ]:
            gone = self.things.pop(key)
            gone.gone, gone.old = now, None
            self.going.append(gone)
        self.queue = [
            one
            for one in self.queue
            if not (name in ("all", "everything", one.name.casefold()) or one.name.casefold().startswith(name + "-"))
        ]
        if name in ("all", "everything", "answer"):
            self.d.handsfree.panel.clear()

    def home_(self):
        """Where the agent's pointer is, in pixels of the screen: it sets out from there."""
        return physical(self.start())

    def told(self):
        """What is drawn, for the model: it cannot see it in the pictures."""
        out = []
        answer = self.d.handsfree.panel.lend(only_look=True) if "answer" not in self.things else None
        for one in [
            *self.things.values(),
            *([self.now] if self.now and self.now.name not in self.things else []),
            *self.queue,
            *([answer] if answer else []),
        ]:
            k = ratio(one.at if not one.points else one.points[0])
            spec = dict(
                name=one.name,
                kind=one.kind,
                color=one.ink.name(),
                size=round(one.size * k),
                width=round(one.width * k),
                text=one.whole[:4000],
                capsule=one.capsule,
                filled=one.filled,
                radius=round(one.radius * k),
                w=round(one.wide * k),
                h=round(one.high * k),
            )
            spec.update({key: getattr(one, key) for key in ("bold", "italic", "font") if getattr(one, key)})
            if one.points:
                spec["points"] = [physical(q) for q in one.points]
            else:
                spec["x"], spec["y"] = physical(one.at)
            out.append(spec)
        return out[-60:]

    def draw(self, spec):
        """Marks from the engine that only answers questions."""
        if spec.get("ev") == "clear":
            return self.clear()
        shape, n = spec.get("shape", "note"), len(self.things) + len(self.queue)
        if shape in ("note", "answer", "text", "label") or "x" not in spec:
            return self.d.handsfree.panel.present(str(spec.get("text") or ""), True)
        x, y, w, h = spec["x"], spec["y"], spec.get("w", 0), spec.get("h", 0)
        if shape in ("box", "rect"):
            return self.ink(
                dict(kind="box", name=f"mark-{n}", x=x + w / 2, y=y + h / 2, w=w, h=h, color="red", width=4)
            )
        if shape == "arrow":
            ends = [(x, y), (x + w, y + h)]
            return self.ink(
                dict(
                    kind="arrow",
                    name=f"mark-{n}",
                    points=ends[::-1] if spec.get("reverse_x") else ends,
                    color="red",
                    width=4,
                )
            )
        self.ink(
            dict(
                kind="text",
                name=f"mark-{n}",
                x=x + 15,
                y=y + 15,
                text=str(spec.get("number", 1)),
                size=22,
                capsule=True,
                color="white",
            )
        )

    def ring(self, e):
        """The capsule with the ring beside something that is about to be sent."""
        if e.get("over"):
            self.count = None
            return
        at = logical(e["x"], e["y"]) if "x" in e else QPointF(self.pos)
        self.count = dict(
            at=at or QPointF(self.pos),
            text=str(e.get("text") or "Sending"),
            since=time.monotonic(),
            long=max(0.2, float(e.get("seconds") or 1)),
        )

    def clear(self):
        """The task is over, or another one begins. What was drawn for the user stays."""
        if self.token:
            self.d.send(dict(cmd="landed", id=self.token, ok=False))
        self.token = self.count = None
        self.ripples = []
        if self.mode == "fly":
            self.pos, self.flight, self.mode, self.after = self.flight.end, None, "rest", None

    def wipe(self):
        """Everything off the screen."""
        self.clear()
        self.erase("all")

    def shutdown(self):
        self.timer.stop()
        self.release()
        cursors.undress()
        for s in self.surfaces:
            s.close()

    # ---- moving
    def step(self):
        now, areas = time.monotonic(), []
        down = bool(_user.GetAsyncKeyState(27) & 0x8000)
        if down and not self.esc:
            if not self.d.task:  # a task presses this key itself, to close a menu
                self.wipe()
            if self.d.confirmation:
                self.d.cancel_confirm()
        self.esc = down
        if self.until and now >= self.until:
            self.until, self.word = 0, "idle"
        if self.mode == "hand" and now - self.touched > 0.5:
            real = QPointF(QCursor.pos()) - self.pos
            if math.hypot(real.x(), real.y()) > 14:
                self.release(back=False)  # the user has taken the mouse
        if self.flight:
            self.pos = self.flight.at(now)
            if now >= self.flight.time + self.flight.duration:
                self.pos, self.flight, self.mode = self.flight.end, None, "rest"
                after, self.after = self.after, None
                if after:
                    after()
        elif self.now:
            if self.now.share(now) >= 1:
                areas.append(self.now.area())
                self.pos = self.rest(self.now)
                self.now.old, self.now, self.mode = None, None, "rest"
        elif self.queue:
            one = self.queue.pop(0)
            self.d.handsfree.panel.taken(one.name)
            self.go(one.first(), lambda: self.write(one))
        elif self.mode == "rest" and self.word == "idle" and now - self.worked > HOME and not self.d.task:
            self.go(self.d.pill.centre() if self.d.pill.isVisible() else self.pos, self.home)
        if self.now:
            areas.append(self.now.area())
        # The pointers: painted anew only when they have moved
        lay = tuple(
            at for at in (QPointF(self.pos) if self.mode in ("rest", "fly") else None, self.yours) if at is not None
        )
        if lay != self.lay:
            areas += [self.round(at) for at in (*lay, *self.lay)]
            self.lay = lay
        for one in self.going[:]:
            areas.append(one.area())
            if now - one.gone > 0.24:
                self.going.remove(one)
        self.ripples = [one for one in self.ripples if now - one[1] < 0.34]
        areas += [QRectF(at.x() - 40, at.y() - 40, 80, 80) for at, _ in self.ripples]
        if self.count:
            areas.append(self.badge().adjusted(-14, -14, 14, 18))
            if now - self.count["since"] > self.count["long"] + 0.25:
                self.count = None
        any_ = bool(
            self.things
            or self.now
            or self.going
            or self.ripples
            or self.count
            or self.yours is not None
            or self.mode not in ("home", "hand")
            and self.d.s.get("buddy", True)
        )
        if any_ or self.shown:
            for surface in self.surfaces:
                surface.renew(areas, any_)
        self.shown = any_

    def write(self, one):
        """The pen is there: it begins."""
        one.begin(time.monotonic(), 1 + min(5.0, len(self.queue) * 0.35))
        self.things[one.name] = self.now = one
        self.mode = "pen"

    def home(self):
        self.mode = "home"

    @staticmethod
    def rest(one):
        """Where the pointer waits after it has drawn something."""
        r = one.box() if one.kind == "text" else one.path().boundingRect()
        return (
            QPointF(r.right() + 6, r.bottom() + 2)
            if one.kind == "text"
            else one.path().currentPosition() + QPointF(5, 5)
        )

    @staticmethod
    def round(at):
        return QRectF(at.x() - 30, at.y() - 30, 78, 78)

    def badge(self):
        """The capsule with the ring: above the button, a little to the right."""
        at, font = self.count["at"], glass.face(14, 600)
        wide = QFontMetricsF(font).horizontalAdvance(self.count["text"]) + 35 + 15
        g = QRectF((QApplication.screenAt(at.toPoint()) or QApplication.primaryScreen()).geometry())
        r = QRectF(at.x() + 8, at.y() - 52, wide, 32)
        r.moveLeft(min(max(g.left() + 6, r.left()), g.right() - wide - 6))
        if r.top() < g.top() + 6:
            r.moveTop(at.y() + 26)
        return r

    def paint(self, p, area, now):
        for one in [*self.going, *self.things.values()]:
            if one.area().intersects(area):
                end = one.draw(p, now)
                if end is not None and one is self.now:
                    self.pos = end
        if self.count:
            r, share = self.badge(), (now - self.count["since"]) / self.count["long"]
            glass.capsule(p, r)
            glass.ring(p, QPointF(r.left() + 18, r.center().y()), 15, share, 2.6)
            p.setPen(QPen(QColor(glass.PAPER)))
            font = glass.face(14, 600)
            p.setFont(font)
            p.drawText(QPointF(r.left() + 34, r.center().y() + QFontMetricsF(font).capHeight() / 2), self.count["text"])
        for at, since in self.ripples:
            u = (now - since) / 0.34
            if u > 0:
                for ink, width in ((glass.INK, 3.6), (glass.PAPER, 1.8)):
                    shade = QColor(ink)
                    shade.setAlphaF(0.75 * (1 - u))
                    p.setPen(QPen(shade, width))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(at, 5 + 17 * glass.out(u), 5 + 17 * glass.out(u))
        if self.yours is not None:
            glass.yours(p, self.yours)
        if self.d.s.get("buddy", True) and self.mode in ("rest", "fly"):
            tilt = 0.0
            if self.flight:
                ahead = self.flight.at(now + 0.03) - self.pos
                tilt = max(-16.0, min(16.0, ahead.x() * 0.5))
            glass.pointer(p, self.pos, SIZE, turn=tilt)
