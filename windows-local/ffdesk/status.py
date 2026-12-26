"""The blossom at the top of the screen with its pill: what Freefall is doing right now, in a word or two. It is all that there is of Freefall.

A click on it opens the black field to type in, see field.py, and the round button stops. When nobody listens the black field stands there
instead of the pill. While Freefall works with the mouse, no click lands on any of this but on that button.
"""

import math
import os
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from . import glass
from .field import Field
from .theme import protect

FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
CHANGE = 0.28  # seconds from one look to the next
WIPE = 0.34  # seconds in which new words come in


class Stop(QWidget):
    """The one place that can be clicked."""

    def __init__(self, owner):
        super().__init__(None, FLAGS)
        self.owner, self.hot = owner, False
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Stop")
        self.setAccessibleName("Stop")

    def enterEvent(self, event):
        self.hot = True
        self.update()

    def leaveEvent(self, event):
        self.hot = False
        self.update()

    def mousePressEvent(self, event):
        self.owner.stopped()

    def paintEvent(self, event):
        p = QPainter(self)
        # So much colour that a click counts everywhere on it, and so little that nobody sees it
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        glass.stop_sign(p, QPointF(self.width() / 2, self.height() / 2), self.owner.KNOB * self.owner.k, self.hot)
        p.end()


class Catch(QWidget):
    """What can be clicked besides that button: the blossom and the words. It cannot be seen."""

    def __init__(self, owner):
        super().__init__(None, FLAGS)
        self.owner = owner
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Type something")

    def mousePressEvent(self, event):
        self.owner.field.open()

    def paintEvent(self, event):
        p, one = QPainter(self), self.owner
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 1))
        p.drawEllipse(QPointF(self.width() / 2, one.MIDDLE * one.k), one.FLOWER * one.k / 2, one.FLOWER * one.k / 2)
        if one.shows_pill():
            p.drawRect(one.pill().adjusted(0, 0, -(one.RIGHT + one.KNOB + one.GAP / 2) * one.k, 0))
        p.end()


class Words:
    """`status.text.setText`, for whoever knows it by the old name."""

    def __init__(self, owner):
        self.owner = owner

    def setText(self, text):
        self.owner.say(text)

    def text(self):
        return self.owner.words


class Status(QWidget):
    WIDE, HIGH = 460, 120
    # Sizes as in Windows itself, for a screen of 1080 lines: the blossom and its middle, the pill, its words, its button, the space between them
    FLOWER, MIDDLE, TOP, TALL, LETTER, KNOB, LEFT, GAP, RIGHT, MOST = 50, 30, 52, 28, 13, 17, 12, 8, 6, 230

    def __init__(self, desk):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput)
        self.desk = desk
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.k = 1.0
        self.words, self.old, self.told = "Listening", "", 0.0
        self.look, self.before, self.since = "listening", None, 0.0
        self.wide, self.aim, self.moved = 0.0, 0.0, 0.0
        self.level = self.heard = 0.0  # how loud the user speaks
        self.behind, self.seen = None, 0.0  # what lies under the pill, tiny: for the frosted glass
        self.held = ""  # keys that are held down
        self.beside = False  # it steps aside for a click
        self.text = Words(self)
        self.away = self.full = False  # put away by the user; a film fills the screen
        self.button = Stop(self)
        self.catch = Catch(self)
        self.field = Field(self)
        self.clock = QTimer(self, interval=33, timerType=Qt.PreciseTimer, timeout=self.step)
        self.scale()

    # ---- what it says
    def say(self, words, look=None):
        """New words, and the look that goes with them: working, hearing, waiting, listening, asleep, error."""
        words, now = " ".join(str(words).split()), time.monotonic()
        if self.held and look != "error":
            words = f"{self.held} · {words}"
        if words != self.words:
            # While somebody speaks the words grow at the end: what stands there already does not come in anew
            grows = words.startswith(self.words[: max(4, len(self.words) - 6)]) and look == "hearing"
            self.old, self.words = "" if grows else self.words, words
            self.told = now - (WIPE if grows else 0)
            self.measure()
        if look and look != self.look:
            self.before, self.look, self.since = self.look, look, now
        self.hasten()

    def flash(self, words, seconds=2.6):
        """A short remark. Afterwards the pill shows again what goes on."""
        self.say(words, self.look if self.look != "hearing" else "listening")
        said = self.words

        def back():
            if self.words == said:
                self.desk.listener.rest() if self.desk.listener.active else self.desk.plan.show()

        QTimer.singleShot(round(seconds * 1000), back)

    def loud(self, level):
        """How loud it is at the microphone, 0 to 1."""
        self.heard = max(self.heard, min(1.0, level))

    def sign(self, keys):
        """Keys that are held down, "" when none are."""
        self.held, words = keys, self.words.removeprefix(self.held + " · ") if self.held else self.words
        self.say(words, self.look)

    # ---- where it is
    def scale(self):
        screen = self.screen_()
        self.k = min(1.7, max(0.9, screen.geometry().height() / 1080)) if screen else 1.0
        self.resize(round(self.WIDE * self.k), round(self.HIGH * self.k))
        self.measure()
        self.wide = self.aim

    @staticmethod
    def screen_():
        return QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()

    def place(self):
        if screen := self.screen_():
            self.scale()
            g = screen.availableGeometry()
            self.move(g.center().x() - self.width() // 2, g.top() + round(3 * self.k))
            self.behind = None
            self.field.fit()
            self.fit()

    def centre(self):
        """The middle of the blossom on the screen: the pointer lives there."""
        return QPointF(self.x() + self.width() / 2, self.y() + self.MIDDLE * self.k)

    def cover(self):
        """What the blossom and the pill cover on the screen."""
        r = (
            self.field.capsule().translated(self.field.x(), self.field.y())
            if self.field.shape
            else self.pill().translated(self.x(), self.y())
        )
        return r.united(QRectF(self.centre().x() - 34 * self.k, self.y(), 68 * self.k, self.TOP * self.k))

    def font_(self):
        return glass.face(self.LETTER * self.k, 580)

    def measure(self):
        room = QFontMetricsF(self.font_()).horizontalAdvance(self.words)
        self.aim, self.moved = min(room, self.MOST * self.k), time.monotonic()

    def pill(self):
        """The pill in this window, as wide as it is at the moment."""
        k = self.k
        wide = self.wide + (self.LEFT + self.GAP + self.KNOB + self.RIGHT) * k
        return QRectF(self.width() / 2 - wide / 2, self.TOP * k, wide, self.TALL * k)

    def knob(self, r):
        """The middle of the button in the pill."""
        return QPointF(r.right() - (self.RIGHT + self.KNOB / 2) * self.k, r.center().y())

    def fit(self):
        """The button goes with the end of the pill."""
        at, side = self.knob(self.pill()), round((self.KNOB + 6) * self.k)
        self.button.setGeometry(
            QRect(round(self.x() + at.x() - side / 2), round(self.y() + at.y() - side / 2), side, side)
        )
        self.catch.setGeometry(self.geometry())
        self.catch.update()

    # ---- what stands below the blossom
    def shows_pill(self):
        return not self.field.shape

    def resting(self):
        """Nobody listens and nothing is done."""
        d = self.desk
        return bool(self.field.shape) and not (d.listener.active or d.task or d.plan.busy)

    def arrange(self):
        """The pill while Freefall listens or works, two buttons for a question that wants a yes or no, and else the black field."""
        d, field = self.desk, self.field
        if d.closing or d.preview:
            return
        if self.away or self.full or d.busy_window():
            return self.hide()
        works = bool(d.task or d.plan.busy or d.plan.thinking)
        if not self.isVisible():
            self.place()
            self.reveal(self)
            if not self.isVisible():
                return
        if d.asks():
            field.take("ask")
        elif field.shape == "open" and (
            field.entry.hasFocus() or field.entry.text().strip() or field.left.isActive() or not works
        ):
            pass  # somebody is typing
        elif works or d.listener.wanted or d.listener.active:
            field.take("")
        else:
            field.take("rest")
        self.offer(works)

    def offer(self, works):
        """What can be clicked at the moment."""
        if self.beside:
            return
        for window, there in (
            (self.button, self.shows_pill()),
            (self.catch, not works and self.field.shape in ("", "rest")),
        ):
            if there != window.isVisible():
                self.fit()
                self.reveal(window) if there else window.hide()
        if self.field.isVisible():
            self.field.raise_()
        if self.button.isVisible():
            self.button.raise_()

    def put_away(self, on):
        """From the tray: not even the blossom is there. Its shortcut brings it back."""
        self.away = on
        self.arrange()

    def veil(self):
        """While a film or a game fills the screen and nobody listens, nothing of Freefall lies over it."""
        d = self.desk
        full = not (d.listener.wanted or d.task or d.plan.busy or self.field.shape in ("open", "ask")) and self.filled()
        if full != self.full:
            self.full = full
            self.arrange()

    def filled(self):
        from ffdrive import winutil as wu

        front = wu.foreground()
        if (
            not front
            or front.pid == os.getpid()
            or front.cls in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow")
        ):
            return False
        if wu.user32.IsZoomed(front.hwnd) and wu.user32.GetWindowLongW(front.hwnd, -16) & 0xC40000:
            return False  # only maximized: where the taskbar hides itself, that covers the whole screen as well. A film takes the frame away
        near = wu.user32.MonitorFromWindow
        return tuple(front.rect) == tuple(wu.monitor_rect_for(front.hwnd)) and near(front.hwnd, 2) == near(
            int(self.winId()), 2
        )

    def dodge(self):
        """Something below is to be clicked: whatever could catch that click steps aside for a moment."""
        self.beside = True
        for window in (self.button, self.catch, *([self.field] if self.field.shape == "rest" else [])):
            window.hide()
        QTimer.singleShot(1200, self.back)

    def back(self):
        self.beside = False
        if self.isVisible():
            if self.field.shape and not self.field.isVisible():
                self.reveal(self.field)
            self.arrange()

    @staticmethod
    def reveal(window, tries=8):
        """Show it, but only once Windows keeps it out of pictures of the screen. While the PC is locked it refuses that for a while."""
        try:
            protect(window)
        except RuntimeError:
            window.hide()
            if tries:
                QTimer.singleShot(400, window, lambda: Status.reveal(window, tries - 1))
            return
        window.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.hasten()
        self.fit()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()
        for window in (self.button, self.catch, self.field):
            window.hide()
        if self.field.shape != "open":
            self.field.shape = ""

    def closeEvent(self, event):
        for window in (self.button, self.catch, self.field):
            window.close()
        super().closeEvent(event)

    def stopped(self):
        """The black button: it ends the task. When none runs it ends the listening."""
        d = self.desk
        if d.task or d.plan.busy or d.pending_q or d.confirmation:
            d.stop_task()
        elif d.listener.active or d.listener.wanted:
            d.listener.toggle()

    # ---- moving
    def hasten(self):
        if self.isVisible() and not self.desk.theme.reduce:
            self.clock.start(16)
        self.update()

    def peek(self):
        """The colours under the pill, in 14 x 4 dots. They are only painted here, and forgotten with the next look."""
        r = self.pill().toAlignedRect().adjusted(-6, -6, 6, 6).translated(self.pos())
        screen = QApplication.screenAt(self.geometry().center())
        if not screen:
            return None
        corner = screen.geometry().topLeft()
        shot = screen.grabWindow(0, r.x() - corner.x(), r.y() - corner.y(), r.width(), r.height()).toImage()
        return None if shot.isNull() else shot.scaled(14, 4, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def step(self):
        now = time.monotonic()
        if now - self.seen > (0.45 if self.look != "asleep" else 3) and not self.desk.preview and self.shows_pill():
            self.seen, new = now, self.peek()
            if new != self.behind:
                self.behind = new
                self.update()
        self.level += (self.heard - self.level) * (0.5 if self.heard > self.level else 0.16)
        self.heard *= 0.72
        if abs(self.aim - self.wide) > 0.4:
            self.wide += (self.aim - self.wide) * 0.26
            self.fit()
        elif self.wide != self.aim:
            self.wide = self.aim
            self.fit()
        busy = now - self.since < CHANGE or now - self.told < WIPE + 0.1 or self.wide != self.aim or self.level > 0.04
        # A sleeping blossom hardly moves, and costs nothing
        self.clock.setInterval(
            16
            if busy
            else 200
            if self.look == "asleep"
            else 120
            if self.resting()
            else 40
            if self.look in ("working", "hearing")
            else 66
        )
        self.update(
            self.rect() if busy else QRectF(self.width() / 2 - 44 * self.k, 0, 88 * self.k, 64 * self.k).toAlignedRect()
        )

    def paintEvent(self, event):
        p = QPainter(self)
        self.draw(p, time.monotonic())
        p.end()

    def draw(self, p, now):
        k, r = self.k, self.pill()
        p.setRenderHint(QPainter.Antialiasing)
        glow = 1 + (0.03 * math.sin(now * 3.2) if self.look == "working" else 0)
        shown = 1 - min(1.0, self.field.solid) if self.field.isVisible() else 1.0
        if shown > 0.02 and not (self.field.shape and self.field.way.state() != self.field.way.State.Running):
            p.save()
            p.setOpacity(shown)
            self.draw_pill(p, now, k, r)
            p.restore()
        look = "listening" if self.resting() else self.look
        glass.blossom(
            p,
            QPointF(self.width() / 2, self.MIDDLE * k),
            self.FLOWER * k * glow,
            look,
            now,
            self.before,
            min(1.0, (now - self.since) / CHANGE),
            self.level,
            self.desk.theme.reduce,
            away=self.desk.overlay.away,
        )

    def draw_pill(self, p, now, k, r):
        glass.frosted(p, r, behind=self.behind)
        room = QRectF(r.left() + self.LEFT * k, r.top(), max(1.0, self.wide), r.height())
        ink, came = QColor("#17171b"), now - self.told
        if self.old and came < 0.13:
            p.save()
            p.setOpacity(1 - came / 0.13)
            glass.faded(p, room, self.old, self.font_(), ink, 1.0, 30 * k, cut=True)
            p.restore()
        full = QFontMetricsF(self.font_()).horizontalAdvance(self.words)
        if self.look == "hearing" and full > self.aim + 1:
            glass.ending(p, room, self.words, self.font_(), ink, 26 * k)  # what is being said right now
        else:
            glass.faded(
                p,
                room,
                self.words,
                self.font_(),
                ink,
                glass.out(max(0.0, came - (0.08 if self.old else 0)) / WIPE),
                34 * k,
                cut=full > self.aim + 1,
            )
        if not self.button.isVisible():
            glass.stop_sign(p, self.knob(r), self.KNOB * k)
