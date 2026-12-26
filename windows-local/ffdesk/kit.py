"""The windows of Freefall and what is on them: light or dark grey, as Windows is. Only what can be pressed or is chosen wears the colour
that the user has picked. The words are set like the answers on the screen, and everything is painted here.
"""

import math
from types import SimpleNamespace as NS

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import colours, glass
from .common import Voiced

GREY = dict(
    light=dict(
        back="#f7f7f8",
        side="#eeeef0",
        card="#ffffff",
        field="#ffffff",
        line="#dcdce1",
        ink="#17171a",
        sub="#66666e",
        off="#c4c4cb",
        over="#e9e9ec",
        bad="#b42335",
    ),
    dark=dict(
        back="#1a1a1c",
        side="#131315",
        card="#232326",
        field="#131315",
        line="#35353a",
        ink="#f3f3f5",
        sub="#a1a1a9",
        off="#4d4d54",
        over="#2c2c30",
        bad="#ff8b93",
    ),
)
SIZES = dict(title=23, head=15.5, text=13.5, small=12.5)
ICONS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
LEFT = Qt.AlignLeft | Qt.AlignVCenter


def tone(theme):
    """The greys of today, the picked colour to fill something with (`main`, under white words), and the same as a line or as words (`lit`)."""
    one = colours.get(theme.scheme)
    return NS(
        **{name: QColor(value) for name, value in GREY["dark" if theme.dark else "light"].items()},
        main=QColor(one.main),
        lit=QColor(one.work[1] if theme.dark else one.main),
    )


def face(role="text"):
    return glass.face(SIZES.get(role, role), 430)


def glyphs(size):
    font = glass.face(size, 400)
    font.setFamilies(list(ICONS))
    return font


SLASHES = "/\u200a/"  # the typeface sets the two of “http://” so close that they look like one
AIRY = 1.2  # from one line to the next, more than the typeface has by itself


def flow(text, font, wide):
    """(the lines of a text that may be so wide: [(line, where it begins)], its height, its width)"""
    metrics = QFontMetricsF(font)
    step, found, y, most = metrics.height() * AIRY, [], 0.0, 0.0
    for part in text.split("\n"):
        layout = QTextLayout(part, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WordWrap)
        layout.setTextOption(option)
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(max(20.0, wide))
            found.append((part[line.textStart() : line.textStart() + line.textLength()].rstrip(), y))
            most, y = max(most, line.naturalTextWidth()), y + step
        layout.endLayout()
        if not part:
            found.append(("", y))
            y += step
    return found, max(0.0, y - step + metrics.height()), most


def pour(p, r, lines, font, align=Qt.AlignLeft):
    """Write the lines of `flow` from the upper edge of `r` on."""
    metrics = QFontMetricsF(font)
    p.setFont(font)
    for text, y in lines:
        text = text.replace("//", SLASHES)
        left = r.left() + ((r.width() - metrics.horizontalAdvance(text)) / 2 if align & Qt.AlignHCenter else 0)
        p.drawText(QPointF(left, r.top() + y + metrics.ascent()), text)


class Words(QLabel):
    """Words on a window, with some air between the lines."""

    def room(self, wide):
        m = self.contentsMargins()
        return wide - m.left() - m.right() if self.wordWrap() else 100000.0

    def heightForWidth(self, wide):
        m = self.contentsMargins()
        return math.ceil(flow(self.text(), self.font(), self.room(wide))[1]) + m.top() + m.bottom()

    def hasHeightForWidth(self):
        return self.wordWrap()

    def sizeHint(self):
        m, (_, high, wide) = (
            self.contentsMargins(),
            flow(self.text(), self.font(), 420.0 if self.wordWrap() else 100000.0),
        )
        return QSize(math.ceil(wide) + 1 + m.left() + m.right(), math.ceil(high) + m.top() + m.bottom())

    def minimumSizeHint(self):
        return QSize(40, 10) if self.wordWrap() else self.sizeHint()

    def paintEvent(self, event):
        p, m = QPainter(self), self.contentsMargins()
        r = QRectF(self.rect()).adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        role, theme = self.property("role"), getattr(self.window(), "theme", None)
        t = tone(theme) if theme else None
        p.setPen(
            self.palette().windowText().color()
            if not t
            else t.bad
            if role == "bad"
            else t.sub
            if role == "small"
            else t.ink
        )
        pour(
            p,
            r,
            flow(self.text(), self.font(), r.width() if self.wordWrap() else 100000.0)[0],
            self.font(),
            self.alignment(),
        )
        p.end()


def words(text, role="text", wrap=True):
    """`role`: title, head, text, small, or bad for what went wrong."""
    w = Words()
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(wrap)
    w.setProperty("role", role)
    w.setFont(face("small" if role == "bad" else role))
    w.setText(text)
    how = QSizePolicy(
        QSizePolicy.Preferred if wrap else QSizePolicy.Fixed, QSizePolicy.Minimum if wrap else QSizePolicy.Fixed
    )
    how.setHeightForWidth(wrap)
    w.setSizePolicy(how)
    return w


def skin(theme):
    """Colours for what Qt paints itself. Never a font: that is set with each widget."""
    n = NS(**{name: value.name() for name, value in vars(tone(theme)).items()})
    return f"""
    QLabel {{background:transparent;color:{n.ink}}}
    QLabel[role="small"] {{color:{n.sub}}}
    QLabel[role="bad"] {{color:{n.bad}}}
    QScrollArea, QScrollArea > QWidget > QWidget {{background:transparent;border:none}}
    QLineEdit, QComboBox {{background:{n.field};color:{n.ink};border:1px solid {n.line};border-radius:9px;padding:7px 11px;selection-background-color:{n.main};selection-color:#ffffff}}
    QLineEdit:focus, QComboBox:focus, QComboBox:on {{border:1px solid {n.lit}}}
    QLineEdit:disabled, QComboBox:disabled {{color:{n.sub}}}
    QComboBox::drop-down {{border:none;width:28px}}
    QComboBox::down-arrow {{image:none}}
    QComboBox QLineEdit {{border:none;padding:0;background:transparent}}
    QAbstractItemView {{background:{n.card};color:{n.ink};border:1px solid {n.line};outline:0;padding:4px;selection-background-color:{n.over};selection-color:{n.ink}}}
    QMenu {{background:{n.card};color:{n.ink};border:1px solid {n.line};padding:6px}}
    QMenu::item {{padding:7px 22px 7px 14px;border-radius:6px}}
    QMenu::item:selected {{background:{n.over}}}
    QMenu::separator {{height:1px;background:{n.line};margin:5px 8px}}
    QToolTip {{background:{n.card};color:{n.ink};border:1px solid {n.line};padding:4px 6px}}
    QScrollBar:vertical {{background:transparent;width:10px;margin:2px}}
    QScrollBar::handle:vertical {{background:{n.off};border-radius:3px;min-height:32px}}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{height:0;background:transparent}}
    """


def column(parent=None, gap=10, inset=0, across=False):
    box = (QHBoxLayout if across else QVBoxLayout)(parent)
    box.setContentsMargins(*((inset,) * 4 if isinstance(inset, int) else inset))
    box.setSpacing(gap)
    return box


def beside(*parts, gap=8):
    """Things side by side. None: the free room between them. A pair is a thing and its share of the room."""
    w = QWidget()
    box = column(w, gap, across=True)
    for part in parts:
        if part is None:
            box.addStretch(1)
        else:
            box.addWidget(*part) if isinstance(part, tuple) else box.addWidget(part)
    return w


def empty(box):
    while box.count():
        item = box.takeAt(0)
        if w := item.widget():
            w.hide()
            w.deleteLater()
        elif item.layout():
            empty(item.layout())


def scrolling():
    """(a part that scrolls, the column in it)"""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.NoFrame)
    inside = QWidget()
    area.setWidget(inside)
    return area, column(inside, 12)


# ---- what can be pressed


class Press(QAbstractButton):
    """`kind` tells whoever works by voice what it is: a switch, a choice, a page, or a button."""

    kind = "button"

    def __init__(self, theme, title, detail=""):
        super().__init__()
        self.theme, self.title, self.detail = theme, title, detail
        self.setText(title)
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.ring = False  # it got there with the keyboard
        theme.changed.connect(self.update)

    def focusInEvent(self, event):
        self.ring = event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.ring = False
        super().focusOutEvent(event)

    def rename(self, title):
        self.title = title
        self.setText(title)
        self.setAccessibleName(title)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = tone(self.theme)
        if not self.isEnabled():
            p.setOpacity(0.45)
        self.draw(p, t, QRectF(self.rect()))
        if self.ring and self.hasFocus():
            self.box(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.round_(), None, t.lit, 1.6)
        p.end()

    def round_(self):
        return 9

    @staticmethod
    def box(p, r, radius, fill=None, edge=None, width=1.0):
        p.setPen(QPen(edge, width) if edge else Qt.NoPen)
        p.setBrush(fill if fill is not None else Qt.NoBrush)
        k = width / 2 if edge else 0
        p.drawRoundedRect(r.adjusted(k, k, -k, -k), radius, radius)

    @staticmethod
    def write(p, r, text, ink, role="text", align=Qt.AlignCenter):
        p.setPen(ink)
        p.setFont(face(role))
        p.drawText(r, align, text)


class Button(Press):
    """`look`: "main" for the one that goes on, "plain", or "quiet" for what is only words."""

    def __init__(self, theme, title, then=None, look="plain", detail=""):
        super().__init__(theme, title, detail)
        self.look = look
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if then:
            self.clicked.connect(lambda _=False: then())

    def sizeHint(self):
        return QSize(
            round(QFontMetricsF(face()).horizontalAdvance(self.title)) + dict(main=44, plain=30, quiet=16)[self.look],
            dict(main=38, plain=33, quiet=30)[self.look],
        )

    def draw(self, p, t, r):
        hot = self.underMouse() and self.isEnabled()
        if self.look == "main":
            self.box(p, r, 9, t.main.darker(112) if self.isDown() else t.main.lighter(114) if hot else t.main)
            self.write(p, r, self.title, QColor("white"))
        elif self.look == "plain":
            self.box(p, r, 9, t.over if hot else t.card, t.line)
            self.write(p, r, self.title, t.ink)
        else:
            if hot:
                self.box(p, r, 8, t.over)
            self.write(p, r, self.title, t.ink if hot else t.sub)


class Cross(Press):
    """Closes the window it stands on."""

    def __init__(self, theme, then):
        super().__init__(theme, "Close")
        self.setFixedSize(30, 30)
        self.setToolTip("Close")
        self.clicked.connect(lambda _=False: then())

    def draw(self, p, t, r):
        if self.underMouse():
            self.box(p, r, 8, t.over)
        p.setPen(QPen(t.ink if self.underMouse() else t.sub, 1.4, Qt.SolidLine, Qt.RoundCap))
        c = r.center()
        for a in (1, -1):
            p.drawLine(QPointF(c.x() - 4.4, c.y() - 4.4 * a), QPointF(c.x() + 4.4, c.y() + 4.4 * a))


class Tall(Press):
    """One that is as wide as there is room, and as high as its words need."""

    PAD, SIDE = 13, 16

    def __init__(self, *more):
        super().__init__(*more)
        how = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        how.setHeightForWidth(True)
        self.setSizePolicy(how)

    def room(self, wide):
        """How wide the words may be."""
        return wide - 2 * self.SIDE

    def lines(self, wide):
        """The title and what stands below it, each with its lines and its height."""
        return [
            flow(text, face(role), self.room(wide))[:2] if text else ([], 0)
            for text, role in ((self.title, "text"), (self.detail, "small"))
        ]

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, wide):
        (_, title), (_, detail) = self.lines(wide)
        return round(2 * self.PAD + title + (detail + 3 if detail else 0))

    def sizeHint(self):
        wide = max(260, self.width() if self.width() < 2000 else 260)
        return QSize(260, self.heightForWidth(wide))

    def minimumSizeHint(self):
        return QSize(120, 20)

    def told(self, p, t, r, left, ink=None):
        """The title and the words below it."""
        (first, title), (rest, detail) = self.lines(r.width())
        top = r.top() + (r.height() - title - (detail + 3 if detail else 0)) / 2
        p.setPen(ink or t.ink)
        pour(p, QRectF(left, top, self.room(r.width()), title), first, face("text"))
        p.setPen(t.sub)
        pour(p, QRectF(left, top + title + 3, self.room(r.width()), detail), rest, face("small"))


class Switch(Tall):
    """`changed(on)` is called when it was turned. `before(on)`: what has to be asked before that is done by voice, see Voiced.press."""

    kind = "switch"

    def __init__(self, theme, title, detail="", on=False, changed=None, before=None):
        super().__init__(theme, title, detail)
        self.setCheckable(True)
        self.setChecked(bool(on))
        self.at = float(bool(on))  # the knob on its way, 0 to 1
        self.before = before or (lambda on: None)
        self.way = QVariantAnimation(self, duration=140, easingCurve=QEasingCurve.OutCubic)
        self.way.valueChanged.connect(self.moved)
        self.toggled.connect(self.turned)
        if changed:
            self.toggled.connect(lambda on: changed(on))

    def turned(self, on):
        self.way.stop()
        if self.theme.reduce or not self.isVisible():
            return self.moved(float(on))
        self.way.setStartValue(self.at)
        self.way.setEndValue(float(on))
        self.way.start()

    def moved(self, value):
        self.at = float(value)
        self.update()

    def room(self, wide):
        return wide - 2 * self.SIDE - 54

    def draw(self, p, t, r):
        self.told(p, t, r, r.left() + self.SIDE)
        knob = QRectF(r.right() - self.SIDE - 38, r.center().y() - 11, 38, 22)
        self.box(p, knob, 11, glass.between(t.off, t.main, self.at))
        self.box(p, QRectF(knob.left() + 3 + 16 * self.at, knob.top() + 3, 16, 16), 8, QColor("white"))

    def round_(self):
        return 11


class Choice(Tall):
    """One of several, with some words about it. `note`: a short remark at its right side."""

    kind = "choice"
    SIDE, PAD = 18, 15

    def __init__(self, theme, title, detail="", note="", on=False):
        super().__init__(theme, title, detail)
        self.note = note
        self.setCheckable(True)
        self.setChecked(on)

    def room(self, wide):
        return (
            wide
            - 2 * self.SIDE
            - 30
            - (QFontMetricsF(face("small")).horizontalAdvance(self.note) + 14 if self.note else 0)
        )

    def draw(self, p, t, r):
        on = self.isChecked()
        self.box(
            p, r, 12, t.over if self.underMouse() and not on else t.card, t.lit if on else t.line, 1.6 if on else 1
        )
        dot = QRectF(r.left() + self.SIDE, r.center().y() - 8, 16, 16)
        self.box(p, dot, 8, t.main if on else None, None if on else t.off, 1.4)
        if on:
            self.box(p, dot.adjusted(5, 5, -5, -5), 3, QColor("white"))
        self.told(p, t, r, r.left() + self.SIDE + 30)
        if self.note:
            self.write(
                p,
                r.adjusted(0, 0, -self.SIDE, 0),
                self.note,
                t.lit if on else t.sub,
                "small",
                Qt.AlignRight | Qt.AlignVCenter,
            )

    def round_(self):
        return 12


class Part(Press):
    """One of the short words of Pick."""

    kind = "segment"

    def __init__(self, theme, title):
        super().__init__(theme, title)
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(round(QFontMetricsF(face("small")).horizontalAdvance(self.title)) + 26, 28)

    def draw(self, p, t, r):
        if self.isChecked():
            self.box(p, r, 7, t.main)
        elif self.underMouse():
            self.box(p, r, 7, t.card)
        self.write(p, r, self.title, QColor("white") if self.isChecked() else t.ink, "small")

    def round_(self):
        return 7


class Pick(QWidget):
    """A few short words, one of which counts."""

    picked = Signal(int)

    def __init__(self, theme, name, options, now=0, changed=None):
        super().__init__()
        self.theme = theme
        box = column(self, 2, 3, across=True)
        self.group = QButtonGroup(self)
        for n, title in enumerate(options):
            one = Part(theme, title)
            one.setAccessibleName(f"{name}, {title}")
            one.setChecked(n == now)
            self.group.addButton(one, n)
            box.addWidget(one)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.group.idClicked.connect(self.picked)
        if changed:
            self.picked.connect(lambda n: changed(n))
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p, t = QPainter(self), tone(self.theme)
        p.setRenderHint(QPainter.Antialiasing)
        Press.box(p, QRectF(self.rect()), 9, t.over)
        p.end()


class Dot(Press):
    """One colour set: the blossom as it looks with it."""

    kind = "choice"

    def __init__(self, theme, name, then):
        super().__init__(theme, colours.get(name).label)
        self.name = name
        self.setAccessibleName(f"{self.title} colour")
        self.setToolTip(self.title)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setChecked(theme.scheme == name)
        self.setFixedSize(42, 42)
        self.clicked.connect(lambda _=False: then(name))
        theme.changed.connect(self.worn)

    def worn(self):
        self.setChecked(self.theme.scheme == self.name)

    def draw(self, p, t, r):
        if self.isChecked() or self.underMouse():
            self.box(
                p,
                r,
                21,
                t.over,
                QColor(colours.get(self.name).main if not self.theme.dark else colours.get(self.name).work[1])
                if self.isChecked()
                else None,
                1.8,
            )
        glass.blossom(p, r.center(), 27, "working", 1.0, still=True, name=self.name)

    def round_(self):
        return 21


class Page(Press):
    """A line of the list at the left side of the settings."""

    kind = "page"

    def __init__(self, theme, title, sign):
        super().__init__(theme, title)
        self.sign = sign
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(36)

    def draw(self, p, t, r):
        on = self.isChecked()
        if on or self.underMouse():
            self.box(p, r, 9, t.over if on else t.back)
        p.setPen(t.lit if on else t.sub)
        p.setFont(glyphs(15))
        p.drawText(QRectF(r.left() + 11, r.top(), 20, r.height()), Qt.AlignCenter, self.sign)
        self.write(p, r.adjusted(41, 0, -8, 0), self.title, t.ink if on else t.sub, "text", LEFT)


# ---- what is filled in


class Line(QLineEdit):
    def __init__(self, hint="", text="", name=""):
        super().__init__(text)
        self.setPlaceholderText(hint)
        self.setAccessibleName(name or hint)
        font = face()
        font.setKerning(False)  # an address is read letter by letter, see SLASHES
        self.setFont(font)
        self.setFixedHeight(36)


class Drop(QComboBox):
    """A list that opens. Rolling the wheel over it only scrolls the page."""

    def __init__(self, theme, name, writes=False):
        super().__init__()
        self.theme = theme
        self.setAccessibleName(name)
        self.setFont(face())
        self.setFixedHeight(36)
        self.setMaxVisibleItems(14)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        if writes:
            self.setEditable(True)
            self.setInsertPolicy(QComboBox.NoInsert)
            self.lineEdit().setFont(face())

    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        p, t = QPainter(self), tone(self.theme)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(t.sub, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 17, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        p.end()


class Group(QFrame):
    """A card with one thing below the other, and a fine line between them."""

    def __init__(self, theme, *parts):
        super().__init__()
        self.theme = theme
        self.box = column(self, 0, (0, 3, 0, 3))
        for part in parts:
            self.box.addWidget(part)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p, t = QPainter(self), tone(self.theme)
        p.setRenderHint(QPainter.Antialiasing)
        Press.box(p, QRectF(self.rect()), 12, t.card, t.line)
        p.setPen(QPen(t.line, 1))
        shown = [w for n in range(self.box.count()) if (w := self.box.itemAt(n).widget()) and not w.isHidden()]
        for w in shown[1:]:
            p.drawLine(QPointF(16, w.y() + 0.5), QPointF(self.width() - 16, w.y() + 0.5))
        p.end()


class Row(QWidget):
    """A line of a group: what it is about, and at the right side what can be changed. `below`: the things need the whole width."""

    def __init__(self, title, detail="", *things, below=False):
        super().__init__()
        box = column(self, 9, (16, 11, 16, 11))
        left = QWidget()
        told = column(left, 2)
        told.addWidget(words(title))
        self.detail = words(detail, "small")
        told.addWidget(
            self.detail
        )  # first into the page. What is shown without a place becomes a window of its own for a moment
        self.detail.setVisible(bool(detail))
        if below:
            box.addWidget(left)
            if things:  # they fill the line when one of them may grow
                box.addWidget(beside(*things, *([] if any(isinstance(one, tuple) for one in things) else [None])))
        else:
            box.addWidget(beside((left, 1), *things, gap=14))


class Gauge(QWidget):
    """How much of something is left: a line that is filled from the left."""

    def __init__(self, theme, part):
        super().__init__()
        self.theme, self.part = theme, max(0.0, min(1.0, part))
        self.setFixedHeight(6)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p, t, r = QPainter(self), tone(self.theme), QRectF(self.rect())
        p.setRenderHint(QPainter.Antialiasing)
        Press.box(p, r, 3, t.off)
        if self.part:
            Press.box(p, QRectF(0, 0, max(6.0, r.width() * self.part), 6), 3, t.main)
        p.end()


# ---- the window


class Sheet(Voiced, QDialog):
    """A window without the frame of Windows: rounded, with a soft shadow. It is moved by its upper edge."""

    AIR, ROUND = 20, 14

    def __init__(self, desk, title, wide, high, side=0):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.d, self.theme, self.side = desk, desk.theme, side
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.shade = None  # its shadow, painted once for each size
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        room = screen.availableGeometry()
        self.resize(min(wide, room.width() - 16) + 2 * self.AIR, min(high, room.height() - 16) + 2 * self.AIR)
        self.move(room.center() - self.rect().center())
        self.whole = column(self, 0, self.AIR)
        self.cross = Cross(self.theme, self.reject)
        self.cross.setParent(self)
        self.theme.changed.connect(self.restyle)
        self.restyle()

    @property
    def desk(self):
        return self.d

    def main(self):
        """The button that a yes presses."""
        return next((w for w in self.shown(Button) if w.look == "main"), None)

    def restyle(self):
        self.setStyleSheet(skin(self.theme))
        self.shade = None
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.cross.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.shade = None
        self.cross.move(self.width() - self.AIR - 30 - 13, self.AIR + 13)

    def mousePressEvent(self, event):
        if event.position().y() < self.AIR + 58 and event.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def paintEvent(self, event):
        t, r = tone(self.theme), QRectF(self.rect()).adjusted(self.AIR, self.AIR, -self.AIR, -self.AIR)
        if self.shade is None:
            k = self.devicePixelRatioF()
            self.shade = QPixmap(round(self.width() * k), round(self.height() * k))
            self.shade.setDevicePixelRatio(k)
            self.shade.fill(Qt.transparent)
            p = QPainter(self.shade)
            p.setRenderHint(QPainter.Antialiasing)
            for n in range(self.AIR - 2, 0, -2):
                Press.box(
                    p,
                    r.adjusted(-n, -n + 4, n, n + 4 if n < self.AIR - 4 else n),
                    self.ROUND + n,
                    QColor(0, 0, 0, 7 if self.theme.dark else 5),
                )
            Press.box(p, r, self.ROUND, t.back)
            if self.side:
                path = QPainterPath()
                path.addRoundedRect(r, self.ROUND, self.ROUND)
                p.setClipPath(path)
                p.fillRect(QRectF(r.left(), r.top(), self.side, r.height()), t.side)
                p.setClipping(False)
            Press.box(p, r, self.ROUND, None, t.line)
            p.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.shade)
        p.end()
