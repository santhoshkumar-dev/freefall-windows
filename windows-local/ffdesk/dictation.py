"""Writing by voice: “type …”, dictation, and correcting or spelling words that already stand there.

The words go to the task process as the order of a local step (see `Plan.local`), where ffdrive/dictate.py writes them. Its
label says only “dictation” or “editing”: no text reaches the plan's history or a model.
"""

import re
import time
from difflib import get_close_matches
from types import SimpleNamespace

from PySide6.QtCore import QTimer

from ffdrive import spelling, tongues
from ffdrive.dictate import written
from ffdrive.mind import FOLLOW, GO, NUMBERS, after_opening, bare
from .own import NAME, SLEEP

LABEL, EDIT = "Dictation", "Editing"
OPEN = 60  # seconds that a question of this file stands
START = re.compile(
    r"\W*(?:please )?(?:(?:start|begin) (?:the )?(?:dictation|dictating)|take (?:a )?dictation|dictation (?:mode|on))\b[\s,.:!]*(.*)",
    re.I | re.S,
)
INTO = re.compile(
    r"\W*(?:please |can you |could you )?(?:write|take|put) (?:this|the following)(?: down)?(?: (?:into|in|to|on|onto) (?P<place>(?:my|the|this) [\w ]{2,40}?))?(?: please)?[\s.:,!]*",
    re.I,
)
END = re.compile(
    r"\W*(.*?)[\s,]*\b(?:please )?(?:(?:stop|end|finish|quit) (?:the )?(?:dictation|dictating)|dictation off)\W*",
    re.I | re.S,
)
GONE = re.compile(r".*[,.!?…]\s+scratch that\W*", re.I | re.S)  # said in the same breath: it is not written at all
TYPE = re.compile(
    r"\W*(?:(?:please|can you|could you|and|then|now|ok|okay)\W+)*type(?: out)?[\s,.:]+(\S.*)", re.I | re.S
)
# A text that somebody has to make up, a place to go to, or more than typing: that is a task.
TASK = re.compile(
    r"(?:a|an|the|my|some|another)\s+(?:\w+\s+){0,3}?(?:e?mail|message|letter|note|reply|answer|poem|story|text|list|summary|report|paragraph|comment|"
    r"post|review|essay|password|passphrase|pin|code)\b|(?:in|into|me|up)\b|(?:it|that|this|something)\W*$|"
    r".*\b(?:and|then) (?:press|hit|click|send|open|save|go|search|submit)\b|.*\bin(?:to)? (?:the|this) (?:\w+ ){0,3}(?:field|box|bar)\W*$",
    re.I | re.S,
)
PLACES = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "won": 1, "to": 2, "too": 2, "for": 4}
LEAVE = {"no", "nope", "none", "neither", "none of them", "none of these", "leave it", "nothing", "dont", "no thanks"}
SPELL = {"spell it", "spell that", "let me spell it", "let me spell that", "ill spell it", "i will spell it", "spell"}
HOW = "Say it like this: capital mike, alpha, romeo, seven."


# A phrase that begins like this may become a command. It is not written before that is clear.
COMMANDS = {
    "stop",
    "end",
    "finish",
    "quit",
    "select",
    "correct",
    "replace",
    "delete",
    "undo",
    "redo",
    "scratch",
    "spell",
    "dictation",
    "start",
    "begin",
    "take",
}
ENDS = re.compile(
    r"[\s,.;]*\b(?:please )?(?:stop|end|finish|quit)(?: the)?(?: dicta\w*)?\W*$|[\s,.;]*\bscratch(?: that)?\W*$", re.I
)
ARTICLES = {"a", "an", "the", "my", "some", "another"}
POINTS = {
    "what",
    "whatever",
    "everything",
    "every",
    "all",
    "exactly",
    "as",
    "while",
    "when",
    "it",
    "that",
    "this",
    "something",
    "down",
    "out",
    "here",
    "there",
}


def undecided(words):
    """Whether “type …” may still turn into a task, such as “type a letter to my landlord”, or into “type what I am saying”."""
    if TASK.match(words) or FOLLOW.match("type " + words):
        return True
    known = bare(words).split()[:-1]  # the last word may be only half of one
    return len(known) < (5 if known[:1] and known[0] in ARTICLES | POINTS else 1)


def said(words):
    """The ear likes to put what follows on “type” into quotation marks. Nobody has said these."""
    words = words.strip()
    if words[:1] not in ('"', "“") or re.search(r"[\"“”]", words[1:].rstrip(' ."”')):
        return words
    return re.sub(r"[\"”](\W*)$", r"\1", words[1:]).strip()


def vocabulary():
    """The part of Freefall that keeps the user's own words, when it is there."""
    try:
        from ffdrive import memory

        return memory if hasattr(memory, "words") else None
    except ImportError:
        return None


def spelled(text):
    """The characters, when somebody spells here. "" for ordinary words: it takes one word of the spelling alphabet, or single letters."""
    chars, unknown = spelling.characters(text)
    words = re.findall(r"[^\W\d_]+", text.casefold())
    clear = any(word in spelling.WORDS for word in words) or len(words) > 1 and all(len(word) == 1 for word in words)
    return chars if clear and not unknown else ""


def wish(text, key):
    """The change that a phrase asks for, or None: (act, words, other words, which)."""
    if key in ("scratch that", "scratch it", "delete the last phrase", "take that back"):
        return "scratch", "", "", None
    if (
        fixed := {
            "delete that": "delete",
            "correct that": "correct",
            "undo": "undo",
            "undo that": "undo",
            "redo": "redo",
            "redo that": "redo",
            "select all": "all",
            "select everything": "all",
        }.get(key)
        or key in SPELL
        and "spell"
    ):
        return fixed, "", "", None
    line = re.sub(r"^\W*(?:please\W+)?", "", text).strip(" .!?,")
    if re.search(r"[.!?]\s", line):
        return None  # several sentences are no command
    # “Correct Meyer” is sometimes heard as “Correct, Meyer.” But “Correct, that is it” agrees with something.
    line = re.sub(
        r"^(select|correct), (?!(?:yes|yeah|no|that|this|it|go|do|please|thanks?|and|but|so|now|you|i|we|he|she|they|send|continue|carry|next|exactly|right|okay|ok|both|all|none|cancel|stop|delete|remove|open|close|save|add|put|write|type|make|click|press|the|a|my)\b)(\S+(?: \S+)?)$",
        r"\1 \2",
        line,
        flags=re.I,
    )
    if m := re.fullmatch(r"replace (?:(all|every|the first|the last) )?(.+?) (?:with|by) (.+)", line, re.I):
        which = (m[1] or "").lower().split(" ")[-1]
        words, act, other = m[2], "replace", m[3]
        which = {"all": "all", "every": "all"}.get(which, which or None)
    elif m := re.fullmatch(r"select from (.+?) (?:to|until|till) (.+)", line, re.I):
        words, act, other, which = m[1], "range", m[2], None
    elif m := re.fullmatch(r"(select|correct|delete the words?) (.+)", line, re.I):
        words, act, other, which = m[2], m[1].lower().split(" ")[0], "", None
    else:
        return None
    if max(len(words.split()), len(other.split())) > (12 if act == "replace" else 4 if act == "correct" else 6):
        return None  # a sentence that only begins like a command
    return act, words.strip("\"“”' ,"), other.strip('"“” ,'), which


class Dictation:
    title = LABEL  # the pill says so while it is on

    def __init__(self, desk):
        self.d = desk
        self.on = False
        self.waiting = []  # what comes after the running step
        self.step = None  # the running step
        self.last = []  # how to know the phrases again that were written, the newest at the end
        self.question, self.asked = None, 0.0  # what the next phrase answers, and since when
        self.picked = self.back = False  # words are selected; writing goes on at the end after that
        self.word, self.spelled = "", 0.0  # a word that was spelled, and when, as long as more letters may come
        self.flow = None  # the phrase that is being written while it is said
        self.unsure = False  # the user knows that this field cannot be checked

    # ---- hearing
    def hear(self, text):
        if self.heard(text):
            return True
        self.picked = self.back = False  # something else happens now
        return False

    def heard(self, text):
        d, called = self.d, NAME.match(text)
        if called:
            text = text[called.end() :].strip()  # with the name it is a command, also while dictating
        if (order := tongues.plain(text)) != text and (
            not self.on or called or END.fullmatch(order) or START.fullmatch(order) or wish(order, bare(order))
        ):
            text = order  # the English command. What is only written down stays as it was said
        on, key = self.on and not called, bare(text)
        if d.plan.hold and self.step and self.step.state == "todo":
            self.step.state, self.step = (
                "skipped",
                None,
            )  # somebody used the keyboard meanwhile. Nothing is written twice
            begun, self.flow = self.flow, None
            d.plan.hold = d.plan.hold if d.plan.todo else ""
            if key in GO and not d.plan.hold:
                d.say("Go on." if self.on else "Please say it once more.")
                return self.next()
            if begun:
                return True  # a part of this phrase stands there already
        if self.flow and self.flow.lost:
            lost, opened, self.flow = self.flow.lost, self.flow.opened, None
            if lost.get("status") == "done":
                return True  # it stands there already
            if lost.get("reason") not in ("no_field", "secret"):
                self.not_written(lost)
                return True
            if opened:
                return False  # there is no page to write on: somebody has to look at it
        if not text or key in GO and d.plan.hold:
            return False
        if begin := START.fullmatch(text):
            return self.start(begin[1])
        if not self.on and d.plan.enabled() and not d.pending_q:
            rest = after_opening(text)
            follow, typed = FOLLOW.fullmatch(rest or text), TYPE.fullmatch(rest)
            if rest and (follow or typed and not TASK.match(typed[1])):
                d.plan.begin(text, True)  # it is open already, or is opened now
                if not d.plan.opening and follow:
                    d.plan.see(
                        text[: len(text) - len(rest)]
                        .rstrip(" ,.;")
                        .removesuffix("then")
                        .rstrip()
                        .removesuffix("and")
                        .rstrip(" ,.;")
                    )  # nothing that is known by name: the model finds it, and writing begins after that
                if d.plan.opening and typed and not follow:
                    return self.write(said(typed[1]), "typed", text)
            if follow:
                return self.start(follow[1] or "", opened=bool(rest and d.plan.opening))
        if (
            not self.on
            and (into := INTO.fullmatch(text))
            and re.match(r"\W*(?:\w+ ){0,3}write|.*\bdown\b", text, re.I)
            and d.plan.enabled()
        ):
            return self.start("", into["place"] or "")
        if d.pending_q or on and d.plan.asked:
            return False  # a task waits for this answer
        if not d.plan.enabled():
            self.stop()
            return False
        if (end := END.fullmatch(text)) and (on or not end[1]):
            return self.finish(end[1])
        if self.on and key in SLEEP:
            self.stop()
            return False
        if self.answered(text, key):
            return True
        if self.spelled and time.monotonic() - self.spelled < 15 and (chars := spelled(text)):
            self.word += chars  # a long word is spelled with pauses
            return self.write(chars, "glue")
        if on and GONE.fullmatch(text):
            return True
        agrees = (
            not on and re.match(r"correct,", text, re.I) and (d.plan.busy or d.plan.asked)
        )  # with a task or a question, not with a word in the text
        if not agrees and (ask := wish(text, key)):
            act, words, *_ = ask
            if on or words or act == "scratch" or self.recent() and act not in ("undo", "redo", "all"):
                return self.change(*ask, phrase="" if on or act == "scratch" else text)
        if (m := re.fullmatch(r"\W*spell (.+)", text, re.I | re.S)) and (chars := spelled(m[1])):
            return self.write_spelled(chars)
        if not self.on and (m := TYPE.fullmatch(text)) and not TASK.match(m[1]):
            return self.write(said(m[1]), "typed")
        return self.write(text) if on else False

    def recent(self):
        """There is something of ours that “that” can mean."""
        return self.picked or bool(self.last) and time.monotonic() - self.last[-1]["at"] < 120

    # ---- while it is being said
    def partial(self, text, paused=False):
        """The first words of a phrase are there, and more will come. What is to be written appears already."""
        d, flow = self.d, self.flow
        if flow and not flow.lost and flow.step and flow.step.state not in ("todo", "active"):
            flow = self.flow = None
        if flow and (flow.ended or flow.lost) or not (got := self.typing(text)):
            return
        words, how, opened = got
        if not flow:
            if (
                not d.s.get("head_start", True)
                or self.step
                or self.waiting
                or not d.plan.enabled()
                or d.plan.busy
                or d.task
                or d.confirmation
                or d.own.question
                or d.private
                and (d.private.on or d.private.about_to())
            ):
                return
            flow = self.flow = SimpleNamespace(opened=opened, ended=False, lost=None, step=None, said="")
            end, self.back = self.back, False
            self.order(
                "dictate",
                self.flowed,
                self.dried,
                text=[],
                how=how,
                live=True,
                look=how == "typed" and not opened,
                opened=opened,
                end=end,
            )
            flow.step = self.step
        if self.flow is flow and not flow.lost:
            d.send(dict(cmd="reply", id="words", text=words, paused=paused))

    def typing(self, text):
        """(the words to write, how, whether into what was opened just now), or None: this is something else, or not clear yet."""
        plan = self.d.plan
        if (
            self.question
            or self.picked
            or self.spelled
            and time.monotonic() - self.spelled < 15
            or NAME.match(text)
            or plan.hold
            or plan.asked
            or plan.more
            or self.d.pending_q
        ):
            return None
        order = tongues.plain(text)
        if self.on:
            if order != text:
                return None  # a short phrase in another language that may be a command
            key = bare(text)
            if key.split()[:1] and key.split()[0] in COMMANDS and len(key.split()) < 6 or wish(text, key):
                return None
            return (words, "heard", False) if (words := ENDS.sub("", text)).strip() else None
        rest = after_opening(text) if plan.opening else ""
        found = TYPE.fullmatch(tongues.plain(rest) if rest else order)
        return (said(found[1]), "typed", bool(rest)) if found and not undecided(said(found[1])) else None

    def close(self, text):
        """The phrase is over: now exactly this is to stand there. "": nothing of it."""
        self.flow.ended = True
        self.d.send(dict(cmd="reply", id="words", text=text, final=True))
        return True

    def settle(self):
        """The phrase is over, and it was no text after all: what was begun is taken back."""
        if self.flow and self.flow.lost:
            self.flow = None
        elif self.flow and not self.flow.ended:
            self.close("")

    def flowed(self, outcome):
        if self.flow and not self.flow.ended:
            self.flow.lost = outcome  # the last words come later
        else:
            self.flow = None
        if not outcome.get("empty"):
            self.wrote(outcome)

    def dried(self, outcome):
        flow = self.flow
        if flow and not flow.ended:
            flow.lost = outcome
            return
        self.flow = None
        self.unopened(outcome, flow.said if flow else "")

    def unopened(self, outcome, said):
        """`said`: the whole sentence, when something was opened for it. Without a page to write on, somebody has to look at the screen."""
        if said and outcome.get("reason") == "no_field":
            QTimer.singleShot(0, lambda: self.d.plan.see(said))
        else:
            self.not_written(outcome)

    # ---- the mode
    def start(self, words, place="", opened=False):
        d = self.d
        if not d.plan.enabled():
            d.say("I can only write in drive mode. Say “drive mode” first.")
            return True
        if self.paused():
            return True
        if not self.on:
            self.on, self.question, self.unsure, d.plan.asked = True, None, False, ""
            d.reach.hide()  # else “two” would be a click
            self.waiting.append(
                lambda: self.order(
                    "dictate",
                    self.ready,
                    self.not_written,
                    text=[],
                    **(dict(place=place) if place else dict(opened=True) if opened else {}),
                )
            )
            if d.plan.busy and not self.step:
                d.say("I will write as soon as the other task is done.")
            self.show()
            self.next()
        return self.write(words) if words.strip() and self.on else True

    def ready(self, outcome):
        ear = self.d.listener
        if not self.waiting and not ear.talking and not ear.writing:
            self.d.say("I write down what you say now. Say “stop dictation” when you are done.")

    def finish(self, words=""):
        if words.strip():
            self.write(words)
        self.on, self.question = False, None
        self.show()
        self.d.say("Dictation is off.")
        self.offer_later(3)
        return True

    def stop(self):
        """“Stop”, or something went wrong: what was not written yet is dropped."""
        was, self.on, self.question, self.step, self.word, self.spelled = self.on, False, None, None, "", 0.0
        self.flow = None
        self.waiting.clear()
        if was:
            self.show()

    def show(self):
        ear = self.d.listener
        if ear.active and not ear.asleep:
            ear.status(self.title if self.on else "Listening")

    def paused(self):
        """A paused task would go on after the next step, and nobody has asked for that."""
        if self.d.plan.hold or self.d.pending_q:
            self.d.say("A task is paused. Say “continue” or “stop” first.")
            return True

    # ---- one step after the other
    def order(self, kind, then, lost, **order):
        """One step for the task process, then `then(outcome)`, or `lost(outcome)` when it did not work."""
        plan = self.d.plan
        while plan.before and plan.before[-1][0] in (LABEL, EDIT):
            plan.before.pop()  # the plan's short memory is for the user's requests

        def over(outcome):
            self.step = None
            (then if outcome.get("status") == "done" else lost)(outcome)
            self.next()

        plan.local(kind, LABEL if kind == "dictate" else EDIT, over, first=False, **order)
        step = next((s for s in plan.steps if s.then is over), None)
        if step and step.state in ("todo", "active"):
            self.step = step

    def next(self):
        if self.waiting and not (self.step and self.step.state in ("todo", "active")):
            self.waiting.pop(0)()
        return True

    def write(self, text, how="heard", opened=""):
        """Write it now, or together with what waits already. `opened`: the whole sentence, when it goes into what it has opened itself."""
        if self.flow and not self.flow.ended and how in ("heard", "typed"):
            self.flow.said, self.spelled = opened, 0.0
            return self.close(text)
        if not self.waiting and self.paused():
            return True
        if how in ("heard", "typed"):
            self.spelled = 0.0
        if how == "heard" and self.waiting and hasattr(self.waiting[-1], "texts"):
            self.waiting[-1].texts.append(text)
            return True

        def go():
            picked, end = self.picked, self.back and not self.picked and how != "glue"
            self.picked, self.back = False, self.back and not end
            self.order(
                "dictate",
                self.wrote,
                lambda outcome: self.unopened(outcome, opened),
                text=texts,
                how=how,
                look=how == "typed" and not opened,
                like=picked,
                end=end,
                **(dict(opened=True) if opened else {}),
            )

        texts = [text]
        if how == "heard":
            go.texts = texts
        self.waiting.append(go)
        return self.next()

    def write_spelled(self, chars):
        self.word, self.spelled = chars, time.monotonic()
        return self.write(chars, "spelled")

    def wrote(self, outcome):
        self.last = (
            [*self.last[-19:], dict(n=outcome["n"], sum=outcome["sum"], at=time.monotonic())]
            if outcome.get("sum")
            else []
        )
        if self.spelled:
            self.spelled = time.monotonic()
            self.word = self.word[:1].upper() + self.word[1:] if outcome.get("big") else self.word
            if not self.on:
                self.offer_later(8)

    def not_written(self, outcome):
        on, known = self.on, self.unsure
        if outcome.get("status") == "unverified":
            self.unsure, self.last = True, []
            if on and known:
                return  # it was said once
        elif outcome.get("reason") != "one_line":
            self.stop()  # what is said now would go nowhere
        self.d.say(
            str(outcome.get("summary") or "That did not work.") + (" Dictation is off." if on and not self.on else "")
        )

    def change(self, act, words, other, which, phrase=""):
        """Change words in the text. `phrase`: said without dictation, so it means something else when the text does not have these words."""
        if self.waiting or not self.paused():
            self.waiting.append(
                lambda: self.edit(act, words, written(other, typed=True) if act == "replace" else other, which, phrase)
            )
        return self.next()

    def edit(self, act, words, other, which=None, phrase=""):
        mark = {name: self.last[-1][name] for name in ("n", "sum")} if self.last else {}
        if act == "scratch" and not mark:
            self.d.say("There is nothing of mine to take back.")
            return self.next()
        if self.picked and not words and act in ("correct", "spell"):
            self.changed({}, act, words)
            return self.next()
        order = dict(correct="select" if words else "phrase", spell="word").get(act, act)
        self.order(
            "edit",
            lambda outcome: self.changed(outcome, act, words),
            lambda outcome: self.not_changed(outcome, act, words, other, phrase),
            act=order,
            a=words,
            b=other,
            which=which,
            **mark,
        )

    def changed(self, outcome, act, words):
        d = self.d
        if act in ("select", "range", "correct", "spell"):
            self.picked, self.back = True, self.back or bool(outcome.get("end"))
        else:
            self.picked = False
        if self.last and (act in ("scratch", "undo") or act == "correct" and not words):
            self.last.pop()
        if act == "correct" and words:
            self.other_spellings(words)
        elif act == "correct":
            self.ask(
                "again",
                None,
                "Say it again, or say “spell it”." if self.on else "Say “type” and the right words, or say “spell it”.",
            )
        elif act == "spell":
            self.ask("spell", None, f"Spell it now. {HOW}")
        elif act not in ("undo", "redo"):
            d.say(
                {"select": "Selected.", "range": "Selected.", "all": "Selected.", "replace": "Replaced."}.get(
                    act, "Removed."
                )
                + (
                    " It was a similar word. Say “undo that” if you meant another."
                    if outcome.get("alike") and act != "select"
                    else ""
                )
            )

    def not_changed(self, outcome, act, words, other, phrase):
        d, reason, on = self.d, outcome.get("reason"), self.on
        self.picked = False
        if reason == "many":
            self.ask(
                "place",
                (act, words, other, outcome["count"]),
                f"I found it {outcome['count']} times. "
                + ("First, last or all?" if act in ("replace", "delete") else "First or last?"),
            )
        elif phrase and reason in ("none", "no_field", "unreadable", "moved"):
            QTimer.singleShot(0, lambda: d.plan.hear(phrase, True))  # something else on the screen is meant
        elif reason == "none" and words:
            d.say(f"I can't find “{words}”.")
        else:
            if reason in ("secret", "no_field"):
                self.stop()
            d.say(
                str(outcome.get("summary") or "That did not work.")
                + (" Dictation is off." if on and not self.on else "")
            )

    # ---- questions, and what the next phrase answers
    def ask(self, kind, about, text):
        self.question, self.asked = (kind, about), time.monotonic()
        self.d.say(text, 400)

    def other_spellings(self, word):
        kept = vocabulary()
        known = {
            str(w).casefold(): str(w) for w in (kept.words() if kept else ()) if str(w).casefold() != word.casefold()
        }
        found = [known[low] for low in get_close_matches(word.casefold(), known, 4, 0.5)]
        self.ask(
            "word",
            found,
            " ".join(f"{n}: {other}." for n, other in enumerate(found, 1))
            + (" Say the number, say it again, or spell it." if self.on else " Say the number, or spell it.")
            if found
            else "Say it again, or say “spell it”."
            if self.on
            else f"Spell it now. {HOW}",
        )

    def answered(self, text, key):
        """Whether this phrase was the answer to a question of ours."""
        if not self.question or time.monotonic() - self.asked > OPEN:
            self.question = None
            return False
        kind, about = self.question
        if key in LEAVE:
            self.question, self.picked = None, False
            self.d.say("Okay, I left it.")
            return True
        word = re.sub(r"^(?:(?:take|use|the|number) )+|(?<=\w) (?:one|ones|of them|please)$", "", key)
        n = PLACES.get(word) or NUMBERS.get(word) or (int(word) if word.isdecimal() else 0)
        if kind == "place":
            act, words, other, count = about
            which = (
                "last"
                if word == "last"
                else "all"
                if word in ("all", "both", "every") and act in ("replace", "delete")
                else n
                if 0 < n <= count
                else None
            )
            self.question = None
            if which is None:
                return False
            self.waiting.append(lambda: self.edit(act, words, other, which))
            return self.next()
        if key in SPELL:
            self.ask("spell", None, f"Spell it now. {HOW}")
            return True
        if kind == "word" and 0 < n <= len(about):
            self.question = None
            self.spelled = 0.0
            return self.write(about[n - 1], "spelled")
        chars, unknown = spelling.characters(text)
        if len(spelled(text)) > 1 or kind == "spell" and chars and not unknown:
            self.question = None
            return self.write_spelled(chars)
        if kind == "spell" and any(part in spelling.WORDS for part in key.split()):
            self.ask(kind, about, f"I did not get all of it. Please spell it once more. {HOW}")
            return True
        self.question = None
        return False  # words again are written over the selection, everything else is a new request

    # ---- words worth keeping
    def offer_later(self, seconds):
        """Not while more letters may come."""
        QTimer.singleShot(
            seconds * 1000,
            lambda: None if self.on or time.monotonic() - self.spelled < seconds - 1 else self.offer_word(),
        )

    def offer_word(self):
        """A word that had to be spelled is one that the ear does not know."""
        d, word, kept = self.d, self.word, vocabulary()
        if (
            not (word.isalpha() and len(word) > 2 and hasattr(kept, "add") and d.listener.active)
            or d.own.question
            or d.confirmation
            or d.plan.busy
        ):
            return
        self.word = ""
        if word.casefold() not in {str(w).casefold() for w in kept.words()}:
            d.question(
                "I can keep the word that you spelled, so that I hear it right next time. Shall I?",
                lambda yes: self.keep(kept, word) if yes else d.say("Okay, I won't."),
            )

    def keep(self, kept, word):
        why = kept.add("word", word)
        self.d.say(why if isinstance(why, str) and why else "Okay, I will know that word.")
