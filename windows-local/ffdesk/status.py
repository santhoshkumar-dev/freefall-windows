"""The blossom at the top of the screen with its pill: what Freefall is doing right now, in a word or two.

It lies over everything and no click ever lands on it, except on the black round button that stops.
"""
import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from . import glass
from .theme import protect

FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
CHANGE = .28            # seconds from one look to the next
WIPE = .34              # seconds in which new words come in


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
        self.level = self.heard = 0.0       # how loud the user speaks
        self.behind, self.seen = None, 0.0  # what lies under the pill, tiny: for the frosted glass
        self.held = ""                      # keys that are held down
        self.beside = False                 # it steps aside for a click
        self.text = Words(self)
        self.button = Stop(self)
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
            grows = words.startswith(self.words[:max(4, len(self.words) - 6)]) and look == "hearing"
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
        self.k = min(1.7, max(.9, screen.geometry().height() / 1080)) if screen else 1.0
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
            self.fit()

    def centre(self):
        """The middle of the blossom on the screen: the pointer lives there."""
        return QPointF(self.x() + self.width() / 2, self.y() + self.MIDDLE * self.k)

    def cover(self):
        """What the blossom and the pill cover on the screen."""
        r = self.pill().translated(self.x(), self.y())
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
        self.button.setGeometry(QRect(round(self.x() + at.x() - side / 2), round(self.y() + at.y() - side / 2), side, side))

    def dodge(self):
        """The button lies over something that is to be clicked: it steps aside for a moment."""
        if self.button.isVisible():
            self.beside = True
            self.button.hide()
            QTimer.singleShot(1200, self.back)

    def back(self):
        self.beside = False
        if self.isVisible():
            self.reveal(self.button)

    @staticmethod
    def reveal(window):
        protect(window)
        window.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.hasten()
        if not self.beside:
            self.fit()
            self.reveal(self.button)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()
        self.button.hide()

    def closeEvent(self, event):
        self.button.close()
        super().closeEvent(event)

    def stopped(self):
        """The black button: it ends the task. When none runs it ends the listening."""
        d = self.desk
        if d.task or d.plan.busy or d.pending_q or d.confirmation:
            d.stop_task()
        elif d.listener.active:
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
        if now - self.seen > (.45 if self.look != "asleep" else 3) and not self.desk.preview:
            self.seen, new = now, self.peek()
            if new != self.behind:
                self.behind = new
                self.update()
        self.level += (self.heard - self.level) * (.5 if self.heard > self.level else .16)
        self.heard *= .72
        if abs(self.aim - self.wide) > .4:
            self.wide += (self.aim - self.wide) * .26
            self.fit()
        elif self.wide != self.aim:
            self.wide = self.aim
            self.fit()
        busy = now - self.since < CHANGE or now - self.told < WIPE + .1 or self.wide != self.aim or self.level > .04
        # A sleeping blossom hardly moves, and costs nothing
        self.clock.setInterval(16 if busy else 200 if self.look == "asleep" else 40 if self.look in ("working", "hearing") else 66)
        self.update(self.rect() if busy else QRectF(self.width() / 2 - 44 * self.k, 0, 88 * self.k, 64 * self.k).toAlignedRect())

    def paintEvent(self, event):
        p = QPainter(self)
        self.draw(p, time.monotonic())
        p.end()

    def draw(self, p, now):
        k, r = self.k, self.pill()
        p.setRenderHint(QPainter.Antialiasing)
        glass.frosted(p, r, behind=self.behind)
        room = QRectF(r.left() + self.LEFT * k, r.top(), max(1.0, self.wide), r.height())
        ink, came = QColor("#17171b"), now - self.told
        if self.old and came < .13:
            p.save()
            p.setOpacity(1 - came / .13)
            glass.faded(p, room, self.old, self.font_(), ink, 1.0, 30 * k, cut=True)
            p.restore()
        full = QFontMetricsF(self.font_()).horizontalAdvance(self.words)
        if self.look == "hearing" and full > self.aim + 1:
            glass.ending(p, room, self.words, self.font_(), ink, 26 * k)        # what is being said right now
        else:
            glass.faded(p, room, self.words, self.font_(), ink, glass.out(max(0.0, came - (.08 if self.old else 0)) / WIPE), 34 * k, cut=full > self.aim + 1)
        if not self.button.isVisible():
            glass.stop_sign(p, self.knob(r), self.KNOB * k)
        glow = 1 + (.03 * math.sin(now * 3.2) if self.look == "working" else 0)
        glass.blossom(p, QPointF(self.width() / 2, self.MIDDLE * k), self.FLOWER * k * glow, self.look, now, self.before, min(1.0, (now - self.since) / CHANGE), self.level, self.desk.theme.reduce, away=self.desk.overlay.away)
