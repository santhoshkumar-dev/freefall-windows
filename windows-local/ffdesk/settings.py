"""The settings: one window with a few short pages. All of it can be read out, switched and closed by voice as well."""

import os
import re
import sys
import winreg

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication, QButtonGroup, QGridLayout, QWidget

from ffdrive import called, habits, indic_ear, memory, office, reading, styles, tongues

from . import colours, plans
from .account import LIMITS, day, spell, told, used
from .brain import Brain
from .common import ROOT
from .kit import (
    Button,
    Choice,
    Dot,
    Drop,
    Gauge,
    Group,
    Line,
    Page,
    Pick,
    Press,
    Row,
    Sheet,
    Switch,
    beside,
    column,
    empty,
    scrolling,
    words,
)

START_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SIZES = (15, 19, 24)  # of the answers
PAUSES = (0, 1.5, 2.5)  # seconds of silence until Freefall answers. 0: as it thinks best
SHORTCUTS = (
    ("Type something", "Ctrl + Alt + F"),
    ("Stop everything at once", "Ctrl + Alt + X"),
    ("Stop the task", "Esc, twice"),
)


def command():
    """How Windows starts Freefall. That process watches the real one, and starts it again after a crash."""
    return f'"{os.path.join(os.path.dirname(sys.executable), "pythonw.exe")}" "{ROOT / "FreefallDesk.pyw"}"'


def starts():
    """Whether Windows really starts Freefall after the sign-in. Its own list of startup apps can switch that off."""

    def entry(path):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return winreg.QueryValueEx(key, "FreefallDesk")[0]
        except FileNotFoundError:
            return None

    switched = entry(r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run")
    return entry(START_KEY) == command() and not (switched and switched[0] & 1)


def startup(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, START_KEY) as key:
        if on:
            winreg.SetValueEx(key, "FreefallDesk", 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, "FreefallDesk")
            except FileNotFoundError:
                pass


def update(d, key, value):
    """Change one setting, with all that hangs on it."""
    if d.preview:
        return
    if key == "startup":
        try:
            startup(value)
        except OSError:
            d.note("Windows did not let me change that.", "err")
            return
    if key == "drawing" and not value:
        d.overlay.clear()
    if key == "activity_log" and not value:
        d.journal.write("SET", "the log is switched off")
    d.s[key] = value
    d.save()
    if key == "called":
        called.use(value)
    d.journal.write(
        "SET", "", f"{key} = {value}" if isinstance(value, (bool, int, float)) else f"{key} = {str(value)[:40]}"
    )
    if key == "colors":
        d.theme.wear(value)
    if key == "look":
        d.theme.choose(value)
    if key in ("voice_replies", "caption_size") and d.setup:
        d.setup.wear()
    if key in ("pause", "speech", "speech_auto", "called", "ear_far", "ear_server"):
        d.listener.again()
    if key in ("private", "allow_drive", "gemini_auto_drive", "redact_typing") or key.endswith("_direct_tasks"):
        d.pending_q = None
        d.mode_changed()


def warning(key, on):
    """What has to be asked before a switch is turned by voice: (question, what the answer may name), or None."""
    if key == "voice_replies" and not on:
        return "Then I only show what I say, my questions too.", ""
    if key in ("startup", "gemini_live_start") and not on:
        return "Then somebody has to help you after a restart.", ""
    return ("I would start by myself each time you sign in to Windows.", "") if key == "startup" else None


def switch(d, key, title, detail="", default=False):
    return Switch(
        d.theme, title, detail, d.s.get(key, default), lambda on: update(d, key, on), lambda on: warning(key, on)
    )


AUTO = "Automatic"
PAID = (
    "sarvam",
    office.NAME,
)  # the ears that are paid by the second: with a key of one's own, and with the credits of the plan
RESTS = (1, 3, 10, 0)  # minutes that it listens without its name


def speak(d, code):
    """The language that the user speaks, or "auto"."""
    if code == "auto":
        return update(d, "speech_auto", True)
    now, d.s["speech_auto"] = d.listener.any_language(), False
    if now or code != tongues.code(d.s.get("speech")):
        update(d, "speech", code)


def nearest(options, value):
    return min(range(len(options)), key=lambda n: abs(options[n] - (value or 0)))


def spoken_key(key):
    return "Ctrl + Alt + " + ("Space" if key == 32 else chr(key))


class Recorder(Button):
    """The shortcut for the microphone: press it, and then the new one."""

    def __init__(self, d):
        self.d = d
        super().__init__(
            d.theme, spoken_key(d.s.get("talk_key", 32)), self.arm, detail="Change the shortcut for the microphone"
        )
        self.waits = False

    def arm(self):
        self.waits = True
        self.setFocus()
        self.rename("Press Ctrl + Alt and a letter")

    def rest(self):
        self.waits = False
        self.rename(spoken_key(self.d.s.get("talk_key", 32)))

    def keyPressEvent(self, event):
        if not self.waits:
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key_Escape:
            return self.rest()
        if (
            event.modifiers() != (Qt.ControlModifier | Qt.AltModifier)
            or not (65 <= key <= 90 or key == 32)
            or chr(key) in "FX"
        ):
            return  # the two others are taken
        if self.d.take_key(key):
            self.rest()
        else:
            self.waits = False
            self.rename("Another program uses that one")

    def focusOutEvent(self, event):
        if self.waits:
            self.rest()
        super().focusOutEvent(event)


class Settings(Sheet):
    PAGES = (
        ("General", "\ue713"),
        ("AI model", "\ue945"),
        ("Plan", "\ue8c7"),
        ("Memory", "\ue82d"),
        ("Voice", "\ue720"),
        ("Safety", "\uea18"),
        ("About", "\ue946"),
    )
    names = [name for name, _ in PAGES]

    def __init__(self, d, page=0):
        super().__init__(d, "Settings", 780, 640, side=186)
        left, right = QWidget(), QWidget()
        left.setFixedWidth(self.side)
        nav = column(left, 3, (12, 20, 12, 14))
        head = words("Settings", "head")
        head.setContentsMargins(10, 0, 0, 12)
        nav.addWidget(head)
        self.nav = QButtonGroup(self)
        for n, (name, sign) in enumerate(self.PAGES):
            one = Page(self.theme, name, sign)
            self.nav.addButton(one, n)
            nav.addWidget(one)
        nav.addStretch(1)
        self.area, self.content = scrolling()
        self.content.setContentsMargins(26, 22, 26, 22)
        column(right, 0, (0, 0, 4, 6)).addWidget(self.area)
        self.whole.addWidget(beside(left, (right, 1), gap=0))
        self.nav.idToggled.connect(lambda n, on: self.turned(n) if on else None)
        self.brain = None
        self.choosing = False  # the list of the languages is open
        self.naming = self.wording = False  # a name or a tone in their own words is being written
        self.promo, self.typed, self.shows = (
            None,
            "",
            None,
        )  # the field for a promo code, what stands in it, and what the page about the plan shows
        d.account.changed.connect(self.account_changed)
        self.nav.button(page).setChecked(True)

    @property
    def now(self):
        return max(0, self.nav.checkedId())

    def turned(self, n):
        self.choosing = self.naming = self.wording = False
        self.page(n)

    def page(self, n):
        self.brain = self.promo = None
        empty(self.content)
        head = words(self.names[n], "title")
        head.setContentsMargins(2, 0, 40, 4)
        self.content.addWidget(head)
        getattr(self, "page_" + self.names[n].split()[0].lower())(self.content.addWidget)
        self.content.addStretch(1)
        self.area.verticalScrollBar().setValue(0)

    def page_general(self, put):
        d, s, t = self.d, self.d.s, self.theme
        looks = ["system", "light", "dark"]
        names = list(colours.SETS)
        dots = QWidget()
        box = column(dots, 2)
        half = (len(names) + 1) // 2
        for some in (names[:half], names[half:]):
            box.addWidget(
                beside(*[Dot(t, name, lambda name: update(d, "colors", name)) for name in some], None, gap=10)
            )
        put(
            Group(
                t,
                Row(
                    "Look",
                    "",
                    Pick(
                        t,
                        "Look",
                        ["Like Windows", "Light", "Dark"],
                        looks.index(s.get("look", "system")),
                        lambda n: update(d, "look", looks[n]),
                    ),
                ),
                Row("Colour", "For the blossom, buttons and switches.", dots, below=True),
                Row(
                    "Size of the answers",
                    "",
                    Pick(
                        t,
                        "Size of the answers",
                        ["Small", "Medium", "Large"],
                        nearest(SIZES, s.get("caption_size", 15)),
                        lambda n: update(d, "caption_size", SIZES[n]),
                    ),
                ),
            )
        )
        if not d.preview:
            try:
                s["startup"] = starts()  # Windows decides, not what was chosen here once
            except OSError:
                pass
        put(
            Group(
                t,
                switch(d, "startup", "Open Freefall when I sign in to Windows"),
                switch(d, "gemini_live_start", "Listen as soon as Freefall opens"),
                switch(
                    d,
                    "reflexes",
                    "Quick reflexes",
                    "Games and other quick things: your AI writes a small program, and this PC runs it at once.",
                    True,
                )
                if reading.able()
                else Row(
                    "Quick reflexes",
                    "For games and other quick things. They need 105 MB more: run tools\\get_reflexes.py once.",
                ),
            )
        )

    def page_ai(self, put):
        self.brain = Brain(self.d)
        put(self.brain)

    def page_plan(self, put):
        """Credits, payments and codes. With keys of one's own there is only what was used."""
        d, s, t, account = self.d, self.d.s, self.theme, self.d.account
        known = account.known
        plan, left = known.get("plan"), known.get("left", 0)
        self.shows = account.state()
        if account.code:
            put(
                Group(
                    t,
                    Row(
                        "Waiting for your browser",
                        f"Sign in there. When it shows the code {spell(account.code)}, press “Connect this PC” there.",
                        Button(t, "Open the page again", account.open),
                        Button(t, "Give up", account.give_up, "quiet"),
                    ),
                )
            )
        elif account.connected:
            have = Row(
                account.have().capitalize(),
                "Your account has no limit."
                if known.get("unlimited")
                else f"{round(-left):,} more were used. The next credits pay them back first."
                if left < -0.5
                else f"The {plan['name']} plan {'ends' if plan.get('ends') else 'brings new ones'} on {day(plan['until'])}."
                if plan and plan.get("until")
                else "",
            )
            every = sum(one.get("credits", 0) for one in known.get("grants") or [])
            if every and not known.get("unlimited"):
                have.layout().addWidget(Gauge(t, left / every))
            self.promo = Line("For example: DIWALI50", self.typed, "Promo code")
            self.promo.textChanged.connect(lambda text: setattr(self, "typed", text))
            self.promo.returnPressed.connect(self.redeem)
            put(
                Group(
                    t,
                    have,
                    Row(
                        "Promo code",
                        "It adds credits to your account, once.",
                        (self.promo, 1),
                        Button(t, "Redeem", self.redeem),
                        below=True,
                    ),
                )
            )
        elif plans.there():
            put(
                Group(
                    t,
                    Row(
                        "Freefall plan",
                        "An account with credits for speech and AI, instead of keys of your own. New accounts begin with free credits.",
                        Button(t, "Connect my account", account.connect_pc),
                    ),
                )
            )
        elif plans.paid():
            put(
                Group(
                    t,
                    Row(
                        "Freefall plan",
                        "Not open yet: FREEFALL_OFFICE and FREEFALL_GATE are missing in the file .env.local.",
                    ),
                )
            )
        if account.connected and account.offers:
            put(words("Add credits", "head"))
            put(
                Group(
                    t,
                    *[
                        Row(
                            name,
                            f"₹{rupees:,.0f} each month for {credits:,} credits. They end with the month."
                            if kind == "plan"
                            else f"₹{rupees:,.0f}, once. They stay until you have used them.",
                            words("Your plan", "small", False)
                            if kind == "plan" and plan and plan["slug"] == slug and not plan.get("ends")
                            else Button(
                                t,
                                "Choose",
                                lambda kind=kind, slug=slug: account.buy(kind, slug),
                                detail=f"Choose {name}",
                            ),
                        )
                        for kind, slug, name, rupees, credits in account.offers
                    ],
                )
            )
        if not account.paid:
            put(
                Group(
                    t,
                    Row(
                        "You use keys of your own",
                        "There is no limit. What you use is only counted here, and your providers charge you for it.",
                    ),
                )
            )

        def much(use):
            spent = use.get("credits", 0)
            return told(use) + (
                f" · {round(spent):,} credits" if account.paid else f" · about ₹{spent * office.CREDIT:,.0f}"
            )

        put(
            Group(
                t,
                Row("Today", much(used(s, "daily"))),
                Row("This month", much(used(s))),
                Row(
                    "Most for one day",
                    f"After that I only react to “Hey {called.now()}” until midnight, so that nothing is used by mistake.",
                    Pick(
                        t,
                        "Most for one day",
                        [
                            "No limit",
                            *[
                                f"{one} credits" if account.paid else f"₹{one * office.CREDIT:.0f}"
                                for one in LIMITS[1:]
                            ],
                        ],
                        LIMITS.index(s.get("day_limit")) if s.get("day_limit") in LIMITS else 0,
                        lambda n: update(d, "day_limit", LIMITS[n]),
                    ),
                    below=True,
                ),
            )
        )
        if account.connected:
            put(
                Group(
                    t,
                    *(
                        [
                            Row(
                                f"{plan['name']} plan",
                                "You keep your credits until the end of the month that is paid.",
                                Button(t, "Cancel my plan", account.cancel, "quiet"),
                            )
                        ]
                        if plan and not plan.get("ends")
                        else []
                    ),
                    Row(
                        known.get("name") or "Your account",
                        known.get("email", ""),
                        Button(t, "Disconnect this PC", account.leave, "quiet"),
                    ),
                )
            )

    def redeem(self):
        code, self.typed = self.typed.strip(), ""
        self.promo.clear()
        if code:
            self.d.account.redeem(code)

    def account_changed(self):
        """There is something new. The page is made anew only then: somebody may be typing a code."""
        if self.names[self.now] == "Plan" and self.shows != self.d.account.state():
            writes = self.promo is not None and self.promo.hasFocus()
            self.again_here()
            if writes:
                QTimer.singleShot(0, self, lambda: self.promo and self.promo.setFocus())

    def page_memory(self, put):
        """What Freefall knows about the user: all of it can be read here, added to and taken away."""
        d, t = self.d, self.theme
        data = memory.load()
        self.new = Line("My name is …", name="Something to remember")
        self.new.returnPressed.connect(self.keep)
        put(
            words(
                "Tell Freefall your name and how you like things: here, or by voice at any time. It knows this in every task.",
                "small",
            )
        )
        put(
            Group(
                t,
                Row("Add something", "", (self.new, 1), Button(t, "Add", self.keep), below=True),
                switch(
                    d,
                    "learn",
                    "Freefall may note things by itself",
                    "What helps you the next time, such as the site you always use.",
                    True,
                ),
            )
        )
        for title, some in (("You have told it", data["facts"]), ("Noted by itself", data["learned"])):
            if some:
                put(words(title, "head"))
                put(
                    Group(
                        t,
                        *[
                            Row(
                                one,
                                "",
                                Button(t, "Forget", lambda one=one: self.drop(one), "quiet", detail=f"Forget: {one}"),
                            )
                            for one in reversed(some)
                        ],
                    )
                )
        if not data["facts"] and not data["learned"]:
            put(words("Nothing is remembered yet.", "small"))
        put(
            words(
                "It is kept in a file on this PC and goes to your AI model with your requests. Passwords, codes and bank details are never kept.",
                "small",
            )
        )
        if moves := [one for one in habits.load() if one["code"]][:12]:
            put(words("Can do by heart", "head"))
            put(
                Group(
                    t,
                    *[
                        Row(
                            one["what"][:1].upper() + one["what"][1:],
                            f"{re.sub(r' - (?:Guest - |Personal - |Profile [0-9]+ - )?[^-]*$', '', one.get('title') or '')[:60]} · {one.get('runs', 1)} time{'s' * (one.get('runs', 1) != 1)}".strip(
                                " ·"
                            ),
                            Button(
                                t,
                                "Forget",
                                lambda one=one: self.unlearn(one),
                                "quiet",
                                detail=f"Forget how to {one['what']}",
                            ),
                        )
                        for one in moves
                    ],
                )
            )
            put(
                words(
                    "Quick things that worked once begin at once the next time, without a question to your AI.", "small"
                )
            )

    def keep(self):
        text = self.new.text().strip()
        if text:
            why = memory.add("fact", text)
            if why:
                return self.d.say(why)
            QTimer.singleShot(0, self, lambda: self.page(self.now))

    def unlearn(self, one):
        habits.drop(one["place"], one["code"])
        QTimer.singleShot(0, self, lambda: self.page(self.now))  # not from inside of the button that goes away with it

    def drop(self, text):
        if memory.clear([("fact", text)]) is None:
            return self.d.say(memory.LOCKED)
        QTimer.singleShot(0, self, lambda: self.page(self.now))  # not from inside of the button that goes away with it

    def page_voice(self, put):
        d, s, t = self.d, self.d.s, self.theme
        both, now, far = indic_ear.there(), tongues.code(s.get("speech")), d.listener.far()
        name, own = tongues.LANGUAGES[now] if not d.listener.any_language() else (AUTO, AUTO)
        paid, plan = s.get("ear_server") in PAID, s.get("ear_server") == office.NAME
        put(
            Group(
                t,
                Row("Microphone on and off", "", Recorder(d)),
                Row(
                    "What I call Freefall",
                    f"Say “Hey {called.now() if called.name else 'Ada'}” to wake it up, or to make clear that you mean it. “Freefall” always works too.",
                    self.calls(),
                ),
                *([self.own_name()] if self.naming else []),
                Row(
                    "I speak",
                    "English works in every language, also in the same sentence."
                    if both or far
                    else "The speech model is not on this PC yet, 1.4 GB. Run tools\\get_languages.py once.",
                    Button(
                        t,
                        name if name == own else f"{name} · {own}",
                        self.languages,
                        detail="Change the language that I speak",
                    ),
                ),
                *(
                    [
                        Row(
                            "Who understands my voice",
                            (
                                "The service works on every PC. A minute of speech takes about 5 credits."
                                if plan
                                else "Sarvam works on every PC and costs about 30 rupees for each hour of speech."
                                if paid
                                else "This PC is faster when it has a strong graphics card. The server works on every PC."
                            )
                            + " Passwords are always understood on this PC.",
                            Pick(
                                t,
                                "Who understands my voice",
                                ["This PC", "Sarvam" if paid else "Server"],
                                int(bool(s.get("ear_far"))),
                                lambda n: update(d, "ear_far", bool(n)),
                            ),
                        )
                    ]
                    if both and s.get("ear_server")
                    else []
                ),
                *(
                    [
                        Row(
                            "Listen without my name",
                            f"After this time without a request I only react to “Hey {called.now()}”. So a television or other people cost nothing.",
                            Pick(
                                t,
                                "Listen without my name",
                                ["1 min", "3 min", "10 min", "Always"],
                                RESTS.index(s.get("rest_after", 3)) if s.get("rest_after", 3) in RESTS else 1,
                                lambda n: update(d, "rest_after", RESTS[n]),
                            ),
                        )
                    ]
                    if far
                    else []
                ),
                Row(
                    "How long I may pause",
                    "Freefall waits this long before it answers.",
                    Pick(
                        t,
                        "How long I may pause",
                        ["Short", "Normal", "Long"],
                        nearest(PAUSES, s.get("pause")),
                        lambda n: update(d, "pause", PAUSES[n]),
                    ),
                ),
                switch(
                    d,
                    "clean_sound",
                    "Leave out the sound of this PC",
                    "Music, films and voices from your speakers are taken out of what the microphone hears.",
                    True,
                ),
                switch(
                    d,
                    "head_start",
                    "Begin while I am still speaking",
                    "“Open YouTube and …”: it opens before you have finished.",
                    True,
                ),
                switch(d, "voice_replies", "Read the answers aloud", "Otherwise they are only shown."),
            )
        )
        if self.choosing:
            put(self.all_languages(now))
        put(
            Group(
                t,
                Row(
                    "Messages I send",
                    "How Freefall types your replies in WhatsApp and other chats. Tanglish is Tamil in English letters. You can always ask for another way: “tell him in English …”.",
                    self.writes("types_in", "Messages are typed in", now),
                ),
                Row(
                    "Answers to me",
                    "How Freefall writes to you. Its few fixed phrases, such as “Volume 40 percent”, stay English.",
                    self.writes("answers_in", "Answers are written in", now),
                ),
            )
        )
        put(
            Group(
                t,
                Row(
                    "Tone of the answers",
                    "How Freefall talks to you. What it does and what it writes to others stays the same.",
                    self.tones(),
                ),
                *([self.own_tone()] if self.wording else []),
            )
        )
        here = " When Freefall asks for a password or a code, and while it sleeps, this PC listens by itself."
        put(
            words(
                "Your voice stays on this PC. A speech model on your graphics card writes down what you say, and only the words go on."
                if not far
                else f"Your voice goes {'through our server ' if plan else ''}to Sarvam AI in India while you talk, encrypted. What they keep is written in their terms."
                + here
                if paid
                else "Your voice goes to the speech server while you talk, encrypted, and only the words come back. Nothing is kept there."
                + here,
                "small",
            )
        )
        if both or far and not paid:  # its license wants this where the user sees it
            put(words("Speech: Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat.", "small"))

    def again_here(self):
        """The same page anew, with what was just chosen, and at the same place."""
        at = self.area.verticalScrollBar().value()

        def show():
            self.page(self.now)
            QTimer.singleShot(0, self, lambda: self.area.verticalScrollBar().setValue(at))

        QTimer.singleShot(0, self, show)  # not from inside of what goes away with it

    def calls(self):
        """A few names that are heard well, the user's own one, and the way to another."""
        one, now = Drop(self.theme, "What I call Freefall"), called.name
        for name in dict.fromkeys(["", *called.EASY, *([now] if now else [])]):
            one.addItem(f"Hey {name}" if name else "Only Freefall", name)
        one.addItem("Another name…", None)
        one.setCurrentIndex(one.count() - 1 if self.naming else max(0, one.findData(now)))

        def choose(_=0):
            self.naming = one.currentIndex() == one.count() - 1
            if not self.naming and one.currentData() != called.name:
                update(self.d, "called", one.currentData())
            self.again_here()

        one.activated.connect(choose)
        return one

    def own_name(self):
        self.new_name = Line(
            "For example: Chitti", called.name if called.name not in called.EASY else "", "The name for Freefall"
        )
        self.new_name.returnPressed.connect(self.keep_name)
        return Row(
            "Another name",
            "One or two words with at least two syllables. Everyday words such as “okay” would wake it all the time.",
            (self.new_name, 1),
            Button(self.theme, "Keep", self.keep_name),
            below=True,
        )

    def keep_name(self):
        name = " ".join(self.new_name.text().split())
        if why := called.problem(name):
            return self.tell(why)
        self.naming = False
        update(self.d, "called", name)
        self.tell(f"Call me {name} from now on." if name else "Call me Freefall.")
        self.again_here()

    def tones(self):
        one, now = Drop(self.theme, "Tone of the answers"), str(self.d.s.get("tone") or "")
        self.wording = self.wording or now.startswith(styles.MINE)
        for key, (title, _) in styles.TONES.items():
            one.addItem(title, key)
        one.addItem("My own words…", styles.MINE)
        one.setCurrentIndex(max(0, one.findData(styles.MINE if self.wording else now)))

        def choose(_=0):
            self.wording = one.currentData() == styles.MINE
            if not self.wording:
                update(self.d, "tone", one.currentData())
            self.again_here()

        one.activated.connect(choose)
        return one

    def own_tone(self):
        now = str(self.d.s.get("tone") or "")
        self.new_tone = Line(
            "For example: call me boss, one sentence at most",
            now[len(styles.MINE) :] if now.startswith(styles.MINE) else "",
            "How Freefall should talk to you",
        )
        self.new_tone.setMaxLength(styles.LONGEST)
        self.new_tone.returnPressed.connect(self.keep_tone)
        return Row("In your own words", "", (self.new_tone, 1), Button(self.theme, "Keep", self.keep_tone), below=True)

    def keep_tone(self):
        text = " ".join(self.new_tone.text().split())
        self.wording = bool(text)
        update(self.d, "tone", styles.MINE + text if text else "")
        self.tell("Good, I talk to you like that from now on." if text else "Okay, I talk the normal way.")
        self.again_here()

    def writes(self, key, title, spoken):
        """The list of the ways to write: Tanglish, Hinglish, English."""
        one, now = Drop(self.theme, title), self.d.s.get(key) or ""
        for style, label in styles.choices(spoken):
            one.addItem(label, style)
        one.setCurrentIndex(max(0, one.findData(now)))
        one.activated.connect(lambda _=0: update(self.d, key, one.currentData()))
        return one

    def languages(self):
        """Show all of them, or put the list away again."""
        self.choosing = not self.choosing
        QTimer.singleShot(0, self, lambda: self.page(self.now))  # not from inside of the button that goes away with it

    def all_languages(self, now):
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        every = [("auto", (AUTO, "Every Indian language and English"))] if self.d.listener.paid else []
        now = "auto" if self.d.listener.any_language() else now
        for n, (code, (name, own)) in enumerate([*every, *tongues.LANGUAGES.items()]):
            one = Choice(self.theme, name, own if own != name else "Only English letters", on=code == now)
            one.setAccessibleName(f"{name}, {own}")
            one.clicked.connect(lambda _=False, code=code: self.speak(code))
            grid.addWidget(one, n // 3, n % 3)
        for n in range(3):
            grid.setColumnStretch(n, 1)
        return box

    def speak(self, code):
        speak(self.d, code)
        self.languages()

    def page_safety(self, put):
        d, s, t = self.d, self.d.s, self.theme
        put(
            Group(
                t,
                switch(
                    d,
                    "ask_first",
                    "Ask before sending, paying and deleting",
                    "Otherwise what you asked for is done at once.",
                ),
                Row(
                    "When I move the mouse",
                    "",
                    Pick(
                        t,
                        "When I move the mouse",
                        ["Freefall waits", "Freefall stops"],
                        int(s.get("takeover") == "stop"),
                        lambda n: update(d, "takeover", ["pause", "stop"][n]),
                    ),
                ),
                switch(
                    d,
                    "drawing",
                    "Let Freefall draw on my screen",
                    "“Clear the screen” takes everything away again.",
                    True,
                ),
            )
        )
        put(Group(t, *[Row(title, "", words(keys, "small", False)) for title, keys in SHORTCUTS]))
        put(
            Group(
                t,
                switch(
                    d,
                    "activity_log",
                    "Keep a log of what Freefall does",
                    "What you said, what the AI answered and what came of it. It helps to find mistakes.",
                    True,
                ),
                Row(
                    "The log",
                    "It stays on this PC. Passwords, codes, sound and pictures are never in it.",
                    Button(t, "Open folder", self.show_log),
                    Button(t, "Delete the log", self.clear_log, "quiet"),
                ),
            )
        )
        put(words("What leaves this PC", "head"))
        put(
            words(
                plans.what_goes(s, s.get("cloud_provider") or "local")
                + " Letters, codes and passwords that you read out are typed on this PC and sent to nobody.",
                "small",
            )
        )

    def show_log(self):
        from .journal import FOLDER

        FOLDER.mkdir(parents=True, exist_ok=True)
        os.startfile(str(FOLDER))

    def clear_log(self):
        self.d.journal.clear()
        self.d.say("The log is deleted.")

    def page_about(self, put):
        t = self.theme
        put(
            Group(
                t,
                Row(
                    "What can I say?", "The whole list on your screen, for a minute.", Button(t, "Show", self.show_list)
                ),
                Row("Welcome", "Go through the first steps again.", Button(t, "Start again", self.again)),
                Row(
                    "Something is wrong?",
                    "The last messages of Freefall, without anything private.",
                    Button(t, "Copy", self.copy, detail="Copy the diagnostics"),
                ),
                Row("Quit Freefall", "", Button(t, "Quit", self.quit)),
            )
        )
        put(words("Freefall for Windows · Xenode Labs", "small"))

    # ---- what the buttons do
    def show_list(self):
        from .setup import LIST

        self.d.handsfree.panel.present(LIST, True)

    def again(self):
        self.accept()
        QTimer.singleShot(0, self.d, self.d.setup.begin)

    def copy(self):
        d = self.d
        QApplication.clipboard().setText(
            "\n".join(
                [
                    f"Freefall for Windows · Python {sys.version.split()[0]} · {plans.chosen(d.s)} · {d.s.get('cloud_provider')} · {plans.model(d.s, d.s.get('cloud_provider'))}",
                    *d.logs,
                ]
            )
        )
        self.tell("Copied.")

    def quit(self):
        self.d.question(
            "When I am closed I cannot hear you, and somebody has to start me again. Shall I really close?",
            lambda yes: self.d.quit() if yes else None,
        )

    def closeEvent(self, event):
        super().closeEvent(event)

    def done(self, result):
        try:
            self.d.account.changed.disconnect(self.account_changed)
        except (RuntimeError, TypeError):
            pass  # it was closed already
        if self.brain:
            self.brain.give_up()
        super().done(result)
        self.d.sheet_closed(self)

    # ---- by voice
    def main(self):
        return self.brain.use if self.brain and self.brain.use and self.brain.use.isVisibleTo(self) else None

    def intro(self):
        return f"My settings. The pages are: {', '.join(self.names)}. Say the name of a page, “read it”, or “close”."

    def introduce(self):
        if self.d.s.get("voice_replies"):
            super().introduce()

    def read(self):
        switches = [f"{w.title}: {'on' if w.isChecked() else 'off'}." for w in self.shown(Switch)]
        rest = [name for name, _, w in self.choices() if getattr(w, "kind", "") not in ("switch", "page")]
        return f"{self.names[self.now]}. " + " ".join(switches) + (" Buttons: " + ", ".join(rest) + "." if rest else "")

    def turn(self, step):
        n = self.now + step
        if 0 <= n < len(self.names):
            self.nav.button(n).setChecked(True)
        return True

    def answer(self, text):
        from ffdrive.mind import bare

        key = bare(text)
        if self.brain and self.brain.said(key):
            return True
        page = next(
            (
                n
                for n, name in enumerate(self.names)
                if re.fullmatch(rf"(?:(?:open|show|go to|the) )*{name.lower()}(?: (?:page|settings))?", key)
            ),
            None,
        )
        if page is not None:
            self.nav.button(page).setChecked(True)
            return True
        return super().answer(text)


assert Press  # the kinds of things that Voiced finds here
