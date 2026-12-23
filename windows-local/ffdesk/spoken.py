"""Short spoken replies with the voice built into Windows. Offline: nothing leaves this PC."""
import base64
import re
import time
from PySide6.QtCore import QObject, QProcess

# Text arrives as base64 on standard input, so it is never part of a command.
SPEAKER = """Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice.Rate = 1
while ($null -ne ($line = [Console]::In.ReadLine())) {
  $voice.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)))
  [Console]::Out.WriteLine('done')
}"""


def short(text, limit=160):
    """The first sentence or two, without links, so a reply never turns into a reading."""
    text = " ".join(re.sub(r"https?://\S+", "", text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(mark) for mark in (". ", "? ", "! "))
    return cut[:end + 1] if end > 20 else cut.rsplit(" ", 1)[0]


class Spoken(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.proc = None
        self.until = 0.0

    @property
    def busy(self):
        """True while talking and just after, so the microphone never hears Freefall as a command."""
        return time.monotonic() < self.until

    def start(self):
        if self.proc:
            return
        proc = self.proc = QProcess(self)
        proc.readyReadStandardOutput.connect(lambda: self.done(proc))
        proc.finished.connect(lambda *_: self.gone(proc))
        proc.start("powershell.exe", ["-NoProfile", "-NonInteractive", "-EncodedCommand",
                                      base64.b64encode(SPEAKER.encode("utf-16-le")).decode()])

    def done(self, proc):
        if proc is self.proc and b"done" in bytes(proc.readAllStandardOutput()):
            self.until = time.monotonic() + .4

    def gone(self, proc):
        if proc is self.proc:
            self.proc, self.until = None, 0.0

    def say(self, text):
        text = short(text)
        if not text or self.busy:
            return
        self.start()
        self.until = time.monotonic() + 4 + len(text) / 9      # a ceiling; "done" normally ends it sooner
        self.proc.write(base64.b64encode(text.encode()) + b"\n")

    def stop(self):
        proc, self.proc, self.until = self.proc, None, 0.0
        if proc:
            proc.kill()
            proc.waitForFinished(500)
            proc.deleteLater()
