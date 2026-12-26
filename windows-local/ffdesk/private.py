"""Signing in by voice: the conversation about logins, new passwords and codes.

While something secret is said, `on` is true: the phrases come to `take` and are shown, kept and planned nowhere. The
filling itself is done by the task process (ffdrive/vault.py). It gets the number of the login, not what is in it.

One rule for everything said here: a new sentence cuts off the one before, so what belongs together is said together.
"""

import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QTimer

from ffdrive import spelling, spoken, uia, vault, winutil as wu
from ffdrive.cloud import withheld
from ffdrive.mind import AGAIN, GO, HOLD, STOP, agreed, bare, refused

from . import plan as planning
from .own import HELP, REPEAT, SLEEP
from .watch import record

LABEL = "sign in"  # all that the plan, the panel and the model learn about a step
DOCUMENTS = Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
LOST = "Other programs on this PC could read it. It is lost when somebody else resets your Windows password, so make a copy with “export my logins”."
SPELL = "Spell it in groups of four, with words like Alpha for A. Say capital for big letters, and done at the end."
WORKING = {"login", "code", "make", "change"}  # these work in a window

HERE = r"(?: here| (?:on|for|to) this (?:page|site|website))?"
REQUESTS = [
    (kind, re.compile(pattern))
    for kind, pattern in (
        ("login", rf"(?:log|sign) me in(?: again)?{HERE}"),
        (
            "message",
            r"(?:take|get|read|use) the (?:\w+ )?code (?:from|in|out of) (?:this|the|that) (?:message|mail|email|text|text message)",
        ),
        ("code", r"(?:read in|enter|fill in|take) (?:the|my|a) (?:\w+ )?code|i have (?:the|a) code"),
        (
            "windows",
            r"(?:save|store|remember|keep) (?:my |the |a )?(?:(?:windows|pc|computer) (?:password|pin|login)|pin|(?:\w+ )?card(?: number)?)",
        ),
        ("save", rf"(?:save|add|store|remember) (?:a|my|this|the|another)(?: new)? (?:login|log in|password){HERE}"),
        (
            "make",
            rf"(?:make|create|generate)(?: me)? (?:a|another)(?: new| strong| safe)* (?:account )?password{HERE}(?: with (?P<size>\w+(?: \w+)?) (?:characters|letters))?",
        ),
        ("change", rf"(?:change|update) (?:my|the) password{HERE}"),
        ("also", r"also use (?:it|(?:my|this) login) here|use (?:it|(?:my|this) login) here too"),
        ("unexport", r"delete (?:the|my) export(?:ed file)?"),
        ("export", r"export (?:all )?(?:my |the )?(?:logins?|passwords?)"),
        ("lock", r"lock (?:my|the) (?:logins?|passwords?)"),
        ("passphrase", r"(?:set|make|add|create|change) (?:a |my |the )?(?:new )?passphrase"),
        ("totp", r"(?:add|save) (?:an|my|the) authenticator(?: (?:key|secret|code))?"),
        ("delete", r"(?:delete|remove|forget) (?:my|the) (?:login|password)(?: here| for .+)?"),
    )
]

NUMBERS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(2, 10)))
NOBODY = re.compile(r"(?:there (?:is|s)|theres|i have|it has)? ?(?:none|nothing|no user ?name)|skip(?: it)?")
COMMAND = re.compile(
    r"(.*?)\W*\b(done|i'?m done|that'?s it|finished|(?:delete|remove) the last group|start over|start again|how many|(?:the |say the )?last two)\W*",
    re.I | re.S,
)


def request(text):
    """(what, for which place or how long) when a whole phrase asks for something about logins, else None."""
    key = re.sub(r"^(?:can you|could you|would you|will you|i want to) ", "", bare(text))
    for kind, pattern in REQUESTS:
        if found := pattern.fullmatch(key):
            if kind == "make":
                return kind, numbers(found["size"] or "")
            name = re.search(r"\bfor\s+(.+?)[\s.!?]*$", text, re.I) if kind == "delete" else None
            if name and not name[1].lower().startswith("this "):
                return kind, re.sub(r"\s*\bdash\b\s*", "-", re.sub(r"\s*(?:\bdot\b|\.)\s*", ".", name[1].lower()))
            return kind, ""
    return None


def numbers(text):
    """ "forty-eight, thirteen" as "48, 13"."""
    text = re.sub(
        rf"\b({'|'.join(TENS)})(?:[\s-]+({'|'.join(NUMBERS[1:10])}))?\b",
        lambda m: f"{TENS[m[1].lower()]}{NUMBERS.index(m[2].lower()) if m[2] else 0}",
        text,
        flags=re.I,
    )
    return re.sub(rf"\b({'|'.join(NUMBERS[:20])})\b", lambda m: str(NUMBERS.index(m[1].lower())), text, flags=re.I)


def code(heard):
    """The digits of a code that was read out, or "" when anything else was in it."""
    text = re.sub(r"^\W*(?:(?:the|my|it|its|it's|code|is)\b\W*)+", "", heard, flags=re.I)
    found, unknown = spelling.characters(numbers(re.sub(r"\b(?:oh|o)\b", "0", text, flags=re.I)))
    return found if found.isdigit() and not unknown else ""


def code_in(text):
    """(code, who sent it) in the text of a message, or None. Only digits right next to the word."""
    found = re.search(
        r"\b(?:code|pin|password)\b[^.!?\d]{0,60}(\d{3}[ -]?\d{3})\b|\b(\d{3}[ -]?\d{3})\b[^.!?\d]{0,40}\bcode\b",
        text,
        re.I,
    )
    sender = re.search(r"^\W*From\s*:\s*(.{1,60})", text, re.M | re.I)
    return (re.sub(r"\D", "", found[1] or found[2]), " ".join(sender[1].split()) if sender else "") if found else None


def count(n):
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def many(n, thing):
    return f"{count(n).capitalize()} {thing}{'s' * (n != 1)}"


def spoken_place(place):
    """How a place is said: “example dot com”, or the name of the program."""
    if "://" not in place:
        return Path(place).stem
    host, _, port = place.split("//")[1].removeprefix("www.").partition(":")
    return host.replace(".", " dot ").replace("-", " dash ") + (f" port {port}" if port else "")


def user_name(heard):
    """What somebody says for a user name or an address, as it is written."""
    text = heard.strip().rstrip(".,!?")
    spelled, unknown = spelling.characters(text)
    if spelled and not unknown and len(text.split()) > 1:
        return spelled
    for word, sign in (("at", "@"), ("dot", "."), ("underscore", "_"), ("dash|hyphen|minus", "-"), ("plus", "+")):
        text = re.sub(rf"\s+(?:{word})\s+", sign, text, flags=re.I)
    return re.sub(r"\s+", "", text).lower()


def spoken_user(user, letters):
    """`letters`: one by one, after it was misheard once."""
    name, _, host = user.partition("@")
    name = (" ".join(name) if letters else name).replace(".", " dot ").replace("_", " underscore ")
    return " ".join((name + (" at " + host.replace(".", " dot ").replace("-", " dash ") if host else "")).split())


def spoken_character(char):
    if name := spelling.NATO.get(char.lower()):
        return "capital " * char.isupper() + name.split()[0]
    return (
        NUMBERS[int(char)]
        if char in "0123456789"
        else next((name for name, sign in spelling.SYMBOLS.items() if sign == char), char)
    )


def card(text):
    """A number that could be on a bank card (the check of its last digit)."""
    if not re.fullmatch(r"\d{13,19}", text):
        return False
    return sum(sum(divmod(int(d) * (1 + n % 2), 10)) for n, d in enumerate(reversed(text))) % 10 == 0


def alike(one, other):
    """Two places that a person may take for the same."""
    a, b = (vault.domain(place) or place.split("//")[-1] for place in (one, other))
    return b.split(".")[0] in a or SequenceMatcher(None, a, b).ratio() > 0.8


GOES_ON = 45  # seconds in which more characters belong to the ones before
SHOW = re.compile(
    r"(?:show|read) (?:it|that|me|me that)(?: (?:to me|back|again|what you (?:heard|wrote)))?|what did you (?:hear|write|type|understand)|show me what you (?:heard|wrote|typed)"
)
SHORTER = re.compile(
    r"(?:delete|remove|take (?:away|back|off)|erase|undo) (?:the )?last(?: (one|two|three|four|\d))?(?: (?:letters?|digits?|numbers?|characters?|ones?))?|(?:one|a) (?:letter|digit|character) back"
)
ANEW = re.compile(
    r"(?:start|begin) (?:over|again|anew)|(?:thats|that is|that was|it was) (?:wrong|not right)|(?:clear|delete|erase) (?:it|that|all of it|everything)|say it again from the (?:start|beginning)|wrong"
)


class Private:
    def __init__(self, desk):
        self.d = desk
        self.piece, self.fresh, self.wrote = (
            None,
            0.0,
            0,
        )  # what was read out last (spoken.Told), when, and which attempt that is
        self.for_task = False  # the task had asked for it, and goes on afterwards
        self.begun = "", 0.0  # “My password is …”, and then a breath
        self.queue = []  # “my user name is … and my password is …”: what comes after the first
        self.turn = 0  # what comes back for an earlier conversation is dropped
        self.key, self.salt = b"", b""  # of the passphrase, until the screen is locked
        self.last = self.exported = None  # what was asked for, and the file that was written
        self.mail = "", 0.0  # a code from a message, and when
        self.clock = QTimer(desk, interval=1000, timeout=self.wait)
        self.forget()

    def forget(self):
        """Everything that belongs to one conversation."""
        self.turn += 1
        self.on = self.talk = False  # secret words may come; a conversation is going on
        self.hidden = True  # they are a secret. A user name is none
        self.stage = None  # who gets the next phrase. None: it is working
        self.since, self.reminded, self.prompt, self.lead = time.monotonic(), False, "", ""
        self.logins, self.login, self.seen, self.place, self.win = [], None, {}, "", None
        self.user, self.silent, self.letters, self.local = "", False, False, True
        self.groups, self.first, self.tries = [], "", 0
        self.size, self.sets = 20, vault.SETS
        self.finish = self.named = None
        self.after = self.sent  # what happens once a form was sent

    # ---- what the desk calls
    def hear(self, text):
        """One of the ears: whole phrases that ask for something about logins."""
        if self.piece and time.monotonic() - self.fresh < GOES_ON and self.about_it(bare(text)):
            return True
        steps = self.d.plan.steps
        want = self.last if bare(text) in AGAIN and self.last and steps and steps[-1].kind == "login" else request(text)
        if want:
            self.begin(*want)
        return bool(want)

    def stop(self):
        self.begun, self.queue, self.for_task = ("", 0.0), [], False
        self.end()

    def about_to(self):
        """Whether the next words are a password or a code: they have said “My password is …” and took a breath."""
        return bool(self.begun[0]) and time.monotonic() - self.begun[1] < 25

    def end(self, said=""):
        self.forget()
        if said:
            self.say(said)

    def begin(self, kind, place=""):
        self.end()
        self.last, self.talk = (kind, place), True
        plan = self.d.plan
        if (plan.active or plan.todo or plan.thinking) and not plan.hold:
            plan.pause("The task waits. Say “continue” when I should go on.")  # it must not work on a half-filled page
        self.clock.start()
        if kind in WORKING and self.d.mode() != "drive":
            return self.end("I only answer questions now. Say “drive mode” first.")
        self.careful(getattr(self, "do_" + kind), place)

    def take(self, text):
        """One phrase while something secret is said."""
        key = bare(text)
        self.d.listener.voice.hush()
        if key in STOP:
            return self.d.plan.hear(text, True)  # “emergency stop” is more than a stop
        if key in SLEEP:
            self.end()
            return self.d.listener.sleep()
        if not self.stage:
            return
        self.since, self.reminded = time.monotonic(), False
        if key in REPEAT or key in HELP or key in HOLD:  # none of them is a user name. It has all the time they need
            return self.say(("Take your time. " if key in HOLD else "") + self.prompt)
        stage, self.stage = self.stage, None
        self.careful(stage, text)

    def wait(self):
        """Once a second: silence, and the lock screen."""
        now = time.monotonic()
        if wu.input_desktop().lower() != "default":
            self.key = b""
            return self.end()
        if self.mail[0] and now - self.mail[1] > 600:
            self.mail = "", 0.0
        if self.piece and now - self.fresh > GOES_ON + 15:
            self.piece = None  # it is forgotten as soon as nothing more can belong to it
        if self.on and self.stage:
            ear = self.d.listener
            if ear.voice.busy or ear.talking:
                self.since = now
            elif now - self.since > 60:
                self.end("I heard nothing more, so I stopped and forgot it.")
            elif now - self.since > 10 and self.stage == self.spell and not self.reminded:
                self.reminded = True
                self.say("Still spelling. Say done or cancel.")
        elif not (self.talk or self.key or self.mail[0] or self.piece):
            self.clock.stop()

    # ---- what is read out without any conversation: letters, digits, “my password is …”, “the code is …”
    def spoken(self, text, last=""):
        """True when it was taken care of here. It goes into the field that it is for, on this PC. Neither the model nor a log gets it."""
        d, plan, now = self.d, self.d.plan, time.monotonic()
        question = str(d.pending_q[1]) if d.pending_q else plan.asked or ""
        asked = spoken.wants(question)
        if spoken.begins(text) and (asked or not question):
            self.begun, plan.heard = (text.strip(" .,…-"), now), (0.0, "")
            plan.tell("Go on.")
            return True
        begun, self.begun = self.begun, ("", 0.0)
        if (
            begun[0]
            and now - begun[1] < 25
            and not refused(bare(text))
            and bare(text) not in GO | HOLD | STOP
            and not re.search(r"\bfree ?fall\b", text, re.I)
        ):
            whole = f"{begun[0]} {text}"
            if spoken.begins(begun[0]) not in spoken.DIGITS or re.search(r"\d", spoken.told(whole).text):
                text, last = whole, ""  # whatever they say now is the password, also when it sounds like a request
        goes_on = bool(self.piece) and now - self.fresh < GOES_ON
        looks = len(text) < 4000 and (
            bool(withheld(text, last))
            or spoken.secret(text)
            or spoken.read_out(text)
            and (
                goes_on
                or len(re.findall(r"\w+", text)) > 1
                and not re.fullmatch(r"\W*[aeio]+\W+[aeio]+\W*", text, re.I)
            )
        )
        given = (
            spoken.answer(text, asked, question, getattr(getattr(d, "listener", None), "letters", ""))
            if asked and not refused(bare(text)) and bare(text) not in GO | HOLD | STOP
            else None
        )
        if not looks and given is None:
            return False
        found, *self.queue = spoken.parts(text)
        if given and (
            not looks or not found.plain or not found.text or found.what not in (asked, "user")
        ):  # “Please say your password.” - “Tiger 77”
            found, *self.queue = given
            if not found.text:  # it was the answer, and nobody can type it. It is not given to the AI either
                name = {
                    "password": "the password",
                    "pin": "the PIN",
                    "card": "the card number",
                    "cvv": "the card code",
                }.get(asked, "the code")
                plan.heard = 0.0, ""
                plan.tell(
                    f"I did not get {name}. Please say it once more, "
                    + ("in digits" if asked in spoken.DIGITS else "letter by letter, in English")
                    + ". It stays on this PC."
                )
                return True
        elif asked and found.plain and not found.what:
            found = found._replace(what=asked)
        if question and not asked and found.plain and not found.what:
            return False  # “Which name shall I look for?” - “K, X, B, T”: that is an answer for the one who asked
        if not found.plain or not found.text:
            if not re.search(
                r"\b(?:pass ?(?:word|code|phrase)|pin|otp|cv[vc]|(?:security|verification) code|card number)\b",
                text,
                re.I,
            ):
                return False  # “search for K, X, B, T”: somebody has to do something with these letters
            d.question(
                "There is a password or a code in that, and the AI needs it for what you want. It would go to the provider of the model. Shall I?",
                lambda yes: plan.understand(text) if yes else plan.tell("Okay, it stayed here."),
            )
            return True
        if d.mode() != "drive":
            plan.tell("I only answer questions now. Say “drive mode” first.")
            return True
        if goes_on and not found.what and not found.place:
            found = self.piece._replace(text=self.piece.text + found.text)  # they went on after a breath
        self.for_task = bool(asked) or self.for_task and goes_on
        plan.heard = 0.0, ""  # not even here is it kept
        self.write(found)
        return True

    def about_it(self, key):
        """A few words about what was just read out."""
        if SHOW.fullmatch(key):
            self.d.handsfree.panel.present(" ".join(self.piece.text), True)
        elif cut := SHORTER.fullmatch(key):
            n = {"two": 2, "three": 3, "four": 4}.get(cut[1] or "", int(cut[1]) if (cut[1] or "").isdigit() else 1)
            self.write(self.piece._replace(text=self.piece.text[:-n]))
        elif ANEW.fullmatch(key):
            self.piece, self.fresh = self.piece._replace(text=""), time.monotonic()
            self.d.plan.tell("Okay. Please say it again from the start.")
        else:
            return False
        return True

    def write(self, found, sure=False, blind=False):
        plan = self.d.plan
        self.piece, self.fresh = found, time.monotonic()
        self.wrote += 1
        turn = self.wrote
        self.clock.start()
        order = dict(what=found.what, place=found.place, text=found.text, sure=sure, blind=blind)
        if plan.seeing():  # the AI is at work there. Its own hands do it between two steps, and then it goes on
            self.d.send(dict(cmd="secret", **order))
        else:
            plan.local(
                "secret",
                "write what you read out",
                lambda outcome: turn == self.wrote and self.written(outcome),
                **order,
            )

    def show_it(self, text):
        """On the panel only. Aloud it is no more than that it was done, and nothing of it is kept for “say that again”."""
        d, plan = self.d, self.d.plan
        plan.told, plan.spoke, d.result = " ", time.monotonic(), ("Freefall", "Written.")
        d.handsfree.panel.present(text, True)
        if d.listener.active and d.s.get("voice_replies"):
            d.listener.voice.say("Written.", 60)
        d.render()

    def written(self, outcome):
        """What became of it. A password shows as dots, letters and codes as they are: nobody else sees this panel in a picture."""
        d, plan, found = self.d, self.d.plan, self.piece
        if not found:
            return
        seen, name = outcome.get("seen"), str(outcome.get("name") or "")
        if outcome.get("status") == "done":
            sealed = seen == "sealed" or found.what in ("password", "pin", "cvv")
            shown = "•" * len(found.text) + f"  {len(found.text)} characters" if sealed else " ".join(found.text)
            into = f" into “{name}”" if name else ""
            self.show_it(f"Written{into}: {shown}")
            if self.queue:
                return self.write(self.queue.pop(0))
            if found.then and not self.for_task and not plan.seeing():
                self.piece = found._replace(then="")
                return plan.understand(
                    f"{found.then[:1].upper() + found.then[1:]}. I have said {dict(password='my password', pin='my PIN', code='the code').get(found.what, 'what goes there')} already: it is written{into} on this PC, and you do not see what it is."
                )
            if self.for_task and not plan.seeing():
                self.for_task = False
                (plan.reply if d.pending_q else plan.understand)(
                    f"I have said it. It is written{into} on this PC, and you do not see what it is. Go on."
                )
            return
        if seen != "careful":
            self.queue = []
        if seen == "more":
            return plan.tell(f"{outcome.get('have')} of {outcome.get('want')}. Go on.")
        if seen == "many":
            self.piece = found._replace(text="")
            return plan.tell(
                f"There are {outcome.get('want')} boxes here, and I heard {outcome.get('have')} characters. Please say it once more."
            )
        if seen == "careful":
            return d.question(
                f"{outcome.get('summary')}. Shall I write it there all the same?",
                lambda yes: self.write(found, sure=True) if yes else plan.tell("Okay, I wrote nothing."),
            )
        if seen in ("none", "length", "closed"):
            return d.question(
                "I see no field for that here. Shall I write it where the cursor is?",
                lambda yes: (
                    self.write(found, blind=True)
                    if yes
                    else plan.tell("Okay. Click into the field, and then say it again.")
                ),
            )
        plan.tell(str(outcome.get("summary") or "That did not work."))

    # ---- how a conversation goes on: `listen`, `ask`, `job`, `step` or `end`
    def say(self, text):
        text, self.lead = self.lead + text, ""
        self.d.say(text, 500)

    def aloud(self, text, shown):
        """Said, but not shown. Where nothing is spoken it is the other way round."""
        ear = self.d.listener
        if self.d.s.get("quiet") or not self.d.s.get("voice_replies"):
            return self.d.handsfree.panel.present(text, True)
        self.d.handsfree.panel.present(shown, True)
        ear.voice.say(text, 500)
        ear.voice.last = shown  # “say that again”

    def listen(self, stage, prompt, secret=True, aloud=""):
        """The next phrase is for `stage`, and for nobody else."""
        self.on, self.hidden, self.stage, self.prompt, self.since = True, secret, stage, prompt, time.monotonic()
        self.aloud(aloud, prompt) if aloud else self.say(prompt)

    def ask(self, question, then, otherwise=None, act=""):
        """A question that a clear yes answers. Anything else that is said meanwhile goes the usual way."""
        self.on, self.stage, turn = False, None, self.turn
        question, self.lead = self.lead + question, ""

        def answer(good):
            if turn == self.turn:
                self.careful(then if good else otherwise or (lambda: self.end("Okay.")))

        self.d.question(question, answer, act)

    def job(self, work, then):
        """Something that may take a moment: `then(result, error)`."""
        self.stage, turn = None, self.turn
        self.d.plan.job(work, lambda result, error: turn == self.turn and self.careful(then, result, error))

    def step(self, what, then, **more):
        """One thing in the window in front, done by the task process."""
        self.stage, turn, plan = None, self.turn, self.d.plan
        self.on = self.on and what != "submit"
        paused = plan.hold

        def over(outcome):
            if paused and plan.todo:
                plan.hold = paused
            for step in plan.steps:
                if step.kind == "login":
                    step.order = None
            if turn == self.turn:
                self.careful(then, outcome)

        which = dict(id=self.login.id) if self.login else dict(id="", place=self.place)
        plan.local("login", LABEL, over, what=what, key=self.key.hex(), **which, **more)

    def careful(self, run, *values):
        """A mistake in here must neither leave somebody waiting nor tell what it was about."""
        try:
            run(*values)
        except Exception as problem:
            record(problem)
            self.end("Something went wrong, so I stopped. Nothing more will be filled in.")

    # ---- the file, and the page
    def open(self, then, afresh=False):
        """Read the logins, after the passphrase if there is one."""
        if afresh:
            self.key = b""
        key = self.key

        def work():
            salt = vault.locked(vault.PATH)
            return salt, None if salt and not key else vault.load(vault.PATH, key)

        def over(result, error):
            if error:
                return self.end("I can't open the file with your logins. I left it as it is.")
            self.salt, logins = result
            if logins is None:
                return self.listen(lambda text: self.unlock(text, then), "Say your passphrase.")
            self.logins = logins
            then()

        self.job(work, over)

    def unlock(self, text, then):
        salt = self.salt

        def work():
            key = vault.stretch(self.plain(text), salt)
            return key, vault.load(vault.PATH, key)

        def over(result, error):
            self.tries += bool(error)
            if error and self.tries >= 3:
                return self.end("That wasn't it. I'll stop here. Say “log me in” to try again.")
            if error:
                return self.listen(lambda text: self.unlock(text, then), "That wasn't it. Say it again, or say cancel.")
            (self.key, self.logins), self.on, self.lead = result, False, "Open. "
            then()

        self.job(work, over)

    @staticmethod
    def plain(text):
        return " ".join(re.sub(r"[^\w]+", " ", text.casefold()).split())

    def store(self):
        try:
            vault.save(vault.PATH, self.logins, self.key, self.salt or vault.OPEN)
        except OSError:
            self.end("I could not save it. Is the disk full?")
            return False
        return True

    def look(self, then):
        """What the window in front is, and what it wants."""
        win = planning.front_window(self.d.plan.own())
        if not win or wu.protected_reason(win):
            return self.end("I must not work in this window.")

        def over(seen, error):
            if error:
                return self.end("I can't read this page. Please try again.")
            if not seen["place"]:
                return self.end(seen["why"])
            self.win, self.seen, self.place = win, seen, seen["place"]
            then()

        self.job(lambda: vault.look(win), over)

    def pick(self, found, then):
        """One login of several. They are called what the person called them, never by their user names."""
        if len(found) == 1:
            self.login = found[0]
            return then()
        names = [one.name or f"number {count(n)}" for n, one in enumerate(found, 1)]
        listed = ", ".join(f'"{name}"' for name in names[:-1]) + f' and "{names[-1]}"'
        question = f"You have {count(len(found))} logins here: {listed}. Which one?"

        def chosen(text):
            hits = [one for one, name in zip(found, names) if re.search(rf"\b{re.escape(name)}\b", bare(text))]
            if len(hits) != 1:
                return self.listen(chosen, question, secret=False)
            self.login, self.on = hits[0], False
            then()

        self.listen(chosen, question, secret=False)

    def unknown(self):
        """Nothing is saved for this page. A login for one that looks like it is the moment to warn."""
        here, owner = spoken_place(self.place), vault.domain(self.place)
        for one in self.logins:
            there = f"This page is {here}. Your login is for {spoken_place(one.place)}. "
            if owner and vault.domain(one.place) == owner:
                return self.end(there + "If you're sure it's the same service, say “also use it here”.")
        for one in self.logins:
            if "://" in one.place and alike(self.place, one.place):
                return self.end(
                    f"This page is {here}. Your login is for {spoken_place(one.place)}. I won't fill it in here."
                )
        self.end(f"I have no login for {here}. Say “save a login”, or “make a new password”.")

    # ---- signing in
    def do_login(self, _):
        def found():
            hits = vault.find(self.logins, self.place)
            if hits:
                return self.pick(hits, self.sign)
            if self.seen["filled"]:  # the browser knows it
                self.say(f"Signing in to {spoken_place(self.place)}.")
                return self.go("submit")
            self.unknown()

        self.open(lambda: self.look(found))

    def sign(self):
        seen, login = self.seen, self.login
        if not (seen["passwords"] or seen["code"] or seen["user"]):
            return self.end("I don't see a sign-in form here. Open the sign-in page first.")
        if seen["code"] and not seen["passwords"]:
            return self.wants_code()
        if not seen["passwords"] and not login.user:
            return self.end("This page wants a user name, and I have none for it.")
        self.say(f"Signing in to {spoken_place(self.place)}.")
        self.go(*["user"] * bool(seen["user"] and login.user), *["password"] * bool(seen["passwords"]), "submit")

    def go(self, what, *rest, **more):
        """One step after the other, as long as they work."""

        def over(outcome):
            if outcome.get("status") != "done":
                if outcome.get("seen") == "button" and outcome.get("names"):
                    return self.which_button(outcome["names"])
                return self.end(outcome.get("summary") or "That did not work.")
            if what == "submit":
                return self.came(outcome)
            self.go(*rest)

        self.step(what, over, **more)

    def came(self, outcome):
        """A form was sent, and this is what the page showed then."""
        if outcome.get("seen") == "code":
            self.seen = dict(self.seen, digits=outcome.get("digits", 0))
        self.after(outcome)

    def which_button(self, names):
        question = f"I filled it in. Which button should I press? {', '.join(names[:-1])}{', or ' * (len(names) > 1)}{names[-1]}."

        def chosen(text):
            hits = sorted((name for name in names if bare(name) and bare(name) in bare(text)), key=len)
            if not hits:
                return self.listen(chosen, question, secret=False)
            self.go("submit", text=hits[-1])

        self.listen(chosen, question, secret=False)

    def sent(self, outcome):
        """What came of it."""
        seen, login = outcome.get("seen"), self.login
        if seen == "in":
            hold, asked = self.d.plan.hold, self.d.pending_q
            if asked and "“continue”" not in asked[1]:
                more = f" And my question from before: {asked[1]}"
            else:
                more = " Say “continue” when I should go on." * bool(hold or asked)
            self.end("You're signed in, as far as I can see." + more)
        elif seen == "code":
            self.wants_code()
        elif seen == "password" and login:
            self.go("password", "submit")
        elif seen == "elsewhere":
            self.place = outcome.get("at") or self.place
            self.unknown()
        elif login and login.old:
            self.ask(
                "It may not have accepted it. I still have the password from before, and can try that one. Shall I?",
                self.older,
            )
        else:
            self.end("It may not have accepted it. Please have a look.")

    def older(self):
        """Neither of the two is thrown away here: nobody has said yet which one is right."""
        self.login.password, self.login.old = self.login.old, self.login.password
        if self.store():
            self.look(self.sign)

    # ---- codes
    def do_code(self, _):
        def ready(result, error):
            self.logins = result or []
            self.look(found)

        def found():
            hits = vault.find(self.logins, self.place)
            self.login = hits[0] if len(hits) == 1 else None
            if not self.seen["code"]:
                return self.end("I don't see a field for a code here. You can click into it and dictate the code.")
            self.wants_code()

        key = self.key
        self.job(lambda: vault.load(vault.PATH, key), ready)  # without a passphrase the code is simply read out

    def wants_code(self):
        text, self.mail = self.mail[0], ("", 0.0)
        if text or self.login and self.login.totp:
            return self.fill_code(text)
        self.listen(self.read_code, "It wants a code. Read it to me, in pairs.")

    def read_code(self, text, before=""):
        """Where nothing tells how many digits a code has, six are usual, and the same again counts."""
        found, known = code(text), self.seen.get("digits")
        if len(found) == (known or 6) or found and found == before and not known:
            return self.fill_code(found)
        size = count(known or 6)
        self.listen(
            lambda text: self.read_code(text, found),
            f"I heard {many(len(found), 'digit').lower()}. It should be {size}. Again, in pairs please."
            if found
            else f"I didn't get that. Read me the {size} digits, in pairs please.",
        )

    def fill_code(self, text):
        size = len(text) or 6  # an authenticator shows six

        def over(outcome):
            if outcome.get("status") != "done":
                return self.end(
                    (outcome.get("summary") or "That did not work.")
                    + " You can click into the field and dictate the code." * (outcome.get("seen") != "size")
                )
            self.say(f"{many(size, 'digit')}. Filled in.")
            if outcome.get("seen"):  # the page has sent it by itself
                return self.came(outcome)
            self.go("submit", had="code")

        self.step("code", over, **(dict(text=text) if text else {}))

    def do_message(self, _):
        win = planning.front_window(self.d.plan.own())
        if not win or wu.protected_reason(win):
            return self.end("I must not work in this window.")

        def over(text, error):
            found = code_in(text or "")
            if not found:
                return self.end("I see no code here. Open the message with the code first.")

            def keep():
                self.mail = found[0], time.monotonic()
                self.end("Okay. Go to the sign-in page and say “read in the code”.")

            sender = f'from "{found[1]}". Is that who you expect?' if found[1] else "but I can't see who sent it."
            self.ask(f"A six digit code, {sender} I can keep it for the sign-in page. Shall I?", keep)

        self.job(lambda: uia.text(win), over)

    # ---- saving a login that the person has
    def do_save(self, _):
        def ready():
            self.named = self.spell_password
            self.listen(
                self.hear_user,
                f"For {spoken_place(self.place)}. Nothing you say now leaves this PC or is shown. What's the user name? You can say it or spell it.",
            )

        self.open(lambda: self.look(ready))

    def hear_user(self, text):
        key = bare(text)
        if re.match(r"(?:dont|do not) (?:read|say|repeat)\b", key):
            self.silent = True
            return self.listen(self.hear_user, "Okay. What's the user name?", self.local)
        self.user = "" if NOBODY.fullmatch(key) else user_name(text)
        if self.silent or not self.user:
            return self.named()
        self.listen(
            self.check_user,
            "Is the user name right?",
            self.local,
            f"{spoken_user(self.user, self.letters)}. I'll take it like that. Shall I?",
        )

    def check_user(self, text):
        if agreed(bare(text)):
            return self.named()
        self.letters = True
        rest = re.sub(r"^\W*(?:no|nope|wrong)\b\W*", "", text, flags=re.I)
        if refused(bare(text)) and not re.search(r"\w@\w", rest):
            return self.listen(self.hear_user, "Say it again, or spell it.", self.local)
        self.hear_user(rest)

    def spell_password(self):
        self.finish = self.save_password
        self.listen(self.spell, f"Now the password. {SPELL} People near you can hear it.")

    def spell(self, text):
        """A group of characters, a word like “done”, or both in one breath."""
        found = COMMAND.fullmatch(text)
        group, word = (found[1], bare(found[2])) if found else (text, "")
        reply = ""
        if group.strip():
            characters, unknown = spelling.characters(group)
            if unknown or not characters:
                return self.listen(self.spell, "I didn't get all of that. Please say the whole group again.")
            self.groups.append(characters)
            reply = f"{count(len(characters)).capitalize()}."
        if word in ("start over", "start again"):
            self.groups, reply = [], "Okay, from the beginning."
        elif word.endswith("last group"):
            del self.groups[-1:]
        size = len("".join(self.groups))
        so_far = f"{count(size).capitalize()} so far." if size else "Nothing yet. Go on, or say cancel."
        if word.endswith("last two") and size:
            return self.listen(self.last_two, "Is anyone listening in?")
        if word.endswith(("last group", "how many", "last two")):
            reply = so_far
        elif word and "start" not in word:
            if size:
                return self.finish("".join(self.groups))
            reply = so_far
        elif len(self.groups) > 1:
            reply += " " + so_far
        self.listen(self.spell, reply)

    def last_two(self, text):
        key = bare(text)
        if agreed(key):
            return self.listen(self.spell, "Then I don't say them. Go on, or say done.")
        if not refused(key):
            return self.listen(self.last_two, "Is anyone listening in?")
        self.listen(
            self.spell, "Go on, or say done.", aloud=", ".join(map(spoken_character, "".join(self.groups)[-2:])) + "."
        )

    def save_password(self, text):
        if card(text):
            return self.end("That looks like a card number. I don't keep those.")
        self.lead = many(len(text), "character") + ". Saved. "
        self.on = False
        fresh = self.entry()
        self.login.password, self.login.old, self.login.changed = text, "", time.time()
        if not self.store():
            return
        if fresh and len(vault.find(self.logins, self.place)) > 1:
            return self.listen(
                self.name_it, "You have more than one login here. What shall I call this one?", secret=False
            )
        self.saved()

    def entry(self):
        """The login for this place and user, a new one if need be. True when it is new."""
        self.login = next(
            (one for one in vault.find(self.logins, self.place) if one.user.casefold() == self.user.casefold()), None
        )
        if self.login:
            return False
        self.login = vault.Login(self.place, user=self.user)
        self.logins.append(self.login)
        return True

    def name_it(self, text):
        name, others = bare(text), [one for one in vault.find(self.logins, self.place) if one is not self.login]
        one = next((one for one in others if not one.name), self.login) if self.login.name else self.login
        if not name or len(name.split()) > 3 or any(name == other.name for other in (*others, self.login)):
            return self.listen(self.name_it, "Please say another short name, like home or work.", secret=False)
        one.name = name
        if not self.store():
            return
        if any(not other.name for other in others):
            return self.listen(self.name_it, "And what shall I call the other one?", secret=False)
        self.saved()

    def saved(self):
        note = LOST + " " if len(self.logins) == 1 else ""
        if self.seen["passwords"] or self.seen["user"]:
            return self.ask(note + "I can sign in with it now. Shall I?", lambda: self.look(self.sign))
        self.end((note or "Say “log me in” on the sign-in page.").strip())

    def do_windows(self, _):
        self.end("I never keep a Windows password, a PIN or a card number.")

    def do_also(self, _):
        def ready():
            owner = vault.domain(self.place)
            if vault.find(self.logins, self.place):
                return self.end("I already have a login for this page. Say “log me in”.")
            same = [one for one in self.logins if owner and vault.domain(one.place) == owner]
            if not same:
                return self.end("This page belongs to somebody else, so I don't use your login here.")
            for one in same:
                one.also.append(self.place)
            if self.store():
                self.end(
                    f"Okay. Your login for {spoken_place(same[0].place)} is for {spoken_place(self.place)} too. Say “log me in”."
                )

        self.open(lambda: self.look(ready))

    # ---- a new password that nobody says
    def do_make(self, size):
        def ready():
            if not self.seen["passwords"]:
                return self.end("I don't see a field for a password here. Open the page for the new account first.")
            self.ask(
                f"I'll make one for {spoken_place(self.place)}, save it, and fill it in twice. Shall I?", self.whose
            )

        if size:
            if not size.isdigit() or not 8 <= int(size) <= 64:
                return self.end("Please ask for eight to sixty-four characters.")
            self.size, self.sets = int(size), vault.SETS[:3]
        self.open(lambda: self.look(ready))

    def whose(self):
        win = self.win

        def over(user, error):
            self.user = user or ""
            if self.user:
                return self.create()
            self.named, self.local = self.create, False
            self.listen(self.hear_user, "What's the user name? You can say it or spell it.", secret=False)

        self.job(lambda: vault.typed(win), over)

    def create(self):
        """On the disk first, then on the page: whatever goes wrong later, the person can still get in."""
        self.on, self.after = False, self.created
        if not self.entry():
            self.login.old = self.login.old or self.login.password
        self.renew()

    def renew(self):
        self.login.password, self.login.changed = vault.make(self.size, self.sets), time.time()
        if self.store():
            self.step("new", self.filled)

    def filled(self, outcome):
        changing = self.after == self.changed
        if outcome.get("status") == "done":
            return self.step("old", self.ready) if changing else self.ready(outcome)
        if outcome.get("seen") == "length" and self.sets is vault.SETS:
            self.sets = vault.SETS[:3]
            return self.ask(
                "The page doesn't take it. I can try letters and digits only. Shall I?", self.renew, self.give_up
            )
        if outcome.get("seen") == "length":
            return self.give_up(
                "The page doesn't take it. Say “make a password with twelve characters”, or another number."
            )
        self.give_up("I could not fill it in. " + (outcome.get("summary") or ""))

    def give_up(self, why="Okay."):
        if self.after == self.changed:
            self.login.password, self.login.old = self.login.old, ""
            if self.store():
                self.end(f"{why} The old one still counts.")
        else:
            self.end(f"The password is saved. {why}")

    def ready(self, outcome):
        if outcome.get("status") != "done":
            return self.give_up("I could not fill in the old one. " + (outcome.get("summary") or ""))
        names = self.seen["buttons"]
        if len(names) == 1:
            return self.ask(
                f"Saved and filled in. I can press “{names[0]}” now. Shall I?",
                lambda: self.go("submit", text=names[0]),
                self.by_hand,
            )
        self.by_hand("Saved and filled in.")

    def by_hand(self, said="Okay."):
        said += " Please press the button of the page yourself."
        if self.after == self.changed:
            return self.listen(self.accepted, said + " Then tell me: did the page accept it?", secret=False)
        self.end(said)

    def created(self, outcome):
        seen = outcome.get("seen")
        if seen == "code":
            self.after = self.sent
            return self.wants_code()
        self.end(
            "The page still shows the form. Please have a look. The password is saved."
            if seen == "still"
            else "Done, as far as I can see. The password is saved."
        )

    def do_change(self, _):
        def ready():
            hits = vault.find(self.logins, self.place)
            if not hits:
                return self.unknown()
            if not self.seen["passwords"]:
                return self.end("I don't see a field for a password here. Open the page where you change it first.")
            self.pick(
                hits,
                lambda: self.ask(
                    "I'll fill in the old one and a new one. I keep the old one until you tell me that the new one works. Shall I?",
                    change,
                ),
            )

        def change():
            self.after, self.login.old = self.changed, self.login.password
            self.renew()

        self.open(lambda: self.look(ready))

    def changed(self, outcome):
        if outcome.get("seen") == "code":
            return self.wants_code()
        self.listen(self.accepted, "Did the page accept it?", secret=False)

    def accepted(self, text):
        if agreed(bare(text)):
            self.login.old = ""
            return self.store() and self.end("Good. The old one is deleted.")
        if refused(bare(text)):
            self.login.password, self.login.old = self.login.old, ""
            return self.store() and self.end("Okay. The old one counts again.")
        self.listen(self.accepted, "Did the page accept it? Or say cancel, and I keep both.", secret=False)

    # ---- care
    def do_delete(self, name):
        def ready(found=None):
            found = vault.find(self.logins, self.place) if found is None else found
            if not found:
                return self.end(
                    f"I have no login for {name.replace('.', ' dot ').replace('-', ' dash ') if name else spoken_place(self.place)}."
                )
            self.pick(
                found,
                lambda: self.ask(
                    f"This deletes the saved login for {spoken_place(self.login.place)}. It can't be undone. Say “delete it”. Shall I?",
                    delete,
                    act="delete",
                ),
            )

        def delete():
            self.logins.remove(self.login)
            if self.store():
                self.end("Deleted.")

        def called(one):
            host = one.place.split("//")[-1] if "://" in one.place else Path(one.place).stem.lower()
            return (
                host == name or host.endswith("." + name) or name in (one.name, vault.domain(one.place).split(".")[0])
            )

        self.open(lambda: ready([one for one in self.logins if called(one)]) if name else self.look(ready), afresh=True)

    def do_export(self, _):
        def ready():
            size = len(self.logins)
            if not size:
                return self.end("You have no saved logins.")
            cloud = " This folder is copied to OneDrive, too." * any(
                part.lower().startswith("onedrive") for part in DOCUMENTS.parts
            )
            self.ask(
                f"This writes {'your saved password' if size == 1 else f'all {count(size)} passwords'} into a file that anyone on this PC can read.{cloud} Say “export them”. Shall I?",
                write,
                act="export",
            )

        def write():
            for n in range(1, 100):
                path = DOCUMENTS / (f"logins {n}.csv" if n > 1 else "logins.csv")
                try:
                    with open(path, "x", encoding="utf-8", newline="") as file:  # never over a file of the person
                        file.write(vault.export(self.logins))
                    break
                except FileExistsError:
                    continue
                except OSError:
                    return self.end("I could not write the file.")
            self.exported = path
            keys = " The keys of authenticators are not in it." * any(one.totp for one in self.logins)
            self.end(f"The file is in Documents, called {path.stem}.{keys} Import it, then say “delete the export”.")

        self.open(ready, afresh=True)

    def do_unexport(self, _):
        if not self.exported or not self.exported.exists():
            return self.end("I don't know of an export. Look in Documents for a file called logins.")
        try:
            self.exported.unlink()
        except OSError:
            return self.end("I could not delete it. Is the file still open somewhere?")
        self.exported = None
        self.end("The export is deleted.")

    def do_lock(self, _):
        self.key = b""
        self.end(
            "Locked."
            if vault.locked(vault.PATH)
            else "Your logins have no passphrase yet. Say “set a passphrase” to add one."
        )

    def do_passphrase(self, _):
        self.open(
            lambda: self.listen(
                self.first_time, "Say at least six words that nobody would guess. People near you can hear them."
            )
        )

    def first_time(self, text):
        self.first = self.plain(text)
        if len(self.first.split()) < 6:
            return self.listen(self.first_time, "Please take at least six words.")
        self.listen(self.second_time, "Say it once more.")

    def second_time(self, text):
        first, self.first = self.first, ""
        if self.plain(text) != first:
            return self.listen(
                self.first_time, "That was not the same. Say the whole passphrase again, from the beginning."
            )
        salt = os.urandom(16)

        def over(key, error):
            before, self.key, self.salt = (self.key, self.salt), key or b"", salt
            if error or not self.store():
                self.key, self.salt = before
                return self.end("I could not save it. Nothing has changed.")
            self.end(
                "Saved. I ask for it after a start, after the lock screen, and when you say “lock my logins”. Without it nobody can open your logins, and I can't either."
            )

        self.job(lambda: vault.stretch(first, salt), over)

    def do_totp(self, _):
        def ready():
            hits = vault.find(self.logins, self.place)
            self.pick(hits, begin) if hits else self.unknown()

        def begin():
            self.finish = self.save_key
            self.listen(self.spell, f"With the password and this key in one place there is one safeguard less. {SPELL}")

        self.open(lambda: self.look(ready))

    def save_key(self, text):
        try:
            good = len(text) >= 16 and vault.code(text, 0)
        except ValueError:
            good = False
        if not good:
            return self.end(
                "That is not the key of an authenticator. The page shows it as a text next to the picture with the squares."
            )
        self.login.totp = text
        if self.store():
            self.end("Saved. When this page wants a code, I fill it in.")
