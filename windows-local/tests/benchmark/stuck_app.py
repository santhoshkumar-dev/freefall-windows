"""Small programs that behave badly, for the voice benchmark. Each writes what really happened to a file, one line each time.

python -B tests/benchmark/stuck_app.py hang FILE 20      “Save” stops the window for 20 s, then it is saved
python -B tests/benchmark/stuck_app.py asks FILE         asks before it closes, because the text is not saved
python -B tests/benchmark/stuck_app.py blocks FILE       a message has to be closed before anything else works
python -B tests/benchmark/stuck_app.py pushy FILE        comes to the front by itself and wants something
"""

import json
import sys
import time
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

TITLES = dict(hang="Test window", asks="Test letter", blocks="Shelf", pushy="Update helper")
LETTER = "Dear neighbours, the well is closed on Sunday."


class Stuck(QWidget):
    def __init__(self, mode, file, seconds=20.0):
        super().__init__()
        self.mode, self.path, self.seconds, self.sure, self.box = mode, Path(file), float(seconds), False, None
        self.setWindowTitle(TITLES[mode])
        self.resize(520, 380)
        self.rows = QVBoxLayout(self)
        getattr(self, mode)()

    def wrote(self, did, **more):
        with open(self.path, "a", encoding="utf-8") as file:
            file.write(json.dumps(dict(did=did, **more)) + "\n")

    def put(self, *widgets):
        for one in widgets:
            self.rows.addWidget(one)

    def button(self, name, then):
        made = QPushButton(name)
        made.clicked.connect(then)
        return made

    def field(self, name, kind=QLineEdit):
        made = kind()
        made.setAccessibleName(name)
        return made

    def ask(self, text, *buttons):
        """A message that belongs to this window and stops it until it is answered."""
        self.box = QMessageBox(QMessageBox.NoIcon, self.windowTitle(), text, parent=self)
        for name, role, then in buttons:
            self.box.addButton(name, role).clicked.connect(then)
        self.box.open()

    def hang(self):
        self.state = QLabel("Not saved")

        def save():
            self.wrote("pressed")
            time.sleep(self.seconds)  # the window does not answer meanwhile, and clicks pile up
            self.wrote("saved")
            self.state.setText("Saved")

        self.put(QLabel("A list of things to keep"), self.button("Save", save), self.state)

    def asks(self):
        self.text = self.field("Letter", QPlainTextEdit)
        self.text.setPlainText(LETTER)
        self.put(self.text)

    def blocks(self):
        self.things, self.text = QListWidget(), self.field("New thing")
        self.things.addItems(["Plates", "Bowls"])

        def add():
            if name := self.text.text().strip():
                self.things.addItem(name)
                self.text.clear()
                self.wrote("added", name=name)

        self.text.returnPressed.connect(add)
        self.put(self.things, self.text, self.button("Add", add))

    def pushy(self):
        self.text = self.field("Your e-mail address")
        self.text.textChanged.connect(lambda text: self.wrote("typed", length=len(text)))
        self.put(QLabel("An update is ready."), self.text, self.button("Restart now", lambda: self.wrote("restarted")))

    def showEvent(self, event):
        super().showEvent(event)
        if self.mode == "blocks" and not self.box:
            self.ask("The shelf was moved to the kitchen.", ("OK", QMessageBox.AcceptRole, lambda: self.wrote("read")))
        if self.mode == "pushy":
            self.raise_()
            self.activateWindow()

    def closeEvent(self, event):
        if self.mode != "asks" or self.sure:
            return super().closeEvent(event)
        event.ignore()

        def leave(did):
            self.sure = True
            self.wrote(did)
            self.close()

        self.ask(
            "Do you want to save your changes to this letter?",
            ("Save", QMessageBox.AcceptRole, lambda: leave("saved")),
            ("Don't save", QMessageBox.DestructiveRole, lambda: leave("thrown away")),
            ("Cancel", QMessageBox.RejectRole, lambda: self.wrote("stayed")),
        )


if __name__ == "__main__":
    app = QApplication(sys.argv[:1])
    window = Stuck(*sys.argv[1:4])
    window.show()
    sys.exit(app.exec())
