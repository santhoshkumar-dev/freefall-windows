"""What the windows of Freefall have in common: they can be read out, answered and closed by voice."""

import re
import time
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractButton, QLabel, QListWidget, QPlainTextEdit

from ffdrive.intent import act, named
from ffdrive.mind import agreed, bare, refused

ROOT = Path(__file__).resolve().parents[1]


def icon(t):
    """The blossom, for the tray and the windows. It wears the colours that are worn."""
    from .glass import blossom

    pm = QPixmap(84, 84)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    blossom(p, QPointF(42, 42), 74, "working", 1.0, still=True)
    p.end()
    return QIcon(pm)


SETTLE = 0.8  # an answer that comes sooner was meant for something else
CLOSE = {
    "close",
    "close it",
    "close this",
    "close that",
    "close the window",
    "close this window",
    "close window",
    "close the dialog",
    "leave",
    "exit",
    "go away",
    "done",
    "im done",
    "i am done",
    "finished",
}
BACK = {"back", "go back", "previous", "previous page", "page back"}
NEXT = {"next", "next page", "next one", "continue", "go on", "skip", "skip this"}
READ = {
    "read it",
    "read this",
    "read it to me",
    "read it out",
    "read it aloud",
    "read this page",
    "read the page",
    "read the window",
    "read it out loud",
    "what does it say",
    "what is this",
    "whats this",
    "what can i choose",
    "what are my options",
}


def verdict(key, wanted=""):
    """What an answer says: True, False, None when it decides nothing. A plain yes is enough for everything."""
    names = bool(wanted) and named(key, wanted) and not re.search(r"\b(?:no|not|dont|never|cant|wont)\b", key)
    if agreed(key) or names and re.match(r"(?:yes|yeah|okay|ok|please|i)\b", key):
        return True
    return False if refused(key) else None


class Voiced:
    """A window of Freefall that says what it is about, and can be read out, answered and closed by voice."""

    needs = ""  # what a yes has to name here, like "allow". Else the text of the main button decides
    since = 0.0

    desk = None  # each window knows it

    def tell(self, text, limit=500):
        if self.desk and self.desk.listener.wanted:
            self.desk.say(text, limit)

    def showEvent(self, event):
        super().showEvent(event)
        self.since = time.monotonic()
        QTimer.singleShot(0, self, self.introduce)

    def introduce(self):
        if self.isVisible() and self.desk and not self.desk.setup.busy:  # the set-up is talking
            self.tell(self.intro())

    # ---- what is on it
    def shown(self, kind):
        return [w for w in self.findChildren(kind) if w.isVisibleTo(self)]

    def texts(self):
        """What is written on it, without its title. Never the content of a field."""
        lines = [w.text() for w in self.shown(QLabel)] + [
            w.toPlainText()[:300] for w in self.shown(QPlainTextEdit) if w.isReadOnly()
        ]
        return [line.strip() for line in lines if re.search(r"[^\W_]", line) and line != self.windowTitle()]

    def choices(self):
        """What can be pressed or chosen: (name, longer name, widget or row of a list). Three buttons may all be called “Choose”: the longer name of a button tells what it is about."""
        found = [
            (
                w.text() if re.search("[A-Za-z]", w.text()) else w.accessibleName(),
                getattr(w, "kind", "") == "button" and w.accessibleDescription() or w.accessibleName(),
                w,
            )
            for w in self.shown(QAbstractButton)
            if w.isEnabled() and (w.focusPolicy() != Qt.NoFocus or getattr(w, "look", ""))
        ]
        for each in self.shown(QListWidget):
            found += [
                (each.item(n).text(), each.item(n).text(), (each, n))
                for n in range(each.count())
                if not each.item(n).isHidden()
            ]
        return [(name.replace("&", ""), long, w) for name, long, w in found if name and name != "Close"]

    def main(self):
        """The button that a yes presses, or None."""

    def intro(self):
        body = " ".join(line if line[-1] in ".?!:" else line + "." for line in self.texts())
        names = [name for name, _, w in self.choices() if not isinstance(w, tuple)]
        return (
            f"{self.windowTitle().rstrip('?.')}. {body[:300].rsplit('. ', 1)[0].rstrip('.') + '. ' if body else ''}"
            + (f"You can say: {', '.join(names[:4])}, read it, or close." if names else "Say “read it”, or “close”.")
        )

    def read(self):
        """All of it, with the state of every switch."""

        def state(w):
            return "" if isinstance(w, tuple) or not w.isCheckable() else ": on" if w.isChecked() else ": off"

        lines = [
            self.windowTitle(),
            *self.texts(),
            "You can say: " + ", ".join(name + state(w) for name, _, w in self.choices()) + ", or close",
        ]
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
        elif (
            time.monotonic() - self.since < SETTLE or 0 < self.desk.listener.began < self.since
        ):  # said before the window was there
            self.tell("Please say that again.")
        else:
            self.yes()
        return True

    def pressed(self, key):
        """A button, a switch or a line of a list, by its name or by enough of it."""
        order = re.match(
            r"(?:(?:please )?(?:click|press|choose|select|push|use|pick|open|go to|show)(?: on)?|(?:turn|switch) (on|off)) (?:the )?(.+)",
            key,
        )
        on, key = (order[1], order[2]) if order else (None, key)
        key = re.sub(r" (?:button|page|switch)$", "", key)
        flat, rows = key.replace(" ", ""), [(name, w, bare(name), bare(long)) for name, long, w in self.choices()]
        hits = [r for r in rows if flat in (r[2].replace(" ", ""), r[3].replace(" ", ""))] or [
            r
            for r in rows
            if len(flat) > 3 and r[1] is not self.main() and set(key.split()) <= set(r[2].split()) | set(r[3].split())
        ]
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
                self.tell(
                    f"{name} is {'on' if w.isChecked() else 'off'}."
                    if getattr(w, "kind", "switch") == "switch"
                    else f"{name}."
                )
        else:
            question = (f"{name}.", "") if act(name) and w is not self.main() else None

            def change():
                QTimer.singleShot(0, w, w.click)  # it may open a window of its own

        if question:
            text, wanted = question
            self.desk.question(
                f"{text} Shall I?", lambda ok: change() if ok else self.tell("Okay, I leave it."), wanted
            )
        else:
            change()

    def chosen(self, name):
        self.tell(f"{name}.")
