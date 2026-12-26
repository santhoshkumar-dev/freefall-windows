"""Words for Freefall itself: sleep, wake up, help, say that again. They need no plan, no model and no internet."""

import re
import time

from PySide6.QtCore import QTimer

from ffdrive.called import by_name
from ffdrive.cloud import withheld
from ffdrive.intent import differs, only_names
from ffdrive.mind import agreed, bare, refused

SLEEP = {
    "sleep",
    "stop listening",
    "stop listening to me",
    "you can stop listening",
    "go to sleep",
    "sleep now",
    "stand by",
    "voice sleep",
    "turn off the microphone",
    "turn off the mic",
    "turn off my microphone",
    "turn off my mic",
    "mute microphone",
    "mute the microphone",
    "mute the mic",
    "mute mic",
    "mic off",
    "microphone off",
    "pause listening",
}
WAKE = {
    "wake up",
    "start listening",
    "listen to me",
    "listen",
    "voice wake up",
    "turn on the microphone",
    "turn on the mic",
    "unmute the microphone",
    "unmute the mic",
    "microphone on",
    "mic on",
    "resume listening",
    "are you there",
    "freefall",
    "free fall",
}
# “Okay bye bye, stop listening”: it stands at the end, and nobody else is told to
ENDS = re.compile(r"(?:^|\W)(?:stop listening|go to sleep)\W*$", re.I)
OTHERS = re.compile(
    r"\b(?:don['’]?t|do not|never|if|when|whether|to stop|to go|why|did|does|you|him|her|them|they|he|she|and)\b", re.I
)
REPEAT = {
    "say that again",
    "say it again",
    "what did you say",
    "pardon",
    "come again",
    "repeat what you said",
    "what was that",
    "say again",
    "can you say that again",
    "could you say that again",
    "read it again",
    "read that again",
}
MORE = {"read on", "read more", "tell me more", "keep reading", "go on reading", "whats the rest", "the rest"}
HELP = {
    "help",
    "help me",
    "what can i say",
    "what can you do",
    "show commands",
    "what are the commands",
    "i need help",
    "how does this work",
    "how do you work",
    "options",
}
STATE = {
    "what are you doing",
    "how far are you",
    "whats happening",
    "what is happening",
    "are you done",
    "are you still working",
    "status",
    "are you working",
    "whats going on",
    "what is going on",
    "are you listening",
}
SCREEN = {
    "whats happening",
    "what is happening",
    "whats going on",
    "what is going on",
}  # about the screen, when Freefall does nothing
DID = {
    "what did you do",
    "what have you done",
    "what did you just do",
    "what was the last thing you did",
    "what happened",
    "did it work",
}
MODES = {
    "drive mode": "drive",
    "switch to drive mode": "drive",
    "use drive mode": "drive",
    "view mode": "view",
    "switch to view mode": "view",
    "use view mode": "view",
}
HEARD = {"what did you hear", "what did i say", "what did you understand"}

NAME = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:freefall|free fall)\b\W*", re.I)


def called(text):
    """Asleep, Freefall listens for its name and for “wake up”. The request that came with it, "" for none, or None when it was not called."""
    if bare(text) in WAKE:
        return ""
    if (name := NAME.match(text)) and (name[0].lower().replace(" ", "").strip(",.!? ").endswith("freefall")):
        return text[name.end() :].strip()
    return None


def exact(text):
    """Like bare(), with the name left in: “close” and “close Freefall” are not the same."""
    text = " ".join(re.sub(r"[^\w ]", "", by_name(text).casefold()).split()).replace("free fall", "freefall")
    return re.sub(r"^(?:please|can you|could you) | please$", "", text)


class Own:
    def __init__(self, desk):
        self.d = desk
        self.before = ""  # what was heard before the question about it
        self.question = None  # (question, what a yes does), asked by Freefall about itself
        self.since, self.repeated = 0.0, False
        self.clock = QTimer(desk, interval=5000, timeout=self.wait)

    def ask(self, question, then, otherwise=None, act=""):
        """Ask before something that is hard to take back. Only a clear yes does it, for some things one that names it."""
        self.question = question, then, otherwise, act
        self.since, self.repeated = time.monotonic(), False
        self.clock.start()
        self.d.say(question, 400)

    def wait(self):
        """Without an answer it is asked once more after a minute, and after five the answer is no."""
        gone = time.monotonic() - self.since
        if not self.question:
            self.clock.stop()
        elif gone > 300:
            self.stop()
        elif gone > 60 and not self.repeated and not self.d.listener.talking:
            self.repeated = True
            self.d.say(self.question[0], 400)

    def stop(self):
        """“Stop”: nothing is asked any more, and the answer is no."""
        asked, self.question = self.question, None
        if asked and asked[2]:
            asked[2]()

    def answered(self, key):
        question, then, otherwise, act = self.question
        if time.monotonic() - self.since > 300:
            self.stop()
            if not agreed(key):
                return False
            self.d.listener.tell("That question is too old. Please tell me again what you want.")
            return True
        if agreed(key) or act and only_names(key, act, question) and not refused(key):
            if differs(key, act, question):
                self.d.say(question, 400)
                return True
            if 0 < self.d.listener.began < self.since:
                self.d.listener.tell("Please say that again.")  # it was said before the question
                return True
            self.question = None
            then()
        elif refused(key):
            self.question = None
            if otherwise:
                otherwise()
            else:
                self.d.listener.tell("Okay, I won't.")
        elif len(key.split()) <= 3 or key in REPEAT:
            self.d.say(question, 400)
        else:
            self.stop()  # something else is wanted now
            return False
        return True

    def hear(self, text):
        """True when the phrase was for Freefall itself."""
        d, key = self.d, bare(text)
        ear, name = d.listener, exact(text)
        if self.question and self.answered(key):
            return True
        if name in {"restart freefall", "restart yourself", "start freefall again", "freefall restart"}:
            ear.tell("I am starting again. That takes a moment.")
            QTimer.singleShot(2500, d.restart)
        elif name in {
            "close freefall",
            "quit freefall",
            "exit freefall",
            "end freefall",
            "turn off freefall",
            "shut down freefall",
        }:
            self.ask(
                "When I am closed I cannot hear you, and somebody has to start me again. I could go to sleep instead. Shall I really close?",
                d.quit,
            )
        elif key in MODES:
            d.set_mode(MODES[key])
            ear.tell(
                "Drive mode. I can work on your computer."
                if d.mode() == "drive"
                else "View mode. I only answer questions. Say “drive mode” when I should work for you."
            )
        elif key in SLEEP or ENDS.search(text) and len(text.split()) <= 14 and not OTHERS.search(text):
            ear.sleep()
        elif key in REPEAT:
            ear.tell(ear.voice.last or "I have not said anything yet.", 600)
        elif key in MORE and (rest := ear.voice.rest or d.handsfree.panel.left):
            ear.tell(rest, 600)
        elif key in HELP:
            d.setup.help()
        elif key in DID:
            ear.tell(self.did(), 600)
        elif key in WAKE and key not in ("listen", "freefall", "free fall") or name in ("freefall", "hey freefall"):
            ear.tell("I am listening.")
        elif key in STATE and (key not in SCREEN or d.plan.busy or d.pending_q or not d.plan.eyes):
            ear.tell(self.state())
        elif key in HEARD:
            ear.tell(f"I heard: {self.before}" if self.before else "Nothing yet.")
        else:
            self.before = "something that sounded like a secret" if withheld(text) else text  # it is answered aloud
            return False
        return True

    def did(self):
        """The last steps, and how each of them ended."""
        how = {
            "done": "done",
            "unsure": "not checked",
            "failed": "did not work",
            "skipped": "left out",
            "active": "still at work",
            "todo": "still to come",
            "waiting": "waiting for you",
        }
        steps = [s for s in self.d.plan.steps if s.kind not in ("say", "ask")][-5:]
        return " ".join(f"{s.label}: {how.get(s.state, s.state)}." for s in steps) or "I have not done anything yet."

    def state(self):
        plan = self.d.plan
        if step := plan.active:
            return f"I am working on this: {step.label}." + (f" Right now: {step.note}." if step.note else "")
        if plan.thinking:
            return "I am thinking about what you said."
        if self.d.pending_q or plan.asked:
            return "I am waiting for your answer. " + (plan.asked or plan.told)
        if plan.hold:
            return plan.hold
        return "Nothing right now. I am listening."
