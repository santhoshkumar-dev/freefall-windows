"""Freefall is set up and changed by voice, from the first start on. Nothing here needs a model or the internet.

The first start listens at once, on this PC, before anything is allowed. Its three pages are in welcome.py.
"""

import re
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ffdrive import called, indic_ear, styles, tongues
from ffdrive.mind import STOP, agreed, bare, refused
from . import colours, signin
from .common import Voiced
from .own import exact

BACK = 20.0  # seconds until a changed voice or ear goes back without an answer
BEGIN = re.compile(
    r"(?:show |open )?(?:me )?(?:the )?welcome(?: page| again)?|(?:(?:start|run|begin|do) )?(?:the )?(?:hands ?free )?set ?up(?: (?:for )?hands ?free)?(?: mode)?|(?:turn on )?hands ?free(?: mode)?|turn on automatic drive"
)
KEEP = {
    "keep it",
    "keep that",
    "keep it like this",
    "keep it like that",
    "leave it",
    "leave it like this",
    "leave it like that",
    "thats better",
    "that is better",
    "better",
    "much better",
}
UNDO = {"change it back", "put it back", "as it was", "as before"}

SAY = r"(?:speak|talk)s?(?: to me)?(?: a (?:bit|little))?"
CAPTION = r"(?:the |your )?(?:captions?|subtitles?)"
TUNE = [
    (re.compile(pattern), key, step)
    for pattern, key, step in (
        (rf"{SAY} (?:faster|quicker|more quickly)|(?:faster|quicker) voice|voice faster", "voice_rate", 1),
        (
            rf"{SAY} (?:slower|more slowly|slowly)|(?:speak|talk)s (?:lower|lowly)|slower voice|voice slower",
            "voice_rate",
            -1,
        ),  # “speaks lower” is how it is heard
        (rf"{SAY} (?:louder|up|more loudly)|louder voice|voice louder", "voice_volume", 1),
        (
            rf"{SAY} (?:softer|quieter|more quietly|more softly)|(?:softer|quieter) voice|voice (?:softer|quieter)",
            "voice_volume",
            -1,
        ),
        (r"wait (?:a (?:bit|little) )?longer(?: for me)?|(?:give me|i need) more time|let me finish", "pause", 1),
        (r"wait (?:a (?:bit|little) )?(?:less|shorter)|dont wait so long|react faster", "pause", -1),
        (r"speak less|talk less|dont speak|stop reading (?:aloud|out loud)|voice off", "voice_replies", -1),
        (r"speak more|talk more|speak (?:to me )?again|read aloud|voice on", "voice_replies", 1),
        (rf"(?:larger|bigger) {CAPTION}|(?:make )?{CAPTION} (?:larger|bigger)", "caption_size", 1),
        (rf"smaller {CAPTION}|(?:make )?{CAPTION} smaller", "caption_size", -1),
        (rf"(?:put |move )?{CAPTION} (?:at |to |on )?(?:the )?top", "caption_place", "top"),
        (rf"(?:put |move )?{CAPTION} (?:at |to |on )?(?:the )?bottom", "caption_place", "bottom"),
        (
            rf"(?:put |move )?{CAPTION} (?:at |to |near |next to )?(?:the )?(?:mouse|pointer|cursor)",
            "caption_place",
            "pointer",
        ),
    )
]
# Every step that there is, the first value, and what is said about up, down and no further.
STEPS = {
    "voice_rate": (
        range(-9, 10, 2),
        1,
        "I speak faster now.",
        "I speak slower now.",
        "I am already as fast or slow as I can be.",
    ),
    "voice_volume": (
        range(20, 101, 20),
        100,
        "My voice is louder now.",
        "My voice is softer now.",
        "My voice is already at its end. Say “louder” to turn up the whole PC.",
    ),
    "pause": (
        (0, 1.0, 1.5, 2.0, 2.5, 3.0),
        0,
        "I wait longer now when you pause.",
        "I answer sooner now when you pause.",
        "That is already as far as it goes.",
    ),
    "voice_replies": (
        (False, True),
        False,
        "I speak from now on.",
        "From now on I only show what I say, my questions too.",
        "That is how it is already.",
    ),
    "caption_size": (
        (15, 19, 24, 30, 38),
        15,
        "The captions are larger.",
        "The captions are smaller.",
        "That is already the last size.",
    ),
}
PROVED = ("voice_rate", "voice_volume", "pause")  # without them nobody may be understood any more: they need an answer

WITH_WINDOWS = re.compile(
    r"(?:start|open)(?: yourself| by yourself| automatically)? (?:with windows|with the (?:pc|computer)|when i sign in|at (?:login|sign ?in)|when windows starts)|start (?:by yourself|automatically)"
)
SETTINGS = {
    "freefall settings",
    "open freefall settings",
    "open the freefall settings",
    "show freefall settings",
    "open settings of freefall",
    "open your settings",
    "show your settings",
    "your settings",
}
SIGN_IN = re.compile(
    r"check (?:my |the )?(?:sign ?in|login|log in)|can i (?:sign|log) in (?:by voice|without (?:my )?hands)"
)
# Changing the language of the ear by voice. English is understood in each of them, so this always works
SPEAK = re.compile(
    r"(?:please )?(?:switch to|change to|change (?:the |my )?language to|use|speak|listen (?:to|in)|understand|i (?:want to )?speak|(?:the |my )?language is) (?:only )?([^\d]{2,24}?)(?: and english| only| mode| language)?|([^\d]{2,24}?) (?:mode|language)",
    re.I,
)
EVERY = re.compile(
    r"(?:please )?(?:(?:switch to|use|turn on|change to) )?(?:auto(?:matic)?|automatically)(?: (?:detect|detection|language)(?: (?:the |my )?(?:language|detection))?)?|(?:please )?detect (?:the |my )?language(?: automatically)?|"
    r"(?:understand|listen to|i speak) (?:all|every|any) languages?"
)
KEEPS = re.compile(
    r"(?:please )?(?:always|keep) listen(?:ing)?(?: to me)?(?: without (?:your|the|my) name)?|(?:please )?(?:only listen|listen only|only react|react only) (?:to|for|when i (?:say|call)) (your name|the name|you|it)"
)
# Who understands the voice: the speech model of this PC, or the one on the server
EAR = re.compile(
    r"(?:please )?(?:listen(?: to me)?|hear me|understand me|use the ear|use the speech model|(?:switch|change|go)(?: back)?) (?:on|to|with|through|from) (?:the |your |my |this )?(?:speech )?(server|cloud|internet|sar[vw]am|pc|computer)(?: again| instead)?"
)
ALL = {
    "show all commands",
    "all commands",
    "show the whole list",
    "show the list",
    "list all commands",
    "show everything i can say",
}

EXAMPLES = {
    "browser": ("Search the web for train times", "Read this page", "Scroll down", "Go back", "Open a new tab"),
    "explorer.exe": (
        "Open the newest file",
        "Go to Downloads",
        "Sort by date",
        "Rename this file",
        "Close this window",
    ),
    "text": ("Write hello", "Undo that", "Save it", "Read this out", "Open my mail"),
    "mail": ("Read the newest mail", "Answer it", "Write a mail", "Scroll down", "Search my mail for the invoice"),
    "": ("Open my mail", "Search the web for train times", "Click Save", "Scroll down", "Write a note"),
}
KINDS = (
    dict.fromkeys(("msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"), "browser")
    | dict.fromkeys(("notepad.exe", "winword.exe", "wordpad.exe"), "text")
    | dict.fromkeys(("outlook.exe", "olk.exe"), "mail")
    | {"explorer.exe": "explorer.exe"}
)
LIST = (
    "What you can say. Your own words work as well.",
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
    "Credits: my credits, buy credits, redeem code …, connect my account",
    "Captions: larger captions, smaller captions, captions at the top, at the bottom",
    "Settings: Freefall settings, set up hands-free, start with Windows, check my sign-in",
    "Help: what can I say, show all commands",
    "Freefall: drive mode, view mode, restart Freefall, close Freefall",
)


class Setup:
    def __init__(self, desk):
        self.d = desk
        self.proof = QTimer(desk, singleShot=True, timeout=self.late)
        self.reset()
        self.wear()

    def reset(self):
        self.on = False  # the first start: listen on this PC although nothing is set up yet, and send nothing
        self.sheet = self.old = None  # the welcome; what was changed and has not proved itself, as it was before
        self.until = self.hinted = 0.0
        self.proof.stop()

    busy = False  # Voiced asks whether somebody else is talking

    def tell(self, text, limit=700):
        self.d.say(text, limit)

    # ---- the first start
    def first(self):
        """The welcome. False when somebody closed it and nothing is set up yet: Freefall ends then."""
        from .welcome import Welcome

        d, before = self.d, bool(self.d.s.get("onboarded"))
        heard = d.listener.wanted or d.listener.active
        if not self.allowed():
            self.on = True
            if not heard:
                d.listener.toggle()  # it hears on this PC, and tells nobody
        self.sheet = Welcome(d)
        d.pill.arrange()  # nothing else is shown meanwhile
        done = bool(self.sheet.exec())
        self.sheet = None
        if (
            not done and d.allowed() and not before
        ):  # closed by somebody for whom all is set up already: it does not come back at each start
            d.s["onboarded"] = True
            d.save()
        self.on = False
        wanted = heard or done and bool(d.s.get("gemini_live_start"))
        if bool(d.listener.wanted or d.listener.active) != wanted:
            d.listener.toggle()
        d.pill.arrange()
        if done:
            self.tell(
                "That was all. Now try it: say “open Notepad”, for example."
                if d.listener.wanted
                else "That was all. Click on the blossom, and type what you want."
            )
        return done or before or d.allowed()

    def begin(self):
        """“Set up hands-free”, or the welcome once more."""
        if not self.sheet:
            self.first()

    def allowed(self):
        s = self.d.s
        return self.d.plan.enabled() and bool(s.get("gemini_live_start")) and s.get("gemini_continuous", True)

    def with_windows(self, on):
        from .settings import update

        update(self.d, "startup", on)
        self.tell(
            "Windows did not let me do that. Somebody can switch it on in the Windows settings, under startup apps."
            if (signin.start() == "on") != on
            else "Okay. I start by myself when you sign in."
            if on
            else "Okay. After a restart somebody has to start me."
        )

    def stop(self):
        """“Stop” has nothing to stop here."""

    # ---- what is said to it
    def hear(self, text):
        d, key = self.d, bare(text)
        if key in STOP:  # only during the first start
            return True
        free = not (d.own.question or d.pending_q or d.plan.asked)  # a “yes” can only be meant for the change
        if self.old and (key in KEEP or free and agreed(key)):
            self.old = None
            self.tell("Good, I leave it like this.")
        elif self.old and (key in UNDO or free and refused(key)):
            self.undo("Okay, it is as it was before.")
        elif d.listener.far() and (keeps := KEEPS.fullmatch(key)):
            from .settings import update

            update(d, "rest_after", 3 if keeps[1] else 0)
            self.tell(
                "After three minutes without a request I only react to my name."
                if keeps[1]
                else "I keep listening without my name now. Then a television or other people cost something as well."
            )
        elif d.listener.paid and EVERY.fullmatch(key):
            from .settings import speak

            speak(d, "auto")
            self.tell(
                "I find out by myself now which language you speak: every Indian language and English, also mixed."
            )
        elif (said := SPEAK.fullmatch(key)) and (speech := tongues.called(said[1] or said[2])):
            from .settings import speak

            name = tongues.LANGUAGES[speech][0]
            if speech != "en" and not indic_ear.there() and not d.listener.far():
                self.tell(
                    f"The speech model for {name} is not on this PC yet. Somebody has to run tools\\get_languages.py once."
                )
                return True
            speak(d, speech)
            self.tell(
                "I listen to English now."
                if speech == "en"
                else f"I understand {name} and English now. {tongues.LANGUAGES[speech][1]}"
            )
        elif (where := EAR.fullmatch(key)) and d.s.get("ear_server"):
            from .settings import update

            server = where[1] not in ("pc", "computer")
            if not server and not indic_ear.there():
                self.tell("This PC has no speech model, so the server has to understand you.")
            else:
                update(d, "ear_far", server)
                self.tell(
                    (
                        "Sarvam understands you now. Your voice goes there while you talk."
                        if d.listener.paid
                        else "The server understands you now. Your voice goes there while you talk, and nothing is kept."
                    )
                    + " Passwords are still understood on this PC."
                    if server
                    else "This PC understands you by itself again."
                )
        elif (name := called.wish(text)) is not None:
            from .settings import update

            if why := called.problem(name):
                self.tell(why)
            else:
                update(d, "called", name)
                self.tell(
                    f"Good, call me {name} from now on: “Hey {name}, open my mail”. Freefall still works too."
                    if name
                    else "Okay, just call me Freefall again."
                )
        elif (chosen := styles.wish(text)) and chosen[0] == "tone":
            from .settings import update

            update(d, *chosen)
            self.tell(
                {
                    "friendly": "Sure! From now on I talk to you like a friend.",
                    "professional": "Certainly. From now on I answer in a professional tone.",
                    "short": "Okay. Short from now on.",
                    "playful": "Deal. From now on with a wink.",
                }.get(chosen[1], "Okay, I talk the normal way again.")
            )
        elif chosen:
            from .settings import update

            update(d, *chosen)
            what = "I answer" if chosen[0] == "answers_in" else "I type your messages"
            self.tell(
                f"{what} in {styles.name(chosen[1])} from now on."
                if chosen[1]
                else f"{what} in the language that you speak."
            )
        elif self.tuned(key):
            pass
        elif BEGIN.fullmatch(key):
            self.open(self.begin)
        elif WITH_WINDOWS.fullmatch(key):
            d.question(
                "I would start by myself each time you sign in to Windows, and listen. Shall I?",
                lambda ok: self.with_windows(True) if ok else self.tell("Okay, I won't."),
            )
        elif (rest := re.sub(r"^(?:dont|do not|stop|never) ", "", key)) != key and WITH_WINDOWS.fullmatch(
            rest.replace("starting", "start")
        ):
            d.question(
                "After a restart of the PC somebody then has to start me by hand. Shall I stay away until then?",
                lambda ok: self.with_windows(False) if ok else self.tell("Okay, I still start by myself."),
            )
        elif exact(text) in SETTINGS:  # “open settings” alone is about those of Windows
            self.open(lambda: d.open_settings())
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
        else:
            QTimer.singleShot(0, self.d, show)

    def unused(self, key):
        """Heard, but Freefall may not act: say so instead of doing nothing."""
        d = self.d
        if (
            d.plan.enabled()
            or not d.listener.active
            or d.mode() == "view"
            and not self.on
            or QApplication.activeModalWidget()
        ):
            return
        if len(key.split()) > 1 and time.monotonic() - self.hinted > 20:
            self.hinted = time.monotonic()
            self.tell("I heard you, but I may not work by myself yet. Say “set up hands-free” to change that.")

    # ---- voice, ear and captions
    def wear(self):
        """Use what is in the settings."""
        s, voice = self.d.s, self.d.listener.voice
        voice.rate, voice.volume, voice.on = (
            s.get("voice_rate", 1),
            s.get("voice_volume", 100),
            bool(s.get("voice_replies")),
        )
        if voice.on:
            voice.tune()
        else:
            voice.stop()
        self.d.handsfree.panel.tune(s.get("caption_size", 15), s.get("caption_place", "top"))

    def put(self, key, value):
        from .settings import update

        update(self.d, key, value)
        self.wear()

    def tuned(self, key):
        """One of the phrases that change how Freefall talks, listens, writes or looks."""
        wanted = colours.asked(key, self.d.theme.scheme)
        if wanted is not None:
            if wanted:
                self.put("colors", wanted)
            self.tell(
                f"My colour is {colours.get(wanted).label} now."
                if wanted
                else "I have these colours: " + ", ".join(one.label for one in colours.SETS.values()) + "."
            )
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
                    proof = ""  # as it was at first: that has proved itself
                    if self.old:
                        self.old.pop(name, None)
                told = (more if step > 0 else less) + proof
                if name == "voice_replies" and step < 0:
                    self.tell(told)  # the last words that are heard
                self.put(name, value)
                if name != "voice_replies" or step > 0:
                    self.tell(told)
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
        self.tell(
            "Just say what you want, in your own words. For example: "
            + ". ".join(examples)
            + ". Say “stop” to stop me, and “go to sleep” when I should not listen. "
            "The whole list is on the screen."
        )
        d.handsfree.panel.present(LIST, True)

    # ---- signing in to Windows
    def sign_in(self):
        found = signin.check()
        told = " ".join(f"{point[0].upper() + point[1:]}: {state}." for point, state in found)
        point = next((point for point, state in found if state == "off"), None)
        if not point:
            self.tell(told + (" You are ready." if all(state == "on" for _, state in found) else ""))
        elif point == signin.START:
            self.d.question(
                f"{told} I can start by myself after you sign in. Shall I?",
                lambda ok: self.with_windows(True) if ok else self.tell("Okay, I won't."),
            )
        else:
            self.d.question(
                f"{told} {signin.WHY[point]} I can open that page of the Windows settings, and change nothing there. Shall I?",
                lambda ok: signin.open_page(point) if ok else self.tell("Okay, I won't."),
            )
