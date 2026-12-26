"""What the user wants kept, by voice: "remember that …", "forget …", own commands and words, and being discreet with company."""

import re
import time

from ffdrive import memory, spelling
from ffdrive.mind import SKIP, bare, quick, refused
from . import own, private, setup

KNOW = {
    "what do you know about me",
    "what do you know",
    "what do you remember",
    "what do you remember about me",
    "what have you remembered",
    "what did i tell you to remember",
    "what did i ask you to remember",
    "read my memory",
    "whats in your memory",
    "what is in your memory",
    "what are my commands",
    "which commands did i make",
    "what commands did i make",
    "which words do you know",
}
HERE = {
    "someone is here",
    "someones here",
    "somebody is here",
    "somebodys here",
    "i have company",
    "i have visitors",
    "im not alone",
    "i am not alone",
    "we are not alone",
    "people are here",
    "someone is with me",
    "somebody is with me",
}
ALONE = {
    "you can talk again",
    "you can speak again",
    "you may talk again",
    "talk again",
    "speak again",
    "im alone",
    "i am alone",
    "im alone again",
    "i am alone again",
    "nobody is here",
    "they are gone",
    "theyre gone",
    "everyone is gone",
    "everybody is gone",
}
KEEP = re.compile(
    r"(?:remember|keep in mind|don['’]?t forget|do not forget)[,:]? (?:for me )?(?:that|the fact that)[,:]? (?!(?:is|was|one)\b)(\S+ \S.*)|"
    # Without “that” only a whole sentence about the user: “remember my birthday” says nothing.
    r"remember[,:]? ((?:my|i|i['’]m|we|our)\b.* (?:is|are|was|were|am|have|has|had|like|likes|love|live|lives|need|needs|want|prefer|take|use|hate|can|can['’]?t|cannot|don['’]?t|speak)\b.+"
    r"|i (?:am|have|like|love|live|need|want|prefer|take|use|hate|can|can['’]?t|cannot|don['’]?t|speak)\b.+|i['’]m .+)",
    re.I,
)
WHEN = r"when(?:ever)? i say"
PHRASE = WHEN + r"[,:]? "
VERB = (
    r"(?:please|then|you should|i mean|i want you to|open|close|go|play|search|show|read|write|send|start|stop|turn|switch|type|press|click|scroll|take|make|create|tell|"
    r"find|look|check|call|set|put|add|save|minimi[sz]e|maximi[sz]e|mute|pause|research)\b"
)
COMMAND = (
    re.compile(PHRASE + r"[“\"'‘]?(.+?)[”\"'’]?\s*[,:;.…]+[”\"'’]?\s*(.+)", re.I),
    re.compile(PHRASE + r"[“\"](.+?)[”\"] (.+)", re.I),
    re.compile(PHRASE + rf"(.+?) ({VERB}.*)", re.I),
)
WORD = re.compile(
    r"(?:add|learn|remember) (?:the |a |this )?(?:new )?(?:word|name)[,:]? (.+?)(?: to (?:my|your|the) (?:vocabulary|memory|dictionary|words))?",
    re.I,
)
SPELLED = re.compile(r"(.*?)[\s,.:;]*\b(?:spelled|spelt|spelling|spell it|spells?)\b[\s,.:;]*(.+)", re.I)
FORGET = re.compile(r"(?:forget|delete from your memory|remove from your memory) (.+)", re.I)
ABOUT = re.compile(r"what do you (?:know|remember) about (.+)", re.I)
# Half a sentence, because of a pause in the middle: what to ask, and what goes between the halves.
HALF = (
    (re.compile(r"(?:remember|keep in mind) that", re.I), "What shall I remember?", " "),
    (re.compile(PHRASE + r"\S+(?: \S+){0,4}", re.I), "And what shall I do then?", ", "),
    (re.compile(WHEN, re.I), "What will you say?", " "),
    (re.compile(r"(?:add|learn) (?:the |a )?(?:new )?(?:word|name)", re.I), "Which word?", " "),
)
WAITS = 30.0  # seconds for the other half
PAGE = 5
# What other parts of Freefall listen for, now or while a mode is on.
FIXED = (
    own.SLEEP
    | own.WAKE
    | own.REPEAT
    | own.MORE
    | own.HELP
    | own.STATE
    | own.DID
    | own.HEARD
    | set(own.MODES)
    | KNOW
    | HERE
    | ALONE
    | SKIP
    | {
        "click",
        "mark",
        "drag",
        "faster",
        "slower",
        "spell that",
        "scratch that",
        "correct that",
        "delete that",
        "new line",
        "new paragraph",
        "open settings",
        "settings",
        "close",
        "next",
        "back",
        "wait longer",
        "wait less",
        "keep it",
        "read it",
        "log me in",
        "save a login",
        "make a new password",
        "read in the code",
        "check my sign in",
    }
)
OPENING = re.compile(
    r"(?:(?:double |right |middle )?click|press|type|select|replace|correct|scroll|drag|hold|release|remember|forget|when i say|add the word|mouse grid|speak|"
    r"(?:show|hide) (?:the )?(?:numbers|grid)|(?:start|stop) (?:dictation|dictating|scrolling|with windows)|(?:restart|close|quit) freefall|set up)\b"
)
NUMBER = re.compile(
    r"(?:(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred)\s?)+"
)

YOURS = [
    (re.compile(rf"\b{mine}\b", re.I), your)
    for mine, your in (
        ("i['’]m", "you're"),
        ("i am", "you are"),
        ("i was", "you were"),
        ("i", "you"),
        ("my", "your"),
        ("me", "you"),
        ("mine", "yours"),
        ("myself", "yourself"),
    )
]


def yours(text):
    """What the user said about themselves, said back: "my doctor" -> "your doctor"."""
    for mine, your in YOURS:
        text = mine.sub(your, text)
    return text


def dot(text):
    return text + "." * (text[-1:] not in ".!?")


def sentence(text):
    return dot(text[:1].upper() + text[1:])


class Remember:
    """An ear: takes the phrases that are about Freefall's memory, and the user's own commands."""

    def __init__(self, desk):
        self.d = desk
        self.half = None  # (when, what was heard, what goes between), while the rest of a sentence is still to come
        self.rest = []  # what “read on” goes on with
        self.running = False  # one of the user's commands is being carried out

    def stop(self):
        self.half, self.rest = None, []

    @property
    def on(self):
        """The other half of a sentence is to come: it is for nobody else, even when it is “go to sleep”."""
        return bool(self.half) and time.monotonic() - self.half[0] < WAITS

    def hear(self, text):
        text = re.sub(
            r"^\W+|^(?:(?:hey|ok|okay|please|freefall|free fall|can you|could you|i want you to)\b[\s,.!]*)+",
            "",
            " ".join(text.split()),
            flags=re.I,
        )
        if self.running:
            return False
        key = bare(text)
        if self.on and key in own.REPEAT:
            return False
        on, half, self.half = self.on, self.half, None
        if on:
            if refused(key):
                self.d.say("Okay, I won't.")
                return True
            if (half[1].lower().startswith("when") or not self.complete(text)) and self.whole(half[1] + half[2] + text):
                return True
        return self.whole(text)

    def complete(self, text):
        """A request of its own, and not the other half of the last one."""
        return (
            bare(text) in FIXED
            or any(way.match(text) for way in (KEEP, FORGET, *COMMAND))
            or bool(quick(text) or self.d.plan.known(text))
        )

    def whole(self, text):
        d, key, plain = self.d, bare(text), text.strip(" .!?")
        rest, self.rest = self.rest, []
        if key in own.MORE and rest:
            self.page(rest)
        elif request := memory.load()["commands"].get(key):
            self.run(request)
        elif key in HERE:
            d.listener.tell(
                "Okay. From now on, longer and personal answers are only on the screen. Say “you can talk again” when you are alone."
            )
            self.quiet(True)
        elif key in ALONE and d.s.get("quiet"):
            self.quiet(False)
            d.listener.tell("Okay, I talk again.")
        elif key in KNOW:
            self.tell_all("command" if "commands" in key else "word" if "words" in key else "")
        elif half := next(
            (one for one in HALF if one[0].fullmatch(plain) and not any(way.fullmatch(plain) for way in COMMAND)), None
        ):
            self.half = time.monotonic(), plain, half[2]
            d.listener.tell(half[1])
        elif found := next((m for way in COMMAND if (m := way.fullmatch(plain))), None):
            self.command(plain, found[1], found[2])
        elif (found := WORD.fullmatch(plain)) and not re.search(r" to (?:the|my|a|this)\b", found[1], re.I):
            self.word(found[1])
        elif found := KEEP.fullmatch(plain):
            self.fact(found[1] or found[2])
        elif found := FORGET.fullmatch(plain):
            return self.forget(found[1])
        elif found := ABOUT.fullmatch(plain):
            about = self.told(memory.matches(found[1]))
            if not about and re.fullmatch(
                r"me|my (?!meeting|calendar|mail|inbox|computer|pc|screen|file|document)\w+",
                found[1].strip(" ?.!"),
                re.I,
            ):
                d.say("I know nothing about that.")
                return True
            if not about:
                return False  # a question about the world
            d.say(" ".join(about), 600)
        else:
            return False
        return True

    # ---- facts
    def fact(self, text):
        known = memory.load()["facts"]
        if reason := memory.add("fact", text):
            return self.d.say(reason)
        text = memory.load()["facts"][-1]
        answer = "Okay: " + dot(yours(text))
        subject = re.match(r"(?:my|our|i) .*?\b(?:is|are|live|work)\b", text, re.I)
        if older := [
            one
            for one in known
            if subject and one.casefold().startswith(subject[0].casefold()) and bare(one) != bare(text)
        ]:
            answer += f" I also know: {dot(yours(older[-1]))} If that is over, say “forget”, and then that sentence."
        if not known:
            answer += (
                " From now on it goes along with your requests"
                + ("" if self.d.s.get("cloud_provider") == "local" else ", over the internet to your AI")
                + ", so that I know it in every task."
            )
        self.d.say(answer, 600)

    def told(self, found):
        """What is known, in sentences."""
        commands = memory.load()["commands"]
        return [
            sentence(yours(text))
            if kind == "fact"
            else f"When you say “{text}”, I do this: {dot(commands[text])}"
            if kind == "command"
            else f"I know the word {text}."
            for kind, text in found
        ]

    def tell_all(self, only):
        data = memory.load()
        found = (
            [("fact", one) for one in (*data["facts"], *data["learned"])]
            + [("command", one) for one in data["commands"]]
            + [("word", one) for one in memory.words()]
        )
        if not found:
            return self.d.say("I know nothing about you yet. Say, for example: remember that my doctor is Dr. Rao.")
        found = [one for one in found if only in ("", one[0])]
        if not found:
            return self.d.say(
                "You have made none yet. Say, for example: when I say good morning, open my mail."
                if only == "command"
                else "You have added none yet. Say, for example: add the word Kaveen."
            )
        self.page(self.told(found), f"I know {len(found)} thing{'s' * (len(found) > 1)}. ")

    def page(self, items, before=""):
        self.rest = items[PAGE:]
        self.d.say(
            before
            + " ".join(items[:PAGE])
            + (f" There are {len(self.rest)} more. Say “read on”." if self.rest else ""),
            1200,
        )

    def forget(self, what):
        d, key = self.d, bare(what)
        what = re.sub(
            r"^(?:about|what i (?:said|told you) about|everything (?:you know )?about) ", "", what, flags=re.I
        )
        if (d.plan.busy or d.plan.asked or d.plan.hold or d.pending_q) and not re.match(
            r"(?:that (?:my|i)|the (?:word|name|command|phrase)|everything (?:you|about|i))\b", key
        ):
            return False  # “forget the milk” while the shopping list is being written
        if re.fullmatch(
            r"everything(?: (?:you know|you know about me|about me|i (?:have )?told you|you remember|that you know about me))?|all you know about me|me",
            bare(what),
        ):
            data = memory.load()
            count = len(data["facts"]) + len(data["learned"]) + len(data["commands"]) + len(memory.words())
            if not count:
                d.say("I know nothing about you.")
            else:
                d.question(
                    f"I would forget everything you told me: {count} thing{'s' * (count > 1)}. That can't be undone. Shall I?",
                    lambda sure: self.gone("everything", sure),
                    "forget everything",
                )
            return True
        found = memory.matches(what)
        if not found:
            if re.match(r"(?:my|that|what|when i say|the (?:word|name|command|phrase))\b", key):
                d.say("I know nothing about that.")
                return True
            return False
        if len(found) == 1 and (found[0][0] != "fact" or self.meant(what, found[0][1])):
            self.gone(what, True)
            return True
        names = " ".join(
            one if len(one) <= 90 else one[:88].rsplit(" ", 1)[0] + "…" for one in self.told(found)[:3]
        ) + (f" And {len(found) - 3} more." if len(found) > 3 else "")
        d.question(
            f"I would forget {len(found)} thing{'s' * (len(found) > 1)}. " + names + " Shall I?",
            lambda sure: self.gone(what, sure),
        )
        return True

    @staticmethod
    def meant(what, fact):
        """“My doctor” is what “my doctor is Dr. Rao” is about. “My name” is not what “my doctor's name is …” is about."""
        subject = re.split(r"\b(?:is|are|was|were|has|have)\b", fact, maxsplit=1, flags=re.I)[0]
        return memory.content(what) in (memory.content(fact), memory.content(subject)) or bare(what) == bare(fact)

    def gone(self, what, sure):
        if not sure:
            return self.d.say("Okay, I keep it.")
        gone = memory.drop(what)
        if gone is None:
            return self.d.say(memory.LOCKED)
        self.d.say("Forgotten: " + dot(yours(gone[0])) if len(gone) == 1 else f"I forgot {len(gone)} things.")

    # ---- own commands
    def command(self, whole, phrase, request):
        request = re.sub(
            r"^(?:then|please|you should|i want you to|do this|that means|it means)\b[,:]? *",
            "",
            request.strip(),
            flags=re.I,
        )
        if re.match(r"i mean\b", request, re.I):
            return self.fact(whole)  # “when I say mum, I mean Asha”: that is no command, but good to know
        key = bare(phrase)
        if self.taken(phrase, key):
            return self.d.say(f"“{phrase}” already means something. Please take other words.")
        if reason := memory.add("command", phrase, request):
            return self.d.say(reason)
        self.d.say(f"Okay. When you say “{key}”, I do this: {dot(request.strip(' .!?'))}", 400)

    def taken(self, phrase, key):
        """Another part of Freefall takes this phrase, so the command would never run."""
        ways = setup.BEGIN, setup.WITH_WINDOWS, setup.SIGN_IN, *(way for way, *_ in setup.TUNE)
        return bool(
            key in FIXED | setup.KEEP | setup.ALL
            or OPENING.match(key)
            or NUMBER.fullmatch(key)
            or any(way.fullmatch(key) for way in ways)
            or private.request(phrase)
            or self.d.plan.known(phrase)
        )

    def run(self, request):
        """Like the user's own words, with every question that belongs to them."""
        d = self.d
        d.plan.ignored = 0  # it was meant for Freefall, whatever was said in the room before
        self.running = True
        try:
            if d.mine(request):
                return
            if d.plan.enabled():
                d.plan.hear(request, spoken=True)
            else:
                d.run(request)
        finally:
            self.running = False

    # ---- own words
    def word(self, text):
        if spelled := SPELLED.fullmatch(text):
            letters, unknown = spelling.characters(spelled[2])
        else:
            letters, unknown = spelling.characters(text)
            if unknown or len(re.findall(r"\w+", text)) < 3:
                letters = ""  # a word as it was heard
        if spelled and (unknown or not letters.replace(" ", "").isalpha()):
            return self.d.say(
                "I did not understand all the letters. Please say: add the word, spelled, and then spell it, for example with november, alpha."
            )
        word = letters.title() if letters else text
        if reason := memory.add("word", word):
            return self.d.say(reason)
        word = memory.words()[-1]
        self.d.say(f"Okay, I know the word {word} now: {', '.join(word.replace(' ', '').upper())}.")

    # ---- company
    def quiet(self, on):
        self.d.s["quiet"] = on
        self.d.save()
