"""Isolated one-command consent for the Background client."""
import json
import sys
import time
from pathlib import Path
import runpy

root = Path(__file__).resolve().parent
runpy.run_path(str(root/"FreefallNext.pyw"),run_name="approval_bootstrap")
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication, QPlainTextEdit
from ffdesk.common import Sheet, label, row, btn, stylesheet
from ffdesk.theme import Theme, protect


class Approval(Sheet):
    def __init__(self, app, summary, countdown):
        super().__init__(None, "Approve this action?", 420, 260)
        self.setWindowFlag(Qt.WindowStaysOnTopHint,True)
        self.lay.addWidget(label(app,"headline"))
        box = QPlainTextEdit()
        box.setPlainText("".join(c if c.isprintable() or c=="\n" else "?" for c in summary))
        box.setReadOnly(True)
        self.lay.addWidget(box)
        self.clock = label("", "muted")
        self.allow = btn("Now", self.accept, "run")
        deny = btn("Cancel",self.reject)
        row(self.lay,self.clock,None,deny,self.allow)
        self.start = time.monotonic()
        self.deadline = self.start+countdown
        self.timer=QTimer(self,interval=150,timeout=self.tick)
        self.timer.start()
        self.tick()
        deny.setFocus()
        protect(self)

    def tick(self):
        left = self.deadline-time.monotonic()
        self.allow.setEnabled(time.monotonic()>self.start+.8)
        self.clock.setText(f"Denies in {max(0,int(left+.99))} s")
        if left <= 0:
            self.reject()

    def accept(self):
        if self.start+.8 < time.monotonic() < self.deadline:
            super().accept()


if __name__=="__main__":
    name,summary,nonce = json.load(sys.stdin)
    app = QApplication(sys.argv)
    theme=Theme()
    app.setStyleSheet(stylesheet(theme))
    theme.changed.connect(lambda:app.setStyleSheet(stylesheet(theme)))
    options=json.loads((root/"desk-settings.json").read_text("utf8"))
    dialog=Approval(name,summary,max(3,min(55,options.get("countdown",15))))
    if dialog.exec():
        print(nonce,flush=True)
