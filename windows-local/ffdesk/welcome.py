"""The first start: who thinks for Freefall, and what it may do. Three pages, by mouse, by keyboard or by voice: it listens on this PC already.

Nothing is sent before the last page was agreed to. It ends with the blossom at the top of the screen, and nothing else.
"""

import re

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from ffdrive.mind import bare
from . import glass, plans
from .brain import Brain
from .common import BACK, CLOSE, NEXT
from .kit import Button, Group, Press, Sheet, Switch, beside, column, empty, scrolling, tone, words
from .settings import starts, update


class Flower(QWidget):
    """The blossom, large, and alive as it is at the top of the screen."""

    def __init__(self, theme, size=104):
        super().__init__()
        self.theme, self.size_ = theme, size
        self.setFixedHeight(round(size * 1.35))
        self.clock = QTimer(self, interval=40, timeout=self.update)
        if not theme.reduce:
            self.clock.start()
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p = QPainter(self)
        glass.blossom(p, QPointF(self.width() / 2, self.height() / 2), self.size_, "working", still=self.theme.reduce)
        p.end()


class Steps(QWidget):
    """Which page of how many."""

    def __init__(self, theme, many):
        super().__init__()
        self.theme, self.many, self.now = theme, many, 0
        self.setFixedSize(22 * many, 8)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p, t = QPainter(self), tone(self.theme)
        p.setRenderHint(QPainter.Antialiasing)
        x = 0.0
        for n in range(self.many):
            wide = 18.0 if n == self.now else 6.0
            Press.box(p, QRectF(x, 1, wide, 6), 3, t.main if n == self.now else t.off)
            x += wide + 6
        p.end()


class Point(QWidget):
    """A short promise with a sign before it."""

    def __init__(self, theme, sign, title, detail):
        super().__init__()
        self.theme, self.sign = theme, sign
        box = column(self, 2, (52, 9, 14, 9))
        box.addWidget(words(title))
        self.detail = words(detail, "small")
        box.addWidget(self.detail)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        from .kit import glyphs

        p, t = QPainter(self), tone(self.theme)
        p.setPen(t.lit)
        p.setFont(glyphs(18))
        p.drawText(QRectF(14, 0, 26, self.height()), Qt.AlignCenter, self.sign)
        p.end()


class Welcome(Sheet):
    LAST = 2

    def __init__(self, d):
        super().__init__(d, "Welcome to Freefall", 620, 700)
        self.setModal(True)
        self.i, self.brain, self.ears = 0, None, None
        self.listen, self.start = True, bool(d.s.get("startup"))
        try:
            self.start = self.start or starts()
        except OSError:
            pass
        body = QWidget()
        inside = column(body, 14, (34, 26, 34, 24))
        self.area, self.content = scrolling()
        inside.addWidget(self.area, 1)
        self.back = Button(self.theme, "Back", lambda: self.page(self.i - 1), "quiet")
        self.steps = Steps(self.theme, self.LAST + 1)
        self.next = Button(self.theme, "Get started", self.forward, "main")
        self.told = words("", "small")  # what was heard, so that nobody talks to a wall
        self.told.setAlignment(Qt.AlignHCenter)
        self.told.setFixedHeight(20)
        self.quiet = QTimer(self, singleShot=True, interval=3500, timeout=lambda: self.told.setText(""))
        self.clock = QTimer(self, interval=500, timeout=self.look_at_ears)
        self.clock.start()
        inside.addWidget(self.told)
        inside.addWidget(beside(self.back, None, self.steps, None, self.next))
        self.whole.addWidget(body)
        self.page(0)

    # ---- the pages
    def page(self, i):
        self.i = max(0, i)
        if self.brain:
            self.brain.give_up()
            self.brain = None
        empty(self.content)
        self.steps.now = self.i
        self.steps.update()
        self.back.setVisible(self.i > 0)
        self.next.setEnabled(True)
        self.next.rename(("Get started", "Continue", "Allow and start")[self.i])
        (self.hello, self.choose, self.allow)[self.i]()
        self.area.verticalScrollBar().setValue(0)

    def middle(self, text, role):
        w = words(text, role)
        w.setAlignment(Qt.AlignHCenter)
        self.content.addWidget(w)
        return w

    def hello(self):
        self.content.addStretch(3)
        self.content.addWidget(Flower(self.theme))
        self.middle("Meet Freefall", "title")
        self.middle(
            "Say what you want, and it gets done: in your apps, on websites, anywhere.\nYou never need your hands.",
            "text",
        )
        self.content.addSpacing(10)
        self.ears = self.middle("", "small")
        self.look_at_ears()
        self.content.addStretch(4)

    def look_at_ears(self):
        """Whether it can be talked to already. The speech model takes some seconds to load."""
        ear = self.d.listener
        if self.i == 0:
            self.ears.setText(
                "I listen already, on this PC only. Say “get started”, or click."
                if ear.state == "Listening" and not ear.muted
                else "I hear no microphone. Please click."
                if ear.state == "No microphone" or ear.muted and ear.active
                else "One moment, then you can also talk to me. Or just click."
            )

    def heading(self, title, detail):
        head = words(title, "title")
        head.setContentsMargins(0, 0, 36, 0)
        self.content.addWidget(head)
        self.content.addWidget(words(detail, "small"))
        self.content.addSpacing(4)

    def choose(self):
        self.heading("Who shall think for Freefall?", "You can change this at any time in the settings.")
        self.brain = Brain(self.d, button=False)
        self.brain.changed.connect(self.check)
        self.content.addWidget(self.brain)
        self.content.addStretch(1)
        self.check()

    def check(self):
        if self.brain:
            self.next.setEnabled(not self.brain.missing() and not self.brain.job and not self.brain.adding)

    def allow(self):
        s = self.d.s
        code = {"paid": plans.BEHIND, "local": "local"}.get(self.plan, self.code)
        self.heading("May Freefall work on this PC?", "It starts only when you ask it to do something.")
        self.content.addWidget(
            Group(
                self.theme,
                Point(self.theme, "\ue720", "It listens", "Your voice stays on this PC. Only the words go on."),
                Point(self.theme, "\ue7b3", "It looks", plans.what_goes(s, code)),
                Point(
                    self.theme,
                    "\ue962",
                    "It uses your mouse and keyboard",
                    "It sends, buys and deletes what you ask for, without asking again. You can change that under Safety.",
                ),
                Point(
                    self.theme, "\ue71a", "You stop it at any time", "Say “stop”, press Esc twice, or Ctrl + Alt + X."
                ),
            )
        )
        self.content.addWidget(
            Group(
                self.theme,
                Switch(
                    self.theme,
                    "Listen as soon as Freefall opens",
                    "",
                    self.listen,
                    lambda on: setattr(self, "listen", on),
                ),
                Switch(
                    self.theme,
                    "Open Freefall when I sign in to Windows",
                    "",
                    self.start,
                    lambda on: setattr(self, "start", on),
                ),
            )
        )
        self.content.addStretch(1)

    # ---- going on
    def forward(self):
        if not self.next.isEnabled():
            return
        if self.i == 1:
            self.plan, self.code = self.brain.plan, self.brain.code
            return self.brain.check(lambda works: self.page(2) if works and self.i == 1 else None)
        if self.i < self.LAST:
            return self.page(self.i + 1)
        d = self.d
        plans.use(d, self.plan, self.code)
        for key, value in (("gemini_live_start", self.listen), ("onboarded", True)):
            update(d, key, value)
        if self.start != self.started():
            update(d, "startup", self.start)
        self.accept()

    @staticmethod
    def started():
        try:
            return starts()
        except OSError:
            return False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.i:
            self.page(self.i - 1)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.forward()
        else:
            super().keyPressEvent(event)

    def done(self, result):
        if self.brain:
            self.brain.give_up()
        super().done(result)

    # ---- by voice
    def introduce(self):
        if self.d.s.get("voice_replies"):
            super().introduce()

    def intro(self):
        return (
            " ".join(line.rstrip(".") + "." for line in self.texts())[:400].rsplit(". ", 1)[0]
            + ". Say “next”, “back” or “close”."
        )

    def turn(self, step):
        if step > 0:
            if self.i == self.LAST:
                return False  # the last page wants a clear yes
            self.forward()
        elif self.i:
            self.page(self.i - 1)
        return True

    def answer(self, text):
        key = bare(text)
        self.told.setText(f"“{self.d.listener.fit(text)}”")
        self.quiet.start()
        if self.i == 0 and re.fullmatch(r"(?:lets |let us )?(?:get started|begin|start|go)", key):
            self.forward()
            return True
        if self.brain and key not in CLOSE | NEXT | BACK and self.brain.said(key):
            return True
        if not super().answer(text):
            self.tell("Say “next” to go on, or the name of what you want.")
        return True
