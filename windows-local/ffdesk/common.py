"""Shared Qt components. All external text uses plain text labels."""
import json
import re
import time
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QSize, QPointF, QTimer
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QPen, QColor, QRadialGradient
from PySide6.QtWidgets import (QAbstractButton, QApplication, QWidget, QFrame, QLabel, QListWidget, QPlainTextEdit, QPushButton,
    QHBoxLayout, QVBoxLayout, QDialog, QScrollArea, QSizePolicy)
from ffdrive.intent import act, named
from ffdrive.mind import agreed, bare, refused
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
    from .glass import blossom
    from PySide6.QtCore import QPointF
    blossom(p, QPointF(42, 42), 74, {"working": "working", "waiting": "waiting", "error": "error", "done": "working", "listening": "listening"}.get(state, "working"), 1.0, still=True)
    p.end()
    return QIcon(pm)


def stylesheet(t):
    p, o = t.p, t.ob
    base, low, ink, sub, accent, line = [c.name() for c in
        (p.surface, p.surfaceSunken, p.ink, p.ink2, o.accentText, o.line)]
    from .theme import family as own
    family = ",".join(f"'{name}'" for name in (own(), "Segoe UI Variable", "Segoe UI") if name)
    return f"""
    * {{font-family:{family}; font-size:13px; color:{ink};}}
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


SETTLE = .8         # an answer that comes sooner was meant for something else
CLOSE = {"close", "close it", "close this", "close that", "close the window", "close this window", "close window", "close the dialog", "leave", "exit",
         "go away", "done", "im done", "i am done", "finished"}
BACK = {"back", "go back", "previous", "previous page", "page back"}
NEXT = {"next", "next page", "next one", "continue", "go on", "skip", "skip this"}
READ = {"read it", "read this", "read it to me", "read it out", "read it aloud", "read this page", "read the page", "read the window", "read it out loud",
        "what does it say", "what is this", "whats this", "what can i choose", "what are my options"}


def verdict(key, wanted=""):
    """What an answer says: True, False, "name" when it does not name what it allows, None when it decides nothing."""
    names = bool(wanted) and named(key, wanted) and not re.search(r"\b(?:no|not|dont|never|cant|wont)\b", key)
    if agreed(key) or names and re.match(r"(?:yes|yeah|okay|ok|please|i)\b", key):
        return True if names or not wanted else "name"
    return False if refused(key) else None


class Voiced:
    """A window of Freefall that says what it is about, and can be read out, answered and closed by voice."""
    needs = ""          # what a yes has to name here, like "allow". Else the text of the main button decides
    since = 0.0

    @property
    def desk(self):
        w = self.parentWidget()
        while w and not hasattr(w, "listener"):
            w = w.parentWidget()
        return w

    def tell(self, text, limit=500):
        if self.desk and self.desk.listener.wanted:
            self.desk.say(text, limit)

    def showEvent(self, event):
        super().showEvent(event)
        self.since = time.monotonic()
        QTimer.singleShot(0, self, self.introduce)

    def introduce(self):
        if self.isVisible() and self.desk and not self.desk.setup.busy:      # the set-up is talking
            self.tell(self.intro())

    # ---- what is on it
    def shown(self, kind):
        return [w for w in self.findChildren(kind) if w.isVisibleTo(self)]

    def texts(self):
        """What is written on it, without its title. Never the content of a field."""
        lines = [w.text() for w in self.shown(QLabel)] + [w.toPlainText()[:300] for w in self.shown(QPlainTextEdit) if w.isReadOnly()]
        return [line.strip() for line in lines if re.search(r"[^\W_]", line) and line != self.windowTitle()]

    def choices(self):
        """What can be pressed or chosen: (name, longer name, widget or row of a list)."""
        found = [(w.text() if re.search("[A-Za-z]", w.text()) else w.accessibleName(), w.accessibleName(), w) for w in self.shown(QAbstractButton)
                 if w.isEnabled() and (w.focusPolicy() != Qt.NoFocus or isinstance(w, QPushButton))]
        for each in self.shown(QListWidget):
            found += [(each.item(n).text(), each.item(n).text(), (each, n)) for n in range(each.count()) if not each.item(n).isHidden()]
        return [(name.replace("&", ""), long, w) for name, long, w in found if name and name != "Close"]

    def main(self):
        """The button that a yes presses."""
        return next((w for w in self.shown(QPushButton) if w.objectName() == "run"), None)

    def intro(self):
        body = " ".join(line if line[-1] in ".?!:" else line + "." for line in self.texts())
        names = [name for name, _, w in self.choices() if not isinstance(w, tuple)]
        return f"{self.windowTitle().rstrip('?.')}. {body[:300].rsplit('. ', 1)[0].rstrip('.') + '. ' if body else ''}" + (
            f"You can say: {', '.join(names[:4])}, read it, or close." if names else "Say “read it”, or “close”.")

    def read(self):
        """All of it, with the state of every switch."""
        def state(w):
            return "" if isinstance(w, tuple) or not w.isCheckable() else ": on" if w.isChecked() else ": off"
        lines = [self.windowTitle(), *self.texts(), "You can say: " + ", ".join(name + state(w) for name, _, w in self.choices()) + ", or close"]
        return " ".join(line if line[-1] in ".?!:" else line + "." for line in lines)

    # ---- what is said to it
    def leave(self):
        self.reject()

    def turn(self, step):
        """“Next” and “back”, where there are pages."""
        return False

    def yes(self):
        if self.main().isEnabled():
            self.main().click()
        else:
            self.tell("Something is still missing here.")

    def answer(self, text):
        """Whether this phrase was for the window."""
        key = bare(text)
        if key in READ:
            self.tell(self.read(), 900)
        elif key in CLOSE or key in (f"close {bare(self.windowTitle())}", f"close the {bare(self.windowTitle())}"):
            self.leave()
        elif key in NEXT | BACK and self.turn(1 if key in NEXT else -1):
            pass
        elif self.main() and self.decided(key) or self.pressed(key):
            pass
        else:
            return bool(self.desk) and self.desk.setup.hear(text)
        return True

    def decided(self, key):
        button = self.main()
        wanted = self.needs or act(button.text())
        said = True if key == bare(button.text()) else verdict(key, "" if wanted == "ask" else wanted)
        if said is None:
            return False
        if said is False:
            self.leave()
        elif time.monotonic() - self.since < SETTLE or 0 < self.desk.listener.began < self.since:      # said before the window was there
            self.tell("Please say that again.")
        elif said == "name":
            self.tell(f"Please name it together with your answer: {wanted}.")
        else:
            self.yes()
        return True

    def pressed(self, key):
        """A button, a switch or a line of a list, by its name or by enough of it."""
        order = re.match(r"(?:(?:please )?(?:click|press|choose|select|push|use|pick|open|go to|show)(?: on)?|(?:turn|switch) (on|off)) (?:the )?(.+)", key)
        on, key = (order[1], order[2]) if order else (None, key)
        key = re.sub(r" (?:button|page|switch)$", "", key)
        flat, rows = key.replace(" ", ""), [(name, w, bare(name), bare(long)) for name, long, w in self.choices()]
        hits = ([r for r in rows if flat in (r[2].replace(" ", ""), r[3].replace(" ", ""))] or
                [r for r in rows if len(flat) > 3 and r[1] is not self.main() and set(key.split()) <= set(r[2].split()) | set(r[3].split())])
        if len(hits) > 1:
            self.tell("I have more than one of these: " + ", ".join(long for *_, long in hits[:4]) + ".")
        elif hits:
            self.press(*hits[0][:2], on)
        return bool(hits)

    def press(self, name, w, on=None):
        if isinstance(w, tuple):
            w[0].setCurrentRow(w[1])
            return self.chosen(name)
        if w.isCheckable():
            want = not w.isChecked() if on is None else on == "on"
            question = w.before(want) if want != w.isChecked() and hasattr(w, "before") else None

            def change():
                if w.isChecked() != want:
                    w.click()
                self.tell(f"{name} is {'on' if w.isChecked() else 'off'}." if getattr(w, "kind", "switch") == "switch" else f"{name}.")
        else:
            question = (f"{name}.", "") if act(name) and w is not self.main() else None

            def change():
                QTimer.singleShot(0, w, w.click)        # it may open a window of its own
        if question:
            text, wanted = question
            self.desk.question(f"{text} Shall I?" + (f" Then please name it: {wanted}." if wanted else ""),
                               lambda ok: change() if ok else self.tell("Okay, I leave it."), wanted)
        else:
            change()

    def chosen(self, name):
        self.tell(f"{name}.")


class Sheet(Voiced, QDialog):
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
