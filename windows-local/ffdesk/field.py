"""The black field below the blossom. It stands there while nobody listens: a click, or Ctrl+Alt+F, opens it, and then it takes what is typed.
For a question that wants a yes or a no it holds the two buttons.

It is always black, whatever colours are worn, like the answers. It takes the keyboard only when it is clicked or called.
"""

import math

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPalette, QPen
from PySide6.QtWidgets import QAbstractButton, QLineEdit, QWidget

from . import colours, glass

AIR = 16  # around the capsule, for its shadow
QUIET = "#9a9aa3"  # words that only say what could stand there
HINT = "Ask or type"


class Ask(QLineEdit):
    """What is typed. One line, as long as it has to be."""

    toPlainText = QLineEdit.text
    setPlainText = QLineEdit.setText


class Knob(QAbstractButton):
    """A sign in the field that can be pressed."""

    def __init__(self, field, sign, hint, then):
        super().__init__(field)
        self.field, self.sign, self.on, self.solid = field, sign, False, False
        self.setToolTip(hint)
        self.setAccessibleName(hint)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)  # the keyboard stays where it is
        self.setAttribute(Qt.WA_Hover)
        self.clicked.connect(lambda _=False: then())

    def paintEvent(self, event):
        from .kit import glyphs

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, hot = QRectF(self.rect()), self.underMouse()
        if self.solid:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 255 if hot else 232))
            p.drawEllipse(r.adjusted(1, 1, -1, -1))
            # An arrow that points up
            c, k = r.center(), r.height() * 0.17
            p.setPen(QPen(QColor(glass.INK), r.height() * 0.075, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(QPointF(c.x(), c.y() + 1.25 * k), QPointF(c.x(), c.y() - 1.25 * k))
            p.drawPolyline(
                [
                    QPointF(c.x() - k, c.y() - 0.25 * k),
                    QPointF(c.x(), c.y() - 1.25 * k),
                    QPointF(c.x() + k, c.y() - 0.25 * k),
                ]
            )
        else:
            if hot:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawEllipse(r)
            p.setPen(QColor(255, 255, 255, 255 if hot or self.on else 190))
            p.setFont(glyphs(r.height() * 0.5))
            p.drawText(r, Qt.AlignCenter, self.sign)
        p.end()


class Word(QAbstractButton):
    """“Yes” or “No”."""

    def __init__(self, field, text, main, then):
        super().__init__(field)
        self.field, self.main = field, main
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover)
        self.clicked.connect(lambda _=False: then())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, hot = QRectF(self.rect()), self.underMouse()
        p.setPen(Qt.NoPen)
        fill = QColor(colours.get(glass.worn).main) if self.main else QColor(255, 255, 255, 46 if hot else 28)
        p.setBrush(fill.lighter(116) if self.main and hot else fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(QColor(glass.PAPER))
        p.setFont(glass.face(self.field.LETTER * self.field.k, 430))
        p.drawText(r, Qt.AlignCenter, self.text())
        p.end()


class Field(QWidget):
    """`shape`: "" when it is not there, "rest", "open" while something is typed, "ask" for yes and no."""

    LETTER = 13.5
    SIZE = dict(rest=(168, 32), open=(460, 40), ask=(172, 38))

    def __init__(self, status):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.status, self.d, self.k = status, status.desk, 1.0
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Freefall")
        self.setMouseTracking(True)
        self.shape, self.wide, self.high, self.solid, self.hot = "", 0.0, 0.0, 0.0, False
        self.hint = HINT
        self.entry = Ask(self)
        self.entry.setMaxLength(4000)
        self.entry.setFrame(False)
        self.entry.setStyleSheet(
            f"QLineEdit {{background:transparent;border:none;padding:0;color:{glass.PAPER};selection-background-color:#5a5a64;selection-color:{glass.PAPER}}}"
        )
        shades = self.entry.palette()
        shades.setColor(QPalette.PlaceholderText, QColor(QUIET))
        self.entry.setPalette(shades)
        self.entry.setPlaceholderText(HINT)
        self.entry.setAccessibleName("Ask Freefall")
        self.entry.setContextMenuPolicy(Qt.NoContextMenu)
        self.entry.installEventFilter(self)
        self.entry.returnPressed.connect(self.send)
        self.entry.textChanged.connect(lambda _: self.place_parts())
        self.mic = Knob(self, "\ue720", "Listen", lambda: self.d.toggle_microphone())
        self.gear = Knob(self, "\ue713", "Settings", lambda: self.d.open_settings())
        self.go = Knob(self, "", "Send", self.send)
        self.go.solid = True
        self.no, self.yes = (
            Word(self, "No", False, lambda: self.d.answer_with(False)),
            Word(self, "Yes", True, lambda: self.d.answer_with(True)),
        )
        self.way = QVariantAnimation(self, duration=230, easingCurve=QEasingCurve.OutCubic)
        self.way.valueChanged.connect(self.step)
        self.way.finished.connect(self.arrived)
        self.from_, self.to = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        self.left = QTimer(self, singleShot=True, interval=160, timeout=self.leave)

    # ---- where it is
    def fit(self):
        """In the middle below the blossom, large enough for its widest shape. What is not painted lets every click through."""
        self.k = k = self.status.k
        wide, high = (
            max(w for w, _ in self.SIZE.values()) * k + 2 * AIR,
            max(h for _, h in self.SIZE.values()) * k + 2 * AIR,
        )
        self.resize(math.ceil(wide), math.ceil(high))
        top, panel = self.status.y() + self.status.TOP * k, self.d.handsfree.panel
        if self.shape == "ask" and panel.isVisible() and panel.place == "top":
            top = panel.y() + panel.capsule().bottom() + 9 * k  # the question stands above its buttons
        self.move(round(self.status.x() + self.status.width() / 2 - self.width() / 2), round(top - AIR))
        self.entry.setFont(glass.face((self.LETTER + 1) * k, 430))
        self.place_parts()

    def capsule(self):
        return QRectF(self.width() / 2 - self.wide / 2, AIR, self.wide, self.high)

    def place_parts(self):
        """Everything in the field goes with its ends."""
        k, r = self.k, self.capsule()
        side = min(r.height() - 6 * k, 30 * k)
        mid = r.center().y()

        def put(part, x, wide=side):
            part.setGeometry(round(x), round(mid - side / 2), round(wide), round(side))

        there, open_ = bool(self.shape), self.shape == "open"
        grown = there and self.wide > 0.8 * self.SIZE[self.shape][0] * k
        plain = there and self.shape != "ask"
        full = open_ and bool(self.entry.text().strip())
        put(self.mic, r.left() + 4 * k)
        put(self.gear, r.right() - side - 4 * k - (side + 3 * k if full else 0))
        put(self.go, r.right() - side - 4 * k)
        for part, seen in (
            (self.mic, plain and grown),
            (self.gear, plain and grown),
            (self.go, full and grown),
            (self.entry, open_),
            (self.no, self.shape == "ask" and grown),
            (self.yes, self.shape == "ask" and grown),
        ):
            if part.isVisibleTo(self) != seen:
                part.setVisible(seen)
        x = r.left() + side + 12 * k
        self.entry.setGeometry(
            round(x),
            round(r.top() + 2),
            max(10, round(r.right() - x - (2 * side if full else side) - 14 * k)),
            round(r.height() - 4),
        )
        half = (r.width() - 14 * k) / 2
        put(self.no, r.left() + 5 * k, half)
        put(self.yes, r.right() - 5 * k - half, half)

    # ---- its shapes
    def take(self, shape):
        """Go over into this shape. From nothing it begins as wide as the pill that was there."""
        if shape == self.shape:
            return
        was, self.shape = self.shape, shape
        self.left.stop()
        if shape and (not was or "ask" in (was, shape)):
            self.fit()
        if not was and shape:
            pill = self.status.pill()
            self.wide, self.high, self.solid = max(pill.width(), 60 * self.k), pill.height(), 0.0
        if was == "ask" and self.d.handsfree.panel.raised:
            self.d.handsfree.panel.away()  # the question makes room at once
        if was == "open":
            self.entry.clear()
            self.hint = HINT
        self.mic.on = self.d.listener.active
        size = self.SIZE.get(shape)
        self.from_ = self.wide, self.high, self.solid
        self.to = (
            (size[0] * self.k, size[1] * self.k, 1.0)
            if size
            else (self.status.pill().width(), self.status.pill().height(), 0.0)
        )
        self.place_parts()
        self.way.stop()
        if shape and not self.isVisible():
            self.status.reveal(self)
        if self.d.theme.reduce or not self.isVisible():
            self.wide, self.high, self.solid = self.to
            self.arrived()
        else:
            self.way.setStartValue(0.0)
            self.way.setEndValue(1.0)
            self.way.start()

    def step(self, u):
        u = float(u)
        self.wide, self.high, self.solid = (a + (b - a) * u for a, b in zip(self.from_, self.to))
        self.solid = min(1.0, self.solid * 1.6) if self.shape else self.solid
        self.place_parts()
        self.update()
        self.status.update()

    def arrived(self):
        self.place_parts()
        self.update()
        self.status.update()
        if not self.shape:
            self.hide()

    # ---- typing
    def open(self, hint=""):
        """Somebody wants to type. The keyboard goes here, and the window they worked in is kept in mind."""
        self.d.track_foreground()
        self.hint = hint or self.hint
        self.entry.setPlaceholderText(self.hint)
        self.take("open")
        self.raise_()
        self.activateWindow()
        self.entry.setFocus(Qt.OtherFocusReason)

    def leave(self, back=False):
        """Typing is over. `back`: the keyboard goes back to the window from before."""
        if self.shape != "open":
            return
        self.take("rest")
        self.status.arrange()
        if back:
            self.d.focus_back()

    def send(self):
        text = self.entry.text().strip()
        if text:
            self.d.run(text)
            if not self.entry.text().strip():  # it was taken
                self.leave(True)

    def eventFilter(self, what, event):
        if what is self.entry:
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.entry.clear()
                if self.d.pending_q or self.d.plan.asked:
                    self.d.stop_task()  # no answer is an answer too
                self.leave(True)
                return True
            if event.type() == QEvent.FocusOut and self.shape == "open" and not self.entry.text().strip():
                self.left.start()  # they clicked somewhere else
            if event.type() == QEvent.FocusIn:
                self.left.stop()
        return super().eventFilter(what, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.shape == "rest" and self.capsule().contains(event.position()):
            self.open()

    def mouseMoveEvent(self, event):
        inside = self.shape == "rest" and self.capsule().contains(event.position())
        if inside != self.hot:
            self.hot = inside
            self.setCursor(Qt.IBeamCursor if inside else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        self.hot = False
        self.update()

    # ---- painting
    def paintEvent(self, event):
        if self.wide <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.capsule()
        glass.capsule(p, r, None, self.solid)
        if self.hot:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self.shape == "rest" and self.solid > 0.5:
            p.setPen(QColor("#d4d4da" if self.hot else QUIET))
            p.setFont(glass.face(self.LETTER * self.k, 430))
            p.setOpacity(min(1.0, (self.solid - 0.5) * 2))
            metrics = QFontMetricsF(p.font())
            p.drawText(
                QPointF(r.left() + 40 * self.k, r.center().y() + metrics.capHeight() / 2),
                metrics.elidedText(HINT, Qt.ElideRight, r.width() - 74 * self.k),
            )
        p.end()
