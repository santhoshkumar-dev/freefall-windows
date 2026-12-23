"""Shared Qt components. All external text uses plain text labels."""
import json
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QSize, QPointF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QPen, QColor, QRadialGradient
from PySide6.QtWidgets import (QApplication, QWidget, QFrame, QLabel, QPushButton,
    QHBoxLayout, QVBoxLayout, QDialog, QScrollArea, QSizePolicy)
from .theme import protect, box, draw_text
ROOT = Path(__file__).resolve().parents[1]


def layout(parent=None, horizontal=False, gap=8, inset=0):
    l = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    l.setContentsMargins(inset, inset, inset, inset)
    l.setSpacing(gap)
    return l


def row(l, *children, gap=8):
    h = layout(horizontal=True, gap=gap)
    for w in children:
        if w is None:
            h.addStretch()
        elif isinstance(w, tuple):
            h.addWidget(*w)
        else:
            h.addWidget(w)
    l.addLayout(h)
    return h


def label(text, name="", wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(text)
    w.setWordWrap(wrap)
    w.setObjectName(name)
    return w


def btn(title, slot=None, name="link", hint=None):
    w = QPushButton(title)
    w.setObjectName(name)
    w.setAutoDefault(False)
    w.setCursor(Qt.PointingHandCursor)
    if slot:
        w.clicked.connect(lambda checked=False: slot())
    if hint:
        w.setToolTip(hint)
        w.setAccessibleName(hint)
    return w


def frame(name="card"):
    f = QFrame()
    f.setObjectName(name)
    return f


def scroll(l):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.NoFrame)
    content = QWidget()
    area.setWidget(content)
    l.addWidget(area, 1)
    return layout(content)


def clear(l):
    while l.count():
        item = l.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def drop(p, t, state="idle", size=28):
    p.save()
    p.scale(size/28, size/28)
    p.setRenderHint(QPainter.Antialiasing)
    shape = QPainterPath(QPointF(3, 3))
    shape.lineTo(18.43, 7.34)
    shape.arcTo(QRectF(7, 7, 18, 18), 74.34, -238.68)
    shape.closeSubpath()
    if size >= 28:
        shade = QRadialGradient(16,16,14)
        glow = QColor(t.dot(state))
        glow.setAlpha(118)
        shade.setColorAt(.46,glow)
        glow.setAlpha(0)
        shade.setColorAt(1,glow)
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawEllipse(QRectF(2,2,28,28))
    p.fillPath(shape, t.body(QRectF(0, 0, 28, 28), state))
    p.setPen(QPen(QColor("#ffffff"), 1.6))
    p.drawPath(shape)
    if state in ("idle","thinking","listening","working"):
        p.save()
        p.translate(14,13)
        p.rotate(-40)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255,255,255,106))
        p.drawEllipse(QRectF(-4,-2,8,4))
        p.restore()
    if state in ("waiting", "paused"):
        for x in (13, 17):
            box(p, QRectF(x, 12, 2, 8), .8, QColor("white"))
    elif state in ("done", "error"):
        draw_text(p, QRectF(7, 6, 18, 18), "✓" if state == "done" else "!", QColor("white"), "label")
    p.restore()


def icon(t, state="idle"):
    pm = QPixmap(84, 84)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    drop(p, t, state, 84)
    p.end()
    return QIcon(pm)


def stylesheet(t):
    p, o = t.p, t.ob
    base, low, ink, sub, accent, line = [c.name() for c in
        (p.surface, p.surfaceSunken, p.ink, p.ink2, o.accentText, o.line)]
    return f"""
    * {{font-family:'Segoe UI Variable','Segoe UI'; font-size:13px; color:{ink};}}
    QWidget#root, QDialog, QScrollArea, QScrollArea>QWidget>QWidget, QLabel {{background:transparent}}
    QFrame#panel {{background:{base};border:1px solid {line};border-radius:20px}}
    QFrame#card, QFrame#segments, QFrame#ask {{background:{low}; border-radius:10px}}
    QFrame#segments {{border-radius:7px}}
    QFrame#ask {{border:1px solid {line};border-radius:17px}}
    QFrame#ask[active="true"] {{border:1px solid {p.canopy.name()}}}
    QLabel#body {{font-size:15px;color:{sub}}}
    QListWidget#navigation {{padding:8px;border:none;border-radius:14px}}
    QListWidget#navigation::item {{padding:11px 8px;margin-bottom:3px;font-size:14px}}
    QListWidget#navigation::item:selected {{background:{base};color:{accent};font-weight:600}}
    QLabel#title {{font-size:17px;font-weight:600}}
    QLabel#headline {{font-size:13px;font-weight:600}}
    QLabel#display {{font-size:26px;font-weight:600}}
    QLabel#section {{font-size:12px;font-weight:600;color:{sub}}}
    QLabel#muted, QLabel[muted="true"] {{font-size:12px;color:{sub}}}
    QLabel#mono {{font-family:'Cascadia Mono';font-size:12px;color:{sub}}}
    QLabel#accent {{color:{accent};font-size:12px;font-weight:600}}
    QPushButton {{background:{low};border:none;border-radius:7px;padding:6px 10px;font-weight:500}}
    QPushButton#link,QPushButton#stop {{background:transparent;color:{sub};font-size:12px;padding:4px}}
    QPushButton#stop:enabled {{color:{accent};font-weight:600}}
    QPushButton:hover {{background:{line}}}
    QPushButton#link:hover {{color:{accent};background:{low}}}
    QPushButton#seg {{background:transparent;padding:5px 0;font-size:12px;color:{sub}}}
    QPushButton#seg:checked {{background:{base};color:{accent};font-weight:600}}
    QPushButton#run,QPushButton#emergency {{padding:8px 16px;border-radius:10px;background:{o.action.name()};color:white;font-weight:600}}
    QPushButton#run:hover {{background:{accent}}}
    QPushButton:disabled {{color:{sub};background:{low}}}
    QPushButton#mic {{font-family:'Segoe Fluent Icons','Segoe MDL2 Assets';font-size:14px;
       background:transparent;color:{accent};border:1px solid {p.canopy.name()};border-radius:17px;padding:0}}
    QPushButton#mic[recording="true"] {{background:{o.action.name()};color:white}}
    QPushButton:focus {{outline:1px solid {accent}}}
    QComboBox,QSpinBox,QLineEdit,QTextEdit,QPlainTextEdit,QListWidget,QTextBrowser {{
        background:{low};border:1px solid {line};border-radius:8px;padding:6px;selection-background-color:{o.action.name()};selection-color:white}}
    QLineEdit#entry {{border:none;padding:0;font-size:16px;background:transparent}}
    QListWidget::item {{padding:6px;border-radius:6px}}
    QListWidget::item:selected {{background:{o.cardOn.name()};color:{accent}}}
    QMenu,QAbstractItemView,QToolTip {{background:{base};color:{ink};border:1px solid {line};padding:5px}}
    QMenu::item:selected {{background:{low}}}
    QScrollBar:vertical {{background:transparent;width:6px}}
    QScrollBar::handle:vertical {{background:{line};border-radius:3px;min-height:24px}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0}}
    """


class Sheet(QDialog):
    def __init__(self, parent, title, width=700, height=520):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_TranslucentBackground)
        a = self.screen().availableGeometry()
        self.resize(min(width,a.width()-24),min(height,a.height()-24))
        self.panel = frame("panel")
        layout(self).addWidget(self.panel)
        self.lay = layout(self.panel, inset=16, gap=12)
        row(self.lay, label(title, "title"), None, btn("✕", self.reject, hint="Close"))
        protect(self)

    def showEvent(self, event):
        super().showEvent(event)
        parent = self.parentWidget()
        area = (parent.screen() if parent else self.screen()).availableGeometry()
        self.move(area.center()-self.rect().center())

    def mousePressEvent(self, e):
        if e.position().y() < 55:
            self.windowHandle().startSystemMove()


def runs(limit=None):
    files = sorted((ROOT / "logs" / "runs").glob("*.jsonl"), reverse=True)
    for path in files[:limit]:
        events = []
        try:
            with path.open(encoding="utf8", errors="replace") as f:
                for line in f:
                    try:
                        event = json.loads(line)
                        if isinstance(event, dict):
                            events.append(event)
                    except ValueError:
                        continue
        except OSError:
            continue
        if events:
            yield events
