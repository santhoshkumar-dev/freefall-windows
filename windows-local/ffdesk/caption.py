"""What Freefall answers: words on a black capsule below the blossom, written by its pen. Nothing is spoken.

No click lands on it, no picture of the screen shows it, and it goes away by itself once it can be read. A question stays.
"""

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from . import glass
from .theme import protect

LETTERS = 52.0  # that many a second, and never longer than LONGEST seconds
LONGEST = 1.3
AIR = 26  # around the capsule: for its shadow and the pen


def plain(line):
    """One line without blanks to spare. The two strokes of an address are set a little apart: this typeface makes one of them."""
    return " ".join(line.split()).replace("//", "/\u200a/")


class Caption(QWidget):
    def __init__(self, desk=None):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.desk = desk
        self.larger, self.place = 1.0, "top"
        self.lines = []
        self.text = self.left = ""  # what is shown, and what of it did not fit
        self.waits = ""  # an open question
        self.size_, self.many = 30.0, False
        self.anchor, self.raised = None, False  # raised: a question, where otherwise the pill or the field stands
        self.since = self.gone = 0.0
        self.dismiss = QTimer(self, singleShot=True, timeout=self.clear)
        self.clock = QTimer(self, interval=16, timerType=Qt.PreciseTimer, timeout=self.step)

    def tune(self, size=15, place="top"):
        """How large, and where: "top", "bottom" or "pointer"."""
        self.larger, self.place = size / 15, place

    # ---- coming and going
    def clear(self):
        self.dismiss.stop()
        self.anchor = None
        if self.isVisible() and not self.gone and not (self.desk and self.desk.theme.reduce):
            self.gone = time.monotonic()
            self.clock.start()
        else:
            self.away()

    def away(self):
        self.clock.stop()
        self.gone = 0.0
        self.hide()

    def linger(self):
        """The user speaks again: the answer stays a little, because they may mean it: “make that red”."""
        if self.isVisible() and not self.gone and self.text != self.waits:
            self.dismiss.start(6000)

    def taken(self, name):
        """The answer is changed: from now on it is something drawn."""
        if name == "answer":
            self.dismiss.stop()
            self.away()

    def lend(self, only_look=False):
        """The answer as something drawn, when it is short enough for that."""
        if not self.isVisible() or self.gone or self.many or len(self.lines) != 1:
            return None
        from .overlay import Thing

        r = self.capsule().translated(self.x(), self.y())
        return Thing(
            "text", "answer", at=r.center(), text=self.lines[0], size=self.size_, ink=QColor(glass.PAPER), capsule=True
        )

    def stay(self, question):
        """An open question stays on the screen until it is answered. Something else may take its place for a moment."""
        question = plain(question)
        if question:
            if not self.isVisible() or self.gone:
                self.present(question)
            elif self.text == question:
                self.dismiss.stop()
        elif self.waits and self.text == self.waits and self.isVisible():
            self.dismiss.start(1200)
        self.waits = question

    # ---- what it shows
    def present(self, text, finished=False):
        """A text, or a list of many lines that stays for a minute."""
        many = not isinstance(text, str)
        texts = [plain(line) for line in (text if many else text.split("\n")) if line.strip()]
        if not texts:
            return
        self.dismiss.stop()
        same = self.isVisible() and not self.gone and "\n".join(texts) == self.text
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area, k = screen.availableGeometry(), min(1.7, max(0.9, screen.geometry().height() / 1080))
        self.text, self.left, self.many, self.gone = "\n".join(texts), "", many, 0.0
        letters = len(self.text)
        # As large as text in Windows. “Larger captions” makes it larger
        self.size_ = (13.5 if many else 17 if letters <= 84 else 15.5 if letters <= 220 else 14.5) * k * self.larger
        font = glass.face(self.size_, 430)
        metrics, line = QFontMetricsF(font), self.size_ * 1.38
        widest = min(area.width() - 120, (480 if many or letters > 220 else 440) * k * max(1.0, self.larger * 0.8))
        most = max(1, int((area.height() * 0.72) / line))
        self.lines = []
        for one in texts:
            while one and len(self.lines) < most:
                n = len(one)
                if metrics.horizontalAdvance(one) > widest:
                    low, high = 1, len(one)
                    while low < high:  # how many letters fit
                        middle = (low + high + 1) // 2
                        low, high = (
                            (middle, high) if metrics.horizontalAdvance(one[:middle]) <= widest else (low, middle - 1)
                        )
                    n = one.rfind(" ", 0, low + 1) if one.rfind(" ", 0, low + 1) > 0 else low
                    if len(self.lines) == most - 1:
                        self.left = "" if many else one[n:].strip()
                        self.lines.append(one[:n].rstrip() + " …")
                        break
                self.lines.append(one[:n].rstrip())
                one = one[n:].lstrip()
        wide = max(metrics.horizontalAdvance(s) for s in self.lines)
        air = self.air()
        self.setGeometry(
            *self.spot(
                area,
                k,
                math.ceil(wide + 2 * air[0]) + 2 * AIR,
                math.ceil(line * len(self.lines) + 2 * air[1]) + 2 * AIR,
            )
        )
        if not same:
            self.since = time.monotonic()
        if not self.isVisible():
            protect(self)
            self.show()
        self.clock.start()
        self.update()
        if finished:
            self.dismiss.start(
                60000 if many else 4600 + 66 * letters
            )  # until it can be read. The next request clears it anyway

    def air(self):
        """Between the words and the edge of the capsule."""
        return (
            (self.size_ * 0.74, self.size_ * 0.36) if len(self.lines) == 1 else (self.size_ * 1.15, self.size_ * 0.85)
        )

    def spot(self, area, k, wide, high):
        """Where on the screen."""
        if self.place == "pointer":
            at = self.anchor = self.anchor or QCursor.pos()
            x, y = at.x() + 6 - AIR, at.y() + 26 - AIR
        else:
            x = area.center().x() - wide // 2
            asks = (
                self.desk is not None and self.desk.asks()
            )  # then the two buttons stand below it, and nothing between it and the blossom
            self.raised = asks and self.place == "top"
            y = (
                area.bottom() - high - 10
                if self.place == "bottom"
                else area.top() + round((58 if asks else 97) * k) - AIR
            )
        return (
            max(area.left() + 6 - AIR, min(x, area.right() - wide - 6 + AIR)),
            max(area.top() + 6 - AIR, min(y, area.bottom() - high - 6 + AIR)),
            wide,
            high,
        )

    def capsule(self):
        return QRectF(self.rect()).adjusted(AIR, AIR, -AIR, -AIR)

    # ---- painting
    def step(self):
        now = time.monotonic()
        if self.gone and now - self.gone > 0.2:
            return self.away()
        if not self.gone and now - self.since > self.writes() + 0.3:
            self.clock.stop()
        self.update()

    def writes(self):
        """Seconds until all of it is written."""
        return 0.001 if self.many or self.desk and self.desk.theme.reduce else min(LONGEST, len(self.text) / LETTERS)

    def paintEvent(self, event):
        p = QPainter(self)
        self.draw(p, time.monotonic())
        p.end()

    def draw(self, p, now):
        if not self.lines:
            return
        p.setRenderHint(QPainter.Antialiasing)
        if self.gone:
            p.setOpacity(max(0.0, 1 - (now - self.gone) / 0.2))
        came, long = now - self.since, self.writes()
        u, rest = min(1.0, came / long), sum(map(len, self.lines))
        letters = math.ceil(rest * u)
        font, (x, y), full = glass.face(self.size_, 430), self.air(), self.capsule()
        metrics, line = QFontMetricsF(font), self.size_ * 1.38
        shown = []
        for one in self.lines:
            shown.append(one[:letters])
            letters -= len(one)
            if letters <= 0:
                break
        single, dot = len(self.lines) == 1, self.size_ * 0.36
        wide = metrics.horizontalAdvance(shown[0]) if single else full.width() - 2 * x
        r = QRectF(full.left(), full.top(), wide + 2 * x, line * (len(shown) if u < 1 else len(self.lines)) + 2 * y)
        left = r.left() + x
        writes = single and came < long + 0.16 and not self.many
        if writes:  # the capsule runs out into the pen
            r.setRight(r.right() - self.size_ * 0.3 * (1 - max(0.0, came - long) / 0.16))
        end = (
            QPointF(r.right() + self.size_ * 0.12, r.center().y())
            if single
            else QPointF(
                left + metrics.horizontalAdvance(shown[-1]) + dot * 1.3, r.top() + y + line * (len(shown) - 0.5)
            )
        )
        writing = came < long + 0.16 and not self.many
        glass.capsule(p, r, None if single else self.size_ * 1.25)
        if writes:
            glass.drip(p, r, end, dot * (1 - max(0.0, came - long) / 0.16) + 0.01)
        p.setPen(QPen(QColor(glass.PAPER)))
        p.setFont(font)
        for n, one in enumerate(shown):
            p.drawText(QPointF(left, r.top() + y + line * (n + 0.5) + metrics.capHeight() / 2), one)
        if writing:
            glass.pen(p, end, dot if single else dot * 0.8, QColor(glass.PAPER), 1 - max(0.0, came - long) / 0.16)
