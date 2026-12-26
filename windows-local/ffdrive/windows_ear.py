"""The ear that Windows brings along, for a PC without a speech model: only for what must not go to the server, or when that cannot be reached.

It knows a few words, not a language: the name of Freefall, “stop”, and letters, digits and signs for a password. Nothing is downloaded, and no sound leaves the PC.
"""

from __future__ import annotations

import base64
import json
import subprocess
import threading
from pathlib import Path
from xml.sax.saxutils import escape

from . import called
from .mind import STOP

SCRIPT = Path(__file__).with_suffix(".ps1")
CALLS = 0.45  # so sure at least that somebody calls it. Real calls had .59 to .99, and 4 of 100 other sentences came over .5. The server then reads what was really said
ALONE = 0.55  # the same when nobody can read it once more
LETTERS = (
    0.3  # the same for something that is spelled: of 24 made-up ones one was wrong, and it was sure of that one to .01
)
SLOW = 6.0  # seconds for an answer
SAY = (
    "done",
    "i am done",
    "i'm done",
    "that's it",
    "finished",
    "delete the last group",
    "remove the last group",
    "start over",
    "start again",
    "how many",
    "the last two",
    "last two",
    "stop",
    "cancel",
    "yes",
    "no",
    "okay",
    "repeat",
    "say that again",
    "help",
    "wait",
    "skip it",
    "none",
    "go to sleep",
)
# Only what it does not mix up: no single letters (B, D and E sound alike), and one name for each sign
NATO = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey yankee zulu".split()
    + ["x ray"]
)
DIGITS = "zero one two three four five six seven eight nine".split()
SIGNS = (
    "underscore",
    "at sign",
    "hash sign",
    "dollar sign",
    "percent sign",
    "question mark",
    "exclamation mark",
    "plus sign",
    "dot",
    "dash",
    "star",
    "slash",
    "space bar",
)


def one_of(*words):
    return (
        "<one-of>"
        + "".join(word if word.startswith("<") else f"<item>{escape(word)}</item>" for word in words)
        + "</one-of>"
    )


def rules():
    """What it listens for, as rules for the recogniser: {kind: [rule]}"""
    names = [name.casefold() for name in dict.fromkeys((called.FREEFALL, called.name)) if name]
    call = f"<item repeat='0-1'>{one_of('hey', 'hi', 'hello', 'okay')}</item>{one_of(*names)}"
    return dict(
        call=[
            call,
            call + "<ruleref special='GARBAGE'/>",
            one_of("wake up", *sorted(one for one in STOP if one.isascii())),
        ],
        spell=[f"<item repeat='1-'>{one_of(*NATO, *DIGITS, *SIGNS, 'capital', 'double', 'done')}</item>", one_of(*SAY)],
    )  # one flat loop: it follows that much better than a nested one


class Windows:
    """`heard(kind, pcm)` -> (words, how sure). It is loaded in the background, and tells with `there` whether this PC has it at all."""

    def __init__(self):
        self.lock, self.ready, self.there = threading.Lock(), threading.Event(), True
        self.process = None
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        try:
            self.process = subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(SCRIPT),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                encoding="utf-8",
                creationflags=0x08000000,
            )
            self.process.stdin.write(json.dumps(rules()) + "\n")
            self.process.stdin.flush()
            self.there = self.process.stdout.readline().strip() == "ready"
        except (OSError, ValueError):
            self.there = False
        self.ready.set()

    def heard(self, kind, pcm):
        if not self.ready.wait(SLOW) or not self.there:
            return "", 0.0
        with self.lock:
            late = threading.Timer(SLOW, self.process.kill)  # one that hangs is of no use
            late.start()
            try:
                self.process.stdin.write(f"{kind} {base64.b64encode(pcm).decode()}\n")
                self.process.stdin.flush()
                sure, least, *text = self.process.stdout.readline().split()
                # Of a call the whole counts: with a woman's voice it was sure of the name itself to .00, though it was right. Of something that is spelled every single word counts
                return " ".join(text), float(least if kind == "spell" else sure)
            except (OSError, ValueError):
                self.there = False
                return "", 0.0
            finally:
                late.cancel()

    def close(self):
        self.there = False
        if self.process:
            self.process.kill()
