"""One user-started listening session, independent of task and window lifetimes.

The microphone stays open from the first moment to the last: while connecting, while a task runs and
while Freefall talks. What is heard goes to the plan, which decides what to do with it.

Nobody has to be able to press a button to be heard: when listening breaks off, it starts again by itself until the
user turns it off (`wanted`). "Stop listening" only puts it to sleep, so that it can be woken by voice (`asleep`).
"""

import ctypes
import json
import os
import re
import time
from collections import deque
from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtWidgets import QApplication
from .runtime import ROOT, BRAIN_PY
from .microphone import Microphone
from .speech import stop_phrase
from .spoken import Spoken, interrupts, without_echo
from . import own, signin
from ffdrive import called, indic_ear, memory, office, tongues
from ffdrive.cloud import permits_text, withheld
from ffdrive.mind import STOP, agreed, bare, refused
from ffdrive.spoken import wants

KEEP = 960000  # 30 s of audio may wait for a worker that is starting
WORKER = "ffdrive/local_ear.py"
DEAF = "I can't hear you right now. I keep trying."


STRANGERS = 4  # so many phrases in a row that were not for Freefall, and it is the television or a talk in the room


def stay_awake(on):
    """Asleep or locked, the PC cannot hear the user, who could not wake it either. It ends with Freefall's own process."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if on else 0x80000000)


LOOKS = {
    "Listening": "listening",
    "Asleep": "asleep",
    "Getting ready…": "asleep",
    "Reconnecting…": "asleep",
}  # how the blossom looks meanwhile


def loudness(pcm):
    """0 to 1, for the blossom. A few of the samples are enough."""
    from array import array

    some = array("h", bytes(pcm[: len(pcm) // 2 * 2]))[::16]
    return min(1.0, max(0.0, (sum(map(abs, some)) / len(some) - 90) / 2400)) ** 0.6 if some else 0.0


class Continuous(QObject):
    def __init__(self, desk):
        super().__init__(desk)
        self.d = desk
        self.active = False  # the microphone is on
        self.wanted = self.asleep = False
        self.lost = 0.0  # since when it is on no more, although it is wanted
        self.away = 0.0  # since when the PC is locked, or shows a prompt of Windows
        self.proc = self.mic = None
        self.pending = self.previous = ""
        self.spare, self.keep = None, False  # a listener that is loaded before it is needed
        self.slow = False  # the processor listens, after the graphics card failed
        self.paced = 0  # the pause that the listener was started with
        self.muted = False
        self.up = False
        self.provider = None
        self.state = ""
        self.sound = bytearray()  # heard, not handed to the worker yet
        self.talking_since = self.quiet_since = 0.0
        self.echoes = self.clean = self.garbled = 0
        self.faint = 0.0
        self.starts = deque(maxlen=20)  # per phrase: when it began, and how long after Freefall's last word
        self.voice = Spoken(self)
        self.retry = QTimer(self, singleShot=True, timeout=self.connect_live)
        self.poll = QTimer(self, interval=40, timeout=self.pump)
        self.watch = QTimer(self, singleShot=True, interval=25000, timeout=self.reconnect)
        self.back_after = 4000
        self.began = 0.0  # when the phrase began that is being dealt with
        self.unheard, self.unheard_told, self.late = [], 0.0, 0
        self.announced = False  # that Windows shows a screen of its own
        self.back = QTimer(self, singleShot=True, timeout=self.begin)
        called.use(getattr(desk, "s", {}).get("called"))
        self.took = 0  # ms from the last sound of the phrase that is being dealt with to its words
        self.fresh = False  # the screen was looked at once more, as they paused
        self.letters = ""  # the last phrase in English letters, when a password or a code was asked for
        self.sign = (
            f"Local\\Freefall-letters-{os.getpid()}"  # the ear on this PC looks at it: it is up while one is asked for
        )
        ctypes.windll.kernel32.CreateEventW.restype = ctypes.c_void_p
        self.flag = ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None, True, False, self.sign))
        self.stay = f"Local\\Freefall-here-{os.getpid()}"  # up while nothing that is said may leave this PC, when the speech model runs on a server: a secret, or Freefall sleeps
        self.shut_in = ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None, True, False, self.stay))
        self.shown = None  # what both tell right now
        self.own = f"Local\\Freefall-own-{os.getpid()}"  # up for a moment when a phrase was meant for Freefall: then the ear knows how loud the user is
        self.owned = ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None, False, False, self.own))
        self.resting = False  # nobody has wanted anything for a while: only the name counts
        self.wanted_at, self.strangers = (
            time.monotonic(),
            0,
        )  # the last time that something was meant for Freefall, and how many phrases since then were not

    @property
    def talking(self):
        """The user is speaking right now."""
        return bool(self.talking_since) and time.monotonic() - self.talking_since < 60

    @property
    def writing(self):
        """They have paused, and the words are on their way."""
        return bool(self.quiet_since) and time.monotonic() - self.quiet_since < 2.5

    def toggle(self):
        """The microphone button and its shortcut."""
        if self.wanted or self.active:
            self.wanted = self.asleep = False
            self.back.stop()
            self.end()
            self.voice.stop()
            stay_awake(False)
            return
        self.wanted, self.lost = True, 0.0
        self.begin()

    @property
    def first(self):
        """The first start: only the set-up gets the words, they are understood on this PC, and nothing is sent."""
        return bool(self.d.setup and self.d.setup.on)

    def begin(self):
        """Turn the microphone on, now or as soon as that is possible."""
        d = self.d
        if self.active or not self.wanted or d.closing:
            return
        if not self.first and (
            not d.gemini_voice_ready() or (d.task and not d.plan.enabled()) or d.preview or not d.continuous_enabled()
        ):
            self.back.start(self.back_after)
            return
        try:
            self.mic = Microphone()
        except OSError:
            self.missing("Microphone unavailable. Check Windows microphone access.")
            return
        self.active, self.muted = True, False
        self.wanted_at, self.strangers, self.resting = time.monotonic(), 0, False
        stay_awake(True)
        self.provider = d.s.get("cloud_provider")
        self.last_pcm = time.monotonic()
        self.sound.clear()
        self.poll.start()
        self.voice.start()  # only when the replies are to be spoken
        if d.plan.enabled() and not self.first:
            d.plan.model.warm()
        self.failures = 0
        self.connect_live()

    def status(self, text):
        d = self.d
        self.state = text
        if self.asleep and text != "Asleep":
            text = "Asleep"
        look = LOOKS.get(text, "listening")
        if text == "Listening" and self.resting:
            text, look = f"Say “Hey {called.now()}”", "asleep"
        if text == "Listening":
            text = next((ear.title for ear in d.ears if getattr(ear, "on", False) and hasattr(ear, "title")), text)
        d.tray.setToolTip("Freefall · " + text)
        d.pill.say("Listening" if text == "Listening" and self.muted is False else text, look)
        d.controls()

    def rest(self):
        """The pill shows again what goes on: nothing came of the voice."""
        d = self.d
        if d.task or d.plan.busy or d.pending_q:
            d.plan.show()
        else:
            self.status(self.state if self.state in LOOKS else "Listening")

    def connect_live(self):
        if not self.active:
            return
        self.status("Getting ready…")
        self.up = False
        self.watch.start()
        if self.spare:
            self.proc, self.spare = self.spare, None
            self.up = self.proc.state() == QProcess.Running
            self.receive(self.proc)  # it may have been ready for a while
        else:
            self.proc = QProcess(self)
            self.open(self.proc)

    def open(self, proc):
        proc.started.connect(lambda: self.running(proc))
        proc.readyReadStandardOutput.connect(lambda: self.receive(proc))
        proc.finished.connect(lambda *_: self.closed(proc))
        proc.errorOccurred.connect(lambda err: self.closed(proc) if err == QProcess.FailedToStart else None)
        proc.start(str(BRAIN_PY), ["-I", "-B", str(ROOT / WORKER), *self.how()])
        self.paced = self.pace()

    def meant(self, ok=True):
        """Whether the last phrase was for Freefall. The plan knows that when it has understood it."""
        if ok:
            self.wanted_at, self.strangers = time.monotonic(), 0
            ctypes.windll.kernel32.SetEvent(self.owned)
        else:
            self.strangers += 1

    def calm(self):
        """Every sentence that goes to a server costs something, also one from the television. So after a while without a request only the name of Freefall counts, and that is
        found out on this PC. It changes only while nobody talks: a sentence is not cut in two."""
        d = self.d
        if self.talking or self.writing:
            return
        enough = d.account.over_the_day()  # for today: only what it is called for
        minutes = 0.4 if enough else d.s.get("rest_after", 3)
        gone = time.monotonic() - self.wanted_at
        busy = (
            self.asleep or self.first or d.task or not d.plan.idle() or any(getattr(ear, "on", False) for ear in d.ears)
        )
        if busy and not self.asleep:
            self.wanted_at, gone = time.monotonic(), 0.0  # the time counts from when the last thing is over
        rest = bool(
            minutes and self.far() and not busy and (gone > minutes * 60 or self.strangers >= STRANGERS and gone > 20)
        )
        if rest == self.resting:
            return
        self.resting = rest
        if rest:
            d.journal.write("RESTS", "", f"after {gone:.0f} s, {self.strangers} phrases were not for Freefall")
            today = time.strftime("%Y-%m-%d")
            if enough and d.s.get("limit_told") != today:
                d.s["limit_told"] = today
                self.tell(
                    f"You have used what you allow for one day. Until midnight I only react to “Hey {called.now()}”. You can change this in Settings, Plan."
                )
            elif not enough and d.s.get("rest_told", 0) < 2:
                d.s["rest_told"] = d.s.get("rest_told", 0) + 1
                self.tell(
                    f"I only listen for my name now, so that a television or other people cost you nothing. Say “Hey {called.now()}” and what you want. You can change this in Settings, Voice."
                )
        self.status("Listening")

    def attend(self):
        """Somebody has called it: everything counts again."""
        self.wanted_at, self.strangers, self.resting = time.monotonic(), 0, False
        self.status("Listening")

    def spell(self):
        """The ear learns whether the next words are a password or a code. Then letters count, and not the language around them. It is told before somebody begins to talk:
        a server, when it listens, gets the sound at once."""
        d = self.d
        question = str(d.pending_q[1]) if d.pending_q else getattr(d.plan, "asked", "") or ""
        on = bool(d.private and d.private.on)
        secret = bool(d.private and not on and d.private.about_to() or question and wants(question))
        asked, here = (
            on or secret,
            bool(self.asleep or self.resting or secret or on and getattr(d.private, "hidden", True)),
        )
        if (asked, here) != self.shown:
            self.shown = asked, here
            for up, flag in ((asked, self.flag), (here, self.shut_in)):
                (ctypes.windll.kernel32.SetEvent if up else ctypes.windll.kernel32.ResetEvent)(flag)

    def far(self):
        """The address of the speech server, when that listens. Else "": the speech model of this PC does."""
        server = str(self.d.s.get("ear_server") or "")
        return server if server and (self.d.s.get("ear_far") or not indic_ear.there()) else ""

    @property
    def paid(self):
        """Whether Sarvam listens: every second costs something."""
        return self.far() in ("sarvam", office.NAME)

    def any_language(self):
        """Whether it is found out in every phrase which language it is. Only Sarvam can do that."""
        return self.paid and bool(self.d.s.get("speech_auto", True))

    def how(self):
        """What the worker is told when it starts."""
        return [
            str(os.getpid()),
            "--asked",
            self.sign,
            "--called",
            called.name,
            "--words",
            str(memory.WORDS),
            "--pause",
            str(self.pace()),
            "--language",
            tongues.code(self.d.s.get("speech")),
            *["--processor"] * self.slow,
            *(["--server", self.far(), "--here", self.stay, "--own", self.own] if self.far() else []),
            *["--auto"] * self.any_language(),
        ]

    def pace(self):
        """Seconds of silence that end a phrase, by the settings. 0: as Freefall thinks best."""
        return self.d.s.get("pause") or 0

    def prepare(self):
        """Load the local listener, so the first word is understood at once. Without a microphone it hears nothing."""
        d = self.d
        if self.keep and not self.active and not self.spare and not d.closing and d.gemini_voice_ready():
            self.spare = QProcess(self)
            self.open(self.spare)

    def again(self):
        """The local listener starts anew, with other settings. The microphone goes on."""
        spare, self.spare = self.spare, None
        if spare:
            spare.kill()
        if self.active:
            self.failures = 0
            self.release()
            self.connect_live()

    def shut(self):
        """Freefall closes."""
        self.keep = self.wanted = False
        self.back.stop()
        self.voice.stop()
        self.end()
        spare, self.spare = self.spare, None
        if spare:
            spare.kill()
            spare.waitForFinished(500)

    def running(self, proc):
        if proc is self.proc:
            self.up = True

    def closed(self, proc):
        if proc is self.proc:
            self.receive(proc)
            if proc is self.proc:
                self.reconnect()
        elif proc is self.spare:
            self.spare = None  # loaded again when the microphone is turned on

    def release(self):
        """Let go of the worker. The microphone goes on, so nothing said meanwhile is lost."""
        self.watch.stop()
        self.up = False
        self.talking_since = self.quiet_since = 0.0
        self.d.plan.heed(False)
        self.starts.clear()
        p, self.proc = self.proc, None
        if p:
            p.closeWriteChannel()
            p.kill()
            p.waitForFinished(500)
            p.deleteLater()
        if self.keep:
            QTimer.singleShot(400, self.prepare)

    def reconnect(self):
        self.release()
        if not self.active:
            return
        self.failures += 1
        if self.failures > 3:
            if not self.use_processor():
                self.end("Listening stopped working.")
            return
        self.status("Reconnecting…")
        self.retry.start(800 * self.failures)

    def use_processor(self):
        """The speech model needs the graphics card to be fast. When that fails, the same model goes on with the processor alone.
        A voice that is to stay on this PC is never sent anywhere instead."""
        if self.slow or self.far():
            return False
        self.slow = True
        self.release()
        self.failures = 0
        self.d.handsfree.panel.present(
            "The graphics card did not answer, so the processor listens. Each sentence takes about a second longer.",
            True,
        )
        self.connect_live()
        return True

    def reply(self):
        text = str(self.d.result[1])
        self.d.handsfree.panel.present(text, True)
        if permits_text(text):
            self.voice.say(text)

    def end(self, error=""):
        if not self.active:
            return
        self.active = False
        self.retry.stop()
        self.poll.stop()
        self.pending = self.previous = ""
        self.slow = False  # the next session tries the graphics card again
        self.release()
        if self.mic:
            self.mic.close()
            self.mic = None
        self.sound.clear()
        d = self.d
        d.tray.setToolTip("Freefall")
        d.handsfree.panel.clear()
        if d.task:
            d.pill.say("Working", "working")
        d.controls()
        if self.wanted:
            self.missing(error)
        elif error:
            d.note(error, "err")

    def missing(self, why):
        """Listening broke off. Say so once, and try again until it works."""
        if why and not self.lost:
            self.d.note(why, "err", aloud=False)
            self.tell(DEAF)
        self.lost = self.lost or time.monotonic()
        self.state = "No microphone"
        self.d.controls()
        self.back.start(self.back_after)

    def tell(self, text, limit=300):
        """Show it, and say it when the voice is on."""
        self.d.handsfree.panel.present(text, True)
        self.voice.say(text, limit)

    def sleep(self):
        self.asleep = True
        self.pending = ""
        self.tell(f"Okay, I am asleep. Say “Hey {called.now()}” or “wake up” when you need me.")
        self.status("Asleep")

    def wake(self):
        self.asleep = False
        self.wanted_at, self.strangers = time.monotonic(), 0
        self.status("Listening")

    def pump(self):
        if not self.active or not self.mic:
            return
        from ffdrive.winutil import input_desktop

        try:
            if not self.first and (not self.d.gemini_voice_ready() or self.provider != self.d.s.get("cloud_provider")):
                self.end("The model settings changed, so listening starts again.")
                return
            self.mic.clean = self.d.s.get("clean_sound", True)  # without what the loudspeaker plays
            pcm = self.mic.read()
            if input_desktop().lower() != "default":
                if self.d.private and not self.away:
                    self.d.private.end()
                # Locked, or a prompt of Windows: nothing that is said there is listened to.
                self.away = self.away or time.monotonic()
                self.last_pcm = time.monotonic()
                self.sound.clear()
                if time.monotonic() - self.away > 2 and not self.announced and not self.asleep:
                    self.announced = True
                    self.tell(
                        signin.UAC
                        if signin.prompted()
                        else "Windows shows a screen that I can't touch: a question for permission, or the lock screen. I wait.",
                        400,
                    )
                return
            if self.away:
                gone, self.away, self.announced = time.monotonic() - self.away, 0.0, False
                if gone > 5 and not self.asleep:
                    self.tell("I am listening again.")
            if self.paced != self.pace():
                spare, self.spare = self.spare, None
                if spare:
                    spare.kill()
                self.release()
                self.connect_live()
            if not self.asleep and self.muted != (getattr(self.mic, "silent", 0) > 10):
                self.muted = not self.muted
                self.tell(
                    "Your microphone seems to be muted. There is no sound at all from it."
                    if self.muted
                    else "I hear you again."
                )
            self.calm()
            self.spell()
            if pcm:
                self.last_pcm = time.monotonic()
                self.d.pill.loud(loudness(pcm))
                self.sound += pcm
                del self.sound[:-KEEP]
            elif time.monotonic() - self.last_pcm > 4:
                self.end("Microphone stopped delivering audio.")
                return
            if self.up and self.sound:
                if self.proc.bytesToWrite() > KEEP or self.proc.write(bytes(self.sound)) < 0:
                    self.reconnect()
                    return
                self.sound.clear()
        except (OSError, RuntimeError):
            self.end("Microphone unavailable. Check Windows microphone access.")

    def receive(self, proc):
        while proc is self.proc and proc.canReadLine():
            try:
                event = json.loads(bytes(proc.readLine()))
                if not isinstance(event, dict) or "event" not in event:
                    raise ValueError
            except ValueError:
                self.garbled += 1
                if self.garbled > 20:
                    self.garbled = 0
                    self.reconnect()
                    return
                continue  # one broken line is no reason to go deaf
            self.handle(event)

    def handle(self, event):
        if not self.active:
            return
        d = self.d
        kind = event["event"]
        text = event.get("text", "").strip()
        if kind == "ready":
            self.up = True
            self.watch.stop()
            self.status("Listening")
            if self.lost:
                self.lost = 0.0
                if not self.asleep:
                    self.tell("I am listening again.")
        elif kind == "hearing":
            self.watch.stop()
            self.talking_since, self.quiet_since = time.monotonic(), 0.0
            self.spell()
            self.starts.append((self.talking_since, 0 if self.voice.busy else self.talking_since - self.voice.ended))
            if self.asleep or self.resting:
                return
            d.pill.say(d.pill.words, "hearing")
            d.handsfree.panel.linger()
            d.plan.heed(True)
            d.plan.opening = ""
            if self.voice.busy:
                self.over_reply = True
                if self.clean > 1 and not self.echoes:
                    self.voice.hush()  # a headset: this can only be the user
            self.fresh = False
            if d.plan.enabled():
                d.plan.model.warm(look=not (d.plan.eyes and not d.confirmation and d.prepare_host()))
        elif kind == "quiet":
            self.talking_since, self.quiet_since = 0.0, time.monotonic()
            self.spell()
            self.watch.start()  # a worker that hangs never says what it heard
        elif kind == "nothing":
            d.journal.noise("a voice or a sound, and no words in it")
            d.plan.heed(False)
            d.writer.settle()
            self.rest()
            self.watch.stop()
            self.quiet_since = 0.0
            began, gap = self.starts.popleft() if self.starts else (0.0, 0.0)
            now = time.monotonic()
            if self.asleep or gap < 0.8 or d.private and d.private.on or event.get("told"):
                return
            self.unheard = [at for at in self.unheard if now - at < 15] + [now]
            if len(self.unheard) > 1 and not self.unheard_told:
                self.unheard_told = now  # once, until something was understood: the television may be on
                self.tell("I did not understand that. Please say it again.")
        elif kind == "state":
            if not d.task and not d.plan.busy:
                self.status(text)
        elif kind == "notice":
            d.plan.heed(False)
            if self.asleep:
                return
            self.tell(text)
            self.late = self.late + 1 if "too long ago" in text else 0
            if self.late > 1:
                self.late = 0
                self.use_processor()  # the graphics card does not keep up on this PC
        elif kind == "faint" and not self.asleep:
            d.journal.noise("words, but much quieter than the user")
            d.plan.heed(False)
            self.rest()
            d.pill.flash(f"Too quiet. Say “{called.now()}” first")
            now = time.monotonic()
            if now - self.faint < 12:
                self.tell(f"I hear you only faintly. Please start with “{called.now()}”.")
                now = 0.0
            self.faint = now
        elif kind == "usage":
            d.record_cloud_usage(event["meters"])
        elif kind == "error":
            if not self.use_processor():
                self.end(text or "Listening stopped working.")
        elif kind == "loading":
            self.watch.start()  # the first time after the PC was started, the model takes long to load
        elif kind == "retry":
            self.reconnect()
        elif kind == "partial" and text and not self.resting:
            if not self.asleep:
                d.plan.heed(True, words=True)
            if self.voice.busy and not self.asleep and interrupts(text, self.voice.echo()):
                self.voice.hush()  # somebody talks into it: no need to wait until they have finished
            if not self.voice.said and not self.asleep and not (d.private and d.private.on):
                d.pill.say(self.fit(text), "hearing")
                if not self.first:
                    said = called.plain(text)
                    d.plan.begin(said, paused=event.get("paused") is True)
                    d.writer.partial(said, event.get("paused") is True)
                    if event.get("paused") is True and not self.fresh and d.plan.enabled() and d.plan.eyes:
                        self.fresh = True
                        if not d.confirmation:
                            d.prepare_host(again=True)
        elif kind == "final" and text:
            self.failures = self.late = 0
            self.unheard.clear()
            if time.monotonic() - self.unheard_told > 60:
                self.unheard_told = 0.0
            self.quiet_since = 0.0
            self.watch.stop()
            self.letters, self.took = str(event.get("letters") or ""), event.get("ms") or 0
            try:
                self.heard(text)
            finally:
                self.began, self.letters, self.took = 0.0, "", 0
                d.plan.heed(False)
                d.writer.settle()

    def fit(self, text):
        """What the pill may show of it: a password or a code never, as somebody else may be looking. Then it only goes on listening."""
        then, last = self.d.plan.heard
        return (
            "Listening"
            if self.d.private
            and self.d.private.about_to()
            or len(text) < 4000
            and withheld(text, last if time.monotonic() - then < 30 else "")
            else text
        )

    def heard(self, text):
        """One finished phrase."""
        d = self.d
        began, gap = self.starts.popleft() if self.starts else (0.0, 0.0)
        # Freefall's own words are in the phrase only when it talked then, or a moment before.
        # An answer of a word or two may well repeat its question: "Do you mean Notepad?" - "Notepad."
        self.began = began
        near = gap < (0.8 if len(text.split()) > 2 else 0.2) or any(at > began for at, _ in self.voice.said)
        echo = self.voice.echo() if near else ""
        if echo:
            mine = without_echo(text, echo)
            if mine != text:
                self.echoes += 1
            elif not self.echoes:
                self.clean += 1
            text = mine
            if not text:
                d.plan.advance()
                return
        shown, text = text, called.plain(text)  # “Hey Ada, …” is “Freefall, …” from here on
        if shown != text:
            d.journal.write("CALLED", shown)
        if bare(text) == "emergency stop":  # asleep, in private mode, without a plan: it always works
            d.mine(text) or d.plan.hear(text, spoken=True)
            return
        if self.asleep or self.resting:
            shown = text
            rest = own.called(text)
            if rest is None:
                if bare(text) in STOP and (d.task or d.plan.busy):
                    d.plan.stop()
                elif self.resting:
                    self.status("Listening")
                return
            if self.asleep:
                self.wake()
            self.attend()
            if not rest or bare(rest) in own.WAKE:
                self.tell("I am listening.")
                return
            text = rest
        if d.private and d.private.on:
            d.private.take(self.letters or text)  # a password or a code: neither shown nor kept nor sent
            return
        self.voice.hush()  # the user talks: be quiet
        d.handsfree.panel.linger()
        d.pill.say(self.fit(shown), "working")
        if self.first:
            if d.mine(text) or d.setup.hear(text) or self.first:
                return
        if d.mine(text):
            self.meant()
            return
        key = re.sub(r"[^\w ]", "", text.casefold()).strip()
        if d.confirmation and not d.plan.enabled() and (agreed(bare(text)) or refused(bare(text))):
            d.decide(agreed(bare(text)) and time.monotonic() >= d.armed)
            return
        if d.plan.enabled():
            d.plan.hear(text, spoken=True)
            return
        # Without a plan (questions, or Drive with a review step): one request at a time.
        if stop_phrase(text) or key in ("pause", "cancel task", "stop the task", "stop that", "cancel it"):
            if d.task:
                d.stop_task(voice=True)
            d.end_modes()
            self.previous = self.pending = ""
            d.pending_q = None
            self.status("Listening")
            return
        if not key or d.confirmation or QApplication.activeModalWidget() or not permits_text(text):
            d.handsfree.panel.present("Command skipped. Check the active window or request.", True)
            return
        from ffdrive.intent import correct, sensitive

        if self.previous and not sensitive(self.previous):
            text = correct(text, self.previous)
        if d.task:
            d.stop_task(voice=True)
        self.pending = text
        self.dispatch()

    def dispatch(self):
        d = self.d
        if not self.active or d.task or not self.pending:
            return
        text, self.pending = self.pending, ""
        if d.closing or not d.gemini_voice_ready() or not d.can_run():
            return
        self.previous = text
        d.start_cloud(text)
        if not d.task and d.result:
            self.reply()

    def finished(self):
        """A request without a plan is over."""
        if not self.active:
            return
        self.status("Listening")
        if self.pending:
            QTimer.singleShot(0, self.dispatch)
        elif self.d.result:
            self.reply()
