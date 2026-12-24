"""Freefall is set up and changed by voice, from the first start on. Nothing here needs a model or the internet.

The first start listens at once, on this PC, before anything is allowed. It asks one thing after the other, does nothing
without an answer, and goes on at the next start where it was. It is over when the first command has worked.
"""
import re
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ffdrive.mind import STOP, agreed, bare, nod, refused
from . import colours, signin
from .common import SETTLE, Voiced, verdict
from .own import exact

NAMES = {"gemini": "Google Gemini", "foundry": "Microsoft Foundry", "openai": "OpenAI"}
HELLO = "Welcome to Freefall. I listen on this PC, and nothing leaves it. I can set everything up with you by voice, so that you never need your hands. Shall I?"
LATER = "Say “set up hands-free” when you want to go on."
AGAIN = 45.0            # seconds of silence until a question is asked again
BACK = 20.0             # seconds until a changed voice or ear goes back without an answer
BEGIN = re.compile(r"(?:(?:start|run|begin|do) )?(?:the )?(?:hands ?free )?set ?up(?: (?:for )?hands ?free)?(?: mode)?|(?:turn on )?hands ?free(?: mode)?|turn on automatic drive")
KEEP = {"keep it", "keep that", "keep it like this", "keep it like that", "leave it", "leave it like this", "leave it like that", "thats better", "that is better", "better", "much better"}
UNDO = {"change it back", "put it back", "as it was", "as before"}

SAY = r"(?:speak|talk)s?(?: to me)?(?: a (?:bit|little))?"
CAPTION = r"(?:the |your )?(?:captions?|subtitles?)"
TUNE = [(re.compile(pattern), key, step) for pattern, key, step in (
    (rf"{SAY} (?:faster|quicker|more quickly)|(?:faster|quicker) voice|voice faster", "voice_rate", 1),
    (rf"{SAY} (?:slower|more slowly|slowly)|(?:speak|talk)s (?:lower|lowly)|slower voice|voice slower", "voice_rate", -1),      # “speaks lower” is how it is heard
    (rf"{SAY} (?:louder|up|more loudly)|louder voice|voice louder", "voice_volume", 1),
    (rf"{SAY} (?:softer|quieter|more quietly|more softly)|(?:softer|quieter) voice|voice (?:softer|quieter)", "voice_volume", -1),
    (r"wait (?:a (?:bit|little) )?longer(?: for me)?|(?:give me|i need) more time|let me finish", "pause", 1),
    (r"wait (?:a (?:bit|little) )?(?:less|shorter)|dont wait so long|react faster", "pause", -1),
    (r"speak less|talk less|dont speak|stop reading (?:aloud|out loud)|voice off", "voice_replies", -1),
    (r"speak more|talk more|speak (?:to me )?again|read aloud|voice on", "voice_replies", 1),
    (rf"(?:larger|bigger) {CAPTION}|(?:make )?{CAPTION} (?:larger|bigger)", "caption_size", 1),
    (rf"smaller {CAPTION}|(?:make )?{CAPTION} smaller", "caption_size", -1),
    (rf"(?:put |move )?{CAPTION} (?:at |to |on )?(?:the )?top", "caption_place", "top"),
    (rf"(?:put |move )?{CAPTION} (?:at |to |on )?(?:the )?bottom", "caption_place", "bottom"),
    (rf"(?:put |move )?{CAPTION} (?:at |to |near |next to )?(?:the )?(?:mouse|pointer|cursor)", "caption_place", "pointer"))]
# Every step that there is, the first value, and what is said about up, down and no further.
STEPS = {"voice_rate": (range(-9, 10, 2), 1, "I speak faster now.", "I speak slower now.", "I am already as fast or slow as I can be."),
         "voice_volume": (range(20, 101, 20), 100, "My voice is louder now.", "My voice is softer now.", "My voice is already at its end. Say “louder” to turn up the whole PC."),
         "pause": ((0, 1.0, 1.5, 2.0, 2.5, 3.0), 0, "I wait longer now when you pause.", "I answer sooner now when you pause.", "That is already as far as it goes."),
         "voice_replies": ((False, True), False, "I speak from now on.", "From now on I only show what I say, my questions too.", "That is how it is already."),
         "caption_size": ((15, 19, 24, 30, 38), 15, "The captions are larger.", "The captions are smaller.", "That is already the last size.")}
PROVED = ("voice_rate", "voice_volume", "pause")       # without them nobody may be understood any more: they need an answer

WITH_WINDOWS = re.compile(r"(?:start|open)(?: yourself| by yourself| automatically)? (?:with windows|with the (?:pc|computer)|when i sign in|at (?:login|sign ?in)|when windows starts)|start (?:by yourself|automatically)")
SETTINGS = {"freefall settings", "open freefall settings", "open the freefall settings", "show freefall settings", "open settings of freefall", "open your settings", "show your settings", "your settings"}
HISTORY = {"open history", "show history", "show my history", "open the history", "show the history", "history"}
PRACTICE = {"show me how it works", "show me how", "practice", "practise", "let me practice", "let me practise", "open the practice page", "show me how this works"}
SIGN_IN = re.compile(r"check (?:my |the )?(?:sign ?in|login|log in)|can i (?:sign|log) in (?:by voice|without (?:my )?hands)")
ALL = {"show all commands", "all commands", "show the whole list", "show the list", "list all commands", "show everything i can say"}

EXAMPLES = {"browser": ("Search the web for train times", "Read this page", "Scroll down", "Go back", "Open a new tab"),
            "explorer.exe": ("Open the newest file", "Go to Downloads", "Sort by date", "Rename this file", "Close this window"),
            "text": ("Write hello", "Undo that", "Save it", "Read this out", "Open my mail"),
            "mail": ("Read the newest mail", "Answer it", "Write a mail", "Scroll down", "Search my mail for the invoice"),
            "": ("Open my mail", "Search the web for train times", "Click Save", "Scroll down", "Write a note")}
KINDS = dict.fromkeys(("msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"), "browser") | dict.fromkeys(("notepad.exe", "winword.exe", "wordpad.exe"), "text") | \
    dict.fromkeys(("outlook.exe", "olk.exe"), "mail") | {"explorer.exe": "explorer.exe"}
LIST = ("What you can say. Your own words work as well.",
        "Apps: open Notepad, switch to Edge, close this window, show the desktop",
        "Web: search the web for …, open a new tab, go back, read this page",
        "On the screen: click Save, scroll down, press Enter, zoom in",
        "Text: type …, undo that, select everything, copy that, save it",
        "Much text: start dictation, scratch that, correct …, replace … with …, stop dictation",
        "Things without a name: show numbers, show grid, start scrolling, hold shift, drag … to …",
        "Signing in: log me in, save a login, make a new password, read in the code",
        "Memory: remember that …, what do you know about me, forget …, when I say …, open …",
        "Sound: louder, quieter, mute, volume 40, pause the music",
        "While I work: stop, wait, continue, skip that, try again",
        "About me: what are you doing, what did you do, say that again, read on",
        "My ear: go to sleep, wake up, wait longer, wait less",
        "My answers: I write them. Voice on, voice off, speak slower, speak louder",
        "Captions: larger captions, smaller captions, captions at the top, at the bottom",
        "Settings: Freefall settings, set up hands-free, start with Windows, check my sign-in",
        "Help: what can I say, show me how it works, open history",
        "Freefall: drive mode, view mode, restart Freefall, close Freefall")


class Setup:
    def __init__(self, desk):
        self.d = desk
        self.clock = QTimer(desk, interval=1000, timeout=self.watch)
        self.proof = QTimer(desk, singleShot=True, timeout=self.late)
        self.reset()
        self.wear()

    def reset(self):
        self.on = False             # the first start: listen on this PC although nothing is set up yet, and send nothing
        self.hands = False          # the person works by voice: the microphone stays on
        self.hello = False
        self.question = self.sheet = self.old = None        # old: what was changed and has not proved itself, as it was before
        self.waiting, self.seen, self.first_words = "", [], ""
        self.since = self.armed = self.until = self.hinted = 0.0
        self.times = 0
        self.asked_start = False
        self.clock.stop()
        self.proof.stop()

    @property
    def busy(self):
        """The set-up is talking: a window that opens keeps quiet."""
        return bool(self.question) or self.waiting == "key"

    def tell(self, text, limit=700):
        self.d.say(text, limit)

    # ---- the first start
    def first(self):
        """The first start. False when somebody closed the window by hand: Freefall ends then."""
        self.asked_start = self.d.s.get("startup") is False
        if self.allowed():
            self.begin()                # only the last steps are missing: no window has to be closed for them
            return True
        from .pages import Onboarding
        self.sheet, self.hello = Onboarding(self.d), True
        self.begin()
        done = bool(self.sheet.exec())
        self.sheet = None
        if self.hands:
            return True             # whoever talks to Freefall cannot start it again
        self.question, self.waiting, self.on = None, "", False
        self.clock.stop()
        if self.d.listener.wanted:
            self.d.listener.toggle()
        return done

    def begin(self):
        """Ask for what is missing, one thing after the other. The first start, or “set up hands-free”."""
        self.on, self.waiting = True, ""
        if not (self.d.listener.wanted or self.d.listener.active):
            self.d.listener.toggle()
        self.clock.start()
        self.ahead()

    def ahead(self):
        d = self.d
        if self.hello:
            self.ask(HELLO, self.welcome, self.by_hand)
        elif not self.allowed():
            self.ask_to_send()
        elif not (self.asked_start or signin.start() == "on"):
            lock = "Your screen saver still locks it, and then I can't hear you. " if signin.screen_lock() else ""
            self.ask(f"While I listen, the PC does not go to sleep by itself. {lock}I can also start by myself each time you sign in to Windows. Shall I?",
                     lambda: self.with_windows(True, self.ahead), self.not_with_windows)
        elif not self.has_key(d.s.get("cloud_provider")):
            self.need_key()
        elif d.s.get("onboarded"):
            self.over("Everything is set up. Just say what you want.")
        else:
            self.waiting, self.seen = "trial", list(d.plan.steps)
            self.tell(f"{self.first_words}That was all. Now try it: ask me to open Notepad, for example.")
            self.first_words = ""

    def welcome(self):
        self.hello, self.hands = False, True
        self.ahead()

    def by_hand(self):
        self.hello = self.hands = False
        self.tell("Okay. Then please use the window in front of you. As long as it is open I still listen on this PC. Say “set up hands-free” if you need my voice after all.")

    def allowed(self):
        s = self.d.s
        return self.d.plan.enabled() and bool(s.get("gemini_live_start")) and s.get("gemini_continuous", True)

    def has_key(self, code):
        from ffdrive import cloud
        try:
            return bool(self.model(code) and cloud.credential(code, cloud.endpoint(code, self.d.s.get("cloud_endpoints", {}).get(code, ""))))
        except (cloud.CloudError, OSError, KeyError):
            return False

    def model(self, code):
        from ffdrive.cloud import RECOMMENDED
        return self.d.s.get("cloud_models", {}).get(code) or RECOMMENDED.get(code)

    def planner(self):
        """Who plans the tasks: the one of the settings, or one whose key is on this PC already."""
        chosen = self.d.s.get("cloud_provider")
        codes = [chosen] * (chosen in NAMES) + [code for code in NAMES if code != chosen]
        return next((code for code in codes if self.has_key(code)), codes[0])

    def ask_to_send(self):
        code, s = self.planner(), self.d.s
        blocked = "You had blocked that, and I would allow it again. " if s.get("private") or s.get("redact_typing") else ""
        self.ask(f"I would listen all the time, on this PC. To plan your tasks I send your words, the names of what is on the screen, and a picture of the window in front "
                 f"to {NAMES[code]}. {blocked}That can cost money. Before I send, pay or delete something, I ask you. Shall I work like that? Then please name it: allow.",
                 lambda: self.grant(code), self.not_allowed, "allow")

    def grant(self, code):
        from .pages import update
        d = self.d
        wanted = {"cloud_provider": code, "cloud_models": {**d.s.get("cloud_models", {}), code: self.model(code)}, "cloud_mode": "Cloud", "private": False, "redact_typing": False,
                  "allow_drive": True, "benchmark_planner": False, code + "_direct_tasks": True, "gemini_auto_drive": True, "gemini_auto_voice": True,
                  "gemini_continuous": True, "gemini_live_start": True, "local_voice": True}
        d.listener.provider = code      # the ear on this PC stays the same
        for key, value in wanted.items():
            if d.s.get(key) != value:
                update(d, key, value)
        if d.host:
            d.stop_services()
        d.mode_btns["drive"].setChecked(True)
        d.mode_changed()
        d.listener.begin()              # a change of the mode turns it off
        self.on, self.hands = False, True
        if self.sheet:
            self.sheet.accept()
        self.ahead()

    def not_allowed(self):
        self.tell("Okay, everything stays as it was." if self.back() else f"Okay, nothing is sent, and I can't work for you yet. {LATER}")

    def back(self):
        """Only a first start keeps every word to itself. A Freefall that worked before goes on working."""
        if self.d.s.get("onboarded") and self.d.plan.enabled():
            self.on = False
        return not self.on

    def not_with_windows(self):
        self.d.s["startup"] = False     # an answer too: not asked again at the next start
        self.d.save()
        self.asked_start = True
        self.ahead()

    def with_windows(self, on, then=None):
        from .pages import update
        self.asked_start = True
        update(self.d, "startup", on)
        text = ("Windows did not let me do that. Somebody can switch it on in the Windows settings, under startup apps." if (signin.start() == "on") != on else
                "Okay. I start by myself when you sign in." if on else "Okay. After a restart somebody has to start me.")
        if then:
            self.first_words = text + " "
            then()
        else:
            self.tell(text)

    def need_key(self):
        self.waiting = "key"
        code = self.d.s.get("cloud_provider")
        what = "the settings file for Microsoft Foundry has to be chosen on this page" if code == "foundry" else f"a key from {NAMES.get(code, 'the provider')} has to be pasted on this page and saved"
        self.tell(f"{self.first_words}Now somebody has to help you once: {what}. Please don't read a key out to me, it is a secret. I go on by myself as soon as it is there.")
        self.first_words = ""
        QTimer.singleShot(0, self.d, self.key_page)

    def key_page(self):
        self.d.open_settings(2)
        if self.waiting == "key" and not self.has_key(self.d.s.get("cloud_provider")):
            self.tell(f"There is still no key. Until then I can only do simple things, like opening an app. {LATER}")

    def watch(self):
        """Once a second while the set-up runs: ask again, or go on by itself."""
        d, ear = self.d, self.d.listener
        if ear.voice.busy or ear.talking or ear.writing:
            return
        if self.question:
            if time.monotonic() - self.since > AGAIN and self.times < 5:
                self.times += 1
                self.put_question()
        elif self.waiting == "key" and self.has_key(d.s.get("cloud_provider")):
            window = QApplication.activeModalWidget()
            if isinstance(window, Voiced):
                if window.windowTitle() != "Settings":
                    return              # the helper is still busy there
                window.accept()
            self.waiting = ""
            self.ahead()
        elif self.waiting == "trial" and any(s.state == "done" and s.kind != "say" and not any(s is old for old in self.seen) for s in d.plan.steps):
            from .pages import update
            update(d, "onboarded", True)
            self.over("It works. You are ready. Say “help” to see what you can say, and “go to sleep” when I should not listen.")
        elif not self.waiting:
            self.clock.stop()

    def over(self, text):
        self.waiting, self.on = "", False
        self.clock.stop()
        self.tell(text)

    # ---- asking
    def ask(self, text, then, otherwise, wanted=""):
        self.question = self.first_words + text, then, otherwise, wanted
        self.first_words, self.times = "", 0
        self.put_question()

    def put_question(self):
        text, *_, wanted = self.question
        self.since, self.armed = time.monotonic(), time.monotonic() + SETTLE
        self.tell(text)
        self.d.handsfree.panel.present(f"{text} Say “yes{', ' + wanted + ' it' if wanted else ''}” or “no”.")

    def answered(self, text, key):
        _, then, otherwise, wanted = self.question
        said = verdict(key, wanted)
        if said is None and self.d.own.hear(text):
            return True             # “help”, “say that again”, “go to sleep”
        if said is None:
            if self.d.plan.enabled() and len(key.split()) > 3:
                self.stop()             # something else is wanted now
                return False
            if len(key.split()) <= 8 and not nod(key):
                self.put_question()
        elif time.monotonic() < self.armed or 0 < self.d.listener.began < self.since:      # said before the question
            self.tell("Please say that again.")
        elif said == "name":
            self.tell(f"Please name it together with your answer: {wanted}.")
        else:
            self.question = None
            (then if said else otherwise)()
        return True

    def stop(self):
        """“Stop”: the question is dropped. The trial goes on: it may well be the first task that is stopped."""
        if self.question or self.waiting == "key":
            self.question, self.waiting = None, ""
            self.back()
            QTimer.singleShot(0, self.d, lambda: self.tell(f"The set-up is stopped. {LATER}"))

    # ---- what is said to it
    def hear(self, text):
        d, key = self.d, bare(text)
        if key in STOP:             # only during the first start
            self.hands = True
            if d.task:
                d.stop_task(voice=True)
            self.stop()
            return True
        free = not (self.question or d.pending_q or d.plan.asked)      # a “yes” can only be meant for the change
        if self.old and (key in KEEP or free and agreed(key)):
            self.old = None
            self.tell("Good, I leave it like this.")
        elif self.old and (key in UNDO or free and refused(key)):
            self.undo("Okay, it is as it was before.")
        elif self.tuned(key):
            pass
        elif self.question:
            return self.answered(text, key)
        elif BEGIN.fullmatch(key):
            self.hello = False
            self.hands = True
            self.asked_start = False
            self.begin()
        elif WITH_WINDOWS.fullmatch(key):
            d.question("I would start by myself each time you sign in to Windows, and listen. Shall I?", lambda ok: self.with_windows(True) if ok else self.tell("Okay, I won't."))
        elif (rest := re.sub(r"^(?:dont|do not|stop|never) ", "", key)) != key and WITH_WINDOWS.fullmatch(rest.replace("starting", "start")):
            d.question("After a restart of the PC somebody then has to start me by hand. Shall I stay away until then?", lambda ok: self.with_windows(False) if ok else self.tell("Okay, I still start by myself."))
        elif exact(text) in SETTINGS:       # “open settings” alone is about those of Windows
            self.open(lambda: d.open_settings())
        elif key in HISTORY:
            self.open(lambda: d.open_history())
        elif key in PRACTICE:
            from .pages import Tutor
            self.open(lambda: Tutor(d).exec())
        elif SIGN_IN.fullmatch(key):
            self.sign_in()
        elif key in ALL:
            self.tell("Here is the whole list. It stays for a minute.")
            d.handsfree.panel.present(LIST, True)
        else:
            self.unused(key)
            return False
        return True

    def open(self, show):
        """A window of Freefall. It opens after this phrase is done with, or nothing more is heard behind it."""
        if QApplication.activeModalWidget():
            self.tell("Please say “close” first.")
        elif self.d.task or self.d.plan.busy:
            self.tell("I am still working. Say “stop” first.")
        else:
            QTimer.singleShot(0, self.d, show)

    def unused(self, key):
        """Heard, but Freefall may not act: say so instead of doing nothing."""
        d = self.d
        if d.plan.enabled() or not d.listener.active or d.mode() == "view" and not self.on or QApplication.activeModalWidget():
            return
        if len(key.split()) > 1 and time.monotonic() - self.hinted > 20:
            self.hinted = time.monotonic()
            self.tell("I heard you, but I may not work by myself yet. Say “set up hands-free” to change that.")

    # ---- voice, ear and captions
    def wear(self):
        """Use what is in the settings."""
        s, voice = self.d.s, self.d.listener.voice
        voice.rate, voice.volume, voice.on = s.get("voice_rate", 1), s.get("voice_volume", 100), bool(s.get("voice_replies"))
        if voice.on:
            voice.tune()
        else:
            voice.stop()
        self.d.handsfree.panel.tune(s.get("caption_size", 15), s.get("caption_place", "top"))

    def put(self, key, value):
        from .pages import update
        update(self.d, key, value)
        self.wear()
        if key == "pause":
            self.d.listener.again()

    def tuned(self, key):
        """One of the phrases that change how Freefall talks, listens, writes or looks."""
        wanted = colours.asked(key, self.d.theme.scheme)
        if wanted is not None:
            if wanted:
                self.put("colors", wanted)
            self.tell(f"My colour is {colours.get(wanted).label} now." if wanted else "I have these colours: " + ", ".join(one.label for one in colours.SETS.values()) + ".")
            return True
        name, step = next(((name, step) for pattern, name, step in TUNE if pattern.fullmatch(key)), ("", 0))
        if not name:
            return False
        if name == "caption_place":
            self.put(name, step)
            self.tell("The captions are here now.")
        else:
            steps, first, more, less, end = STEPS[name]
            now = self.d.s.get(name, first)
            further = [n for n in steps if (n > now if step > 0 else n < now)]
            if not further:
                self.tell(end)
            else:
                value = min(further) if step > 0 else max(further)
                if name in PROVED and value != first:
                    self.old = {name: now, **(self.old or {})}
                    self.until = time.monotonic() + BACK
                    self.proof.start(int(1000 * BACK))
                    proof = " Do you still understand me? Then say “keep it”. Without that I change it back."
                else:
                    proof = ""          # as it was at first: that has proved itself
                    if self.old:
                        self.old.pop(name, None)
                told = (more if step > 0 else less) + proof
                if name == "voice_replies" and step < 0:
                    self.tell(told)     # the last words that are heard
                self.put(name, value)
                if name != "voice_replies" or step > 0:
                    self.tell(told)
        if self.question:
            self.put_question()
        return True

    def undo(self, text):
        before, self.old = self.old, None
        for key, value in before.items():
            self.put(key, value)
        self.tell(text)

    def late(self):
        """Nobody said that the change is good. Whoever is just talking, or waits for the ear to load, gets some more time."""
        ear, now = self.d.listener, time.monotonic()
        if not self.old:
            return
        if now < self.until or now < self.until + 40 and (ear.voice.busy or ear.talking or ear.writing or not ear.up):
            self.proof.start(2000)
        else:
            self.undo("I changed it back, because I heard no answer.")

    # ---- help
    def help(self):
        """At most five examples that fit what is in front, and the whole list to read."""
        d, window = self.d, QApplication.activeModalWidget()
        if isinstance(window, Voiced):
            return self.tell(window.intro(), 600)
        from ffdrive import winutil
        front = winutil.info(d.prev_fg) if d.prev_fg else None
        examples = EXAMPLES[KINDS.get(front.exe.lower() if front else "", "")]
        self.tell("Just say what you want, in your own words. For example: " + ". ".join(examples) + ". Say “stop” to stop me, and “go to sleep” when I should not listen. "
                  "The whole list is on the screen.")
        d.handsfree.panel.present(LIST, True)

    # ---- signing in to Windows
    def sign_in(self):
        found = signin.check()
        told = " ".join(f"{point[0].upper() + point[1:]}: {state}." for point, state in found)
        point = next((point for point, state in found if state == "off"), None)
        if not point:
            self.tell(told + (" You are ready." if all(state == "on" for _, state in found) else ""))
        elif point == signin.START:
            self.d.question(f"{told} I can start by myself after you sign in. Shall I?", lambda ok: self.with_windows(True) if ok else self.tell("Okay, I won't."))
        else:
            self.d.question(f"{told} {signin.WHY[point]} I can open that page of the Windows settings, and change nothing there. Shall I?",
                            lambda ok: signin.open_page(point) if ok else self.tell("Okay, I won't."))
