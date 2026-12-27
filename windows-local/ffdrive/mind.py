"""Turns what the user says into steps, and updates the plan when they say more.

Known commands need no model at all (`quick`). For the rest the model gets words only: the request, the
plan so far, app names and the site in front. No picture, no window title, no page content.
It answers in short lines, one step each: few tokens, so a plan takes about a second.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import tongues
from .intent import sensitive, strong

GUIDE = """You are Freefall, a voice assistant that controls this Windows PC for its user. Turn what the user just said into steps.
Reply only with lines from this list, one step per line, in the order to do them:

app NAME = open an app or bring it to the front
site NAME = open a website by name or address
search WHERE: WORDS = show search results. WHERE is google, youtube, wikipedia or bing
play WORDS = play a song, artist, video or playlist, for everything that the user wants to hear or watch. Keep where the user said it is: play the second one, play Midnight Rain on the screen, play this playlist
wiki TOPIC = research a topic on Wikipedia: opens the article, tells the user the main points, keeps notes
web QUESTION = research anything else on the web: opens results, tells the user the answer, keeps notes
read QUESTION = answer from the page or window in front, or summarise it, and keep notes
note TEXT = write TEXT as a new note in Notepad (opens it). Write \\n for a new line. {notes} puts in the notes kept by wiki, web or read
write TASK = a longer text made from the kept notes, such as a comparison or a report, written as a new note
add TEXT = add TEXT to the note that you wrote before. Only if Plan or Earlier shows that note. Adding to a list, a cart or a calendar is a do step
click NAME = click a chat, person, button, link, file or menu that is visible under this name
type TEXT = type exactly TEXT where the cursor is
press KEYS = one shortcut, like enter, escape, ctrl+s, ctrl+z, f5
scroll up, scroll down, scroll top or scroll bottom
window minimize, maximize, restore, close, left, right, desktop, or window NAME to switch to it
tab new, close, next, previous, reopen, back, forward, reload, or tab NAME to switch to it
volume up, volume down, volume mute, volume unmute or volume 40
media pause, media play, media next, media previous, or media what to say what is playing
do TASK = anything else that needs looking at the screen, also in several apps one after the other: fill in a form, send a message, change a setting, find something and write it down. Give the complete task in the user's own words, with every name and the exact text
say TEXT = answer a question or talk to the user, in one or two short sentences
ask QUESTION = only when you cannot go on without the answer
wait = the user has not finished yet and more words must follow
none = not meant for you: people talking to each other, song lyrics, noise

The first line may also be:
drop = forget everything planned that is not done yet. Use it when the user cancels, corrects, completes or changes the plan, then give the new steps
first = do the new steps before the ones still waiting

Rules:
- Do all of what was asked and nothing more. Never repeat a step that is done or already planned. Do not announce steps.
- The words come from speech recognition. Read misheard words as what was probably meant ("open age" = open Edge).
- Leave days and times as the user said them: "on Thursday" stays "on Thursday". Never add a date, a month or a year yourself.
- To write things down, use note with the user's own points, one per line. If the points are still to come: app Notepad, then wait.
- Research, then note: use {notes}. "Take notes" and "write it down" always need a note step after wiki, web or read. To write something of your own (a poem, a plan, an email text), put the full text in the note.
- You cannot see the screen, but a do step can. "This", "it", "the first one", "that file" mean something on the screen: use do or read, do not ask.
- Click only names the user said. If something has to be found first, give one do step with the goal.
- When a later part needs what an earlier part finds on the screen (a price, a name, a date), everything together is one do step: it can open apps and write notes itself.
- "Also", "and", "then", "as well" mean one more step at the end: no first line needed, and never repeat the step before.
- People pause in the middle of a sentence. If the new words are only the missing piece of the step before ("on Friday at ten", "to the work list", "and call it Review"): drop, then that step once more with everything in it. A whole sentence is never such a piece.
- Other people and a television may be heard too. What is not a request to a PC ("I will be home in the evening", "open the door") is none, never drop. Their words can also be mixed into a request: do the request and leave out what only tells something ("Buy milk. And now the news at ten." = only the milk).
- If a step is done and the new words change it, give a do step that puts it right: do Change the event Lunch to Friday. But if that step is still "doing now", it was not finished: drop, then the whole step again as it has to be now: do Create an event called Lunch on Friday.
- To open a person or chat: click NAME. Only if a messenger such as WhatsApp, Telegram, Teams or Slack is open but not in front, bring it to the front first. An AI assistant is no messenger.
- Sending, posting, buying, paying or deleting is always one do step with the whole task.
- "Save this" is press ctrl+s. Saving under a name ("save this as budget") is one do step with the name.
- After a problem: another way to the same goal is fine, such as another app or a search. Never another goal: if the app does not allow or does not keep what the user wanted, no step can solve it, and nobody but the user picks another time, name, amount or person. Then use say: what the app allows, what was saved or sent differently than asked (with the day, name or place it has now), and what the user could choose. The user may have no hands for the PC: never tell them to do something on the screen themselves.
- A question on the side ("what day is it") is answered with say alone. The work goes on: no drop.
- Answer general questions yourself with say. Use web for news, prices, weather and anything that changes.

Examples
"open notepad and note these things buy milk call the plumber" -> note Buy milk\\nCall the plumber
"open notepad and note these things" -> app Notepad / wait
"please research about black holes on the wikipedia and write the main points in notepad" -> wiki Black hole / note {notes}
"open whatsapp and open kaveen anna" -> site whatsapp / click Kaveen Anna
"actually make it about neutron stars" while planned: wiki Black hole, note {notes} -> drop / wiki Neutron star / note {notes}
"take notes from this page" -> read The main points / note {notes}
"compare chennai and bangalore in notepad using wikipedia" -> wiki Chennai / wiki Bangalore / write A comparison of Chennai and Bangalore
"also add eggs" after a note -> add Eggs
"add batteries" with Edge in front and no note -> do Add batteries
"on friday at ten" while planned: do Create an event called Review -> drop / do Create an event called Review on Friday at 10:00
"and add tom as well" while doing now: do Create a list called Team and add Priya to it -> do Add Tom to the list Team
"which of these trains is the fastest put it in my calendar and note the price" -> do Find the fastest of these trains, put it in my calendar and write its price in a note
"delete this file" -> do Delete the selected file
"send hi to asha on whatsapp" -> do Send "hi" to Asha on WhatsApp
"wait before that open the calculator" -> first / app Calculator
"what is the capital of japan" -> say The capital of Japan is Tokyo."""

TALK = {"say", "ask"}
FLOW = {"drop", "first", "wait", "none"}
FREE = {
    "app",
    "site",
    "search",
    "play",
    "wiki",
    "web",
    "read",
    "note",
    "write",
    "add",
    "click",
    "type",
    "do",
    "say",
    "ask",
}
KINDS = FREE | FLOW | {"press", "scroll", "window", "tab", "volume", "media"}
# Steps that only a listener inside Freefall asks for. They are in no list above, so a model cannot write them.
LOCAL = dict(
    point="pointer", drag="pointer", roll="pointer", dictate="dictate", edit="dictate", login="vault", secret="vault"
)
CHOICES = {
    "scroll": {"up", "down", "top", "bottom"},
    "media": {"pause", "play", "next", "previous", "what"},
    "volume": {"up", "down", "mute", "unmute"},
}
# Opening something is harmless and easy to leave again, so it may start while the user is still talking.
# "run" is a complete command of the user's own that the fixed rules carry out alone.
EARLY = {"app", "site", "search", "wiki", "web", "run"}
MODIFIERS = ("win", "ctrl", "alt", "shift")
MARKS = {
    "plus",
    "minus",
    "comma",
    "period",
    "slash",
    "backslash",
    "semicolon",
    "quote",
    "backtick",
    "bracketleft",
    "bracketright",
}
KEYS = {
    "enter",
    "escape",
    "tab",
    "space",
    "backspace",
    "delete",
    "insert",
    "up",
    "down",
    "left",
    "right",
    "home",
    "end",
    "pageup",
    "pagedown",
    "menu",
    *(f"f{n}" for n in range(1, 13)),
    *(f"numpad{n}" for n in (*range(10), "plus", "minus", "period", "slash", "multiply", "enter")),
}
# Only the user's own words may press these: something could be lost. Nobody may press the last ones: they open a
# command line, lock the PC, where no voice is heard, or belong to Freefall itself.
CAREFUL = re.compile(
    r"(?:ctrl\+(?:shift\+)?(?:w|q|f4)|alt\+f4|(?:ctrl\+)?shift\+delete|win\+(?!(?:shift\+)?(?:up|down|left|right)$|(?:tab|d|e|i|a|n|m|s|v|period|plus|minus|home|shift\+s)$).*)"
)
NEVER = re.compile(r"win\+(?:.*\+)?[rxl]|.*ctrl\+alt\+(?:delete|[xfj]).*|win\+ctrl\+.*")
_KEY_NAMES = {
    "return": "enter",
    "esc": "escape",
    "control": "ctrl",
    "del": "delete",
    "spacebar": "space",
    "space bar": "space",
    "windows": "win",
    "option": "alt",
    "+": "plus",
    "=": "plus",
    "-": "minus",
    ",": "comma",
    ".": "period",
    "dot": "period",
    "/": "slash",
    "page up": "pageup",
    "page down": "pagedown",
    "back space": "backspace",
    "context menu": "menu",
    "insert": "insert",
}
NUMBERS = {
    word: n for n, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())
}


@dataclass
class Step:
    kind: str
    arg: str = ""
    state: str = "todo"  # todo, active, waiting, done, unsure, failed, skipped
    said: str = ""  # the user's own words this step came from
    whole: bool = False  # and it is all that they asked for
    note: str = ""  # what happened, for the user
    began: float = 0.0
    took: float = 0.0
    memo: dict = None  # how far a longer task got, to go on from there
    sent: list = field(default_factory=list)  # what was said while its task ran, and was handed to it
    order: dict = None  # what a local step works with. It is never shown, kept or sent to a model
    then: object = None  # called with the outcome of a local step
    free: str = ""  # it is done as far as the user is concerned. The task only watches what comes of it, and nothing has to wait for that

    @property
    def label(self):
        return describe(self)


@dataclass
class Reply:
    steps: list
    drop: bool = False
    first: bool = False
    wait: bool = False
    ignore: bool = False


def keys(text, own=False):
    """A shortcut in one spelling, such as "ctrl+s" or "down x5", or None when it is none that may be pressed.

    `own`: the user said it, so it may also be one with which something could be lost."""
    text = " ".join(text.lower().strip(" .!?").split())
    times = 1
    if m := re.fullmatch(r"(.+?)[ ,]+(?:(\w+) times|(once|twice)|x ?(\d+))", text):
        count = m[2] or m[4] or {"once": "1", "twice": "2"}[m[3]]
        times, text = int(count) if count.isdigit() else NUMBERS.get(count, 0), m[1]
    text = re.sub(r"\b(?:the|key|keys|button|please|arrow|and)\b", " ", text)
    text = re.sub(r"\+\s*\+$", "+plus", text)
    text = re.sub(r"\b(?:num(?:eric)?(?: ?pad)?|key ?pad|kp)[ _-]*(?=[\w+*/.-])", "numpad ", text)
    for name, plain in _KEY_NAMES.items():
        if len(name) > 1:
            text = re.sub(rf"\b{name}\b", plain, text)
    parts = [
        _KEY_NAMES.get(p, str(NUMBERS.get(p, p)))
        for p in re.split(r"\s*(?:\+|\bplus\b(?=\s+\w)|\s)\s*", text.strip())
        if p
    ]
    if len(parts) > 1 and parts[-2] == "f" and parts[-1].isdigit():
        parts[-2:] = ["f" + parts[-1]]
    if len(parts) > 1 and parts[-2] == "numpad":
        parts[-2:] = [
            "numpad"
            + {
                "add": "plus",
                "subtract": "minus",
                "decimal": "period",
                "divide": "slash",
                "*": "multiply",
                "asterisk": "multiply",
                "star": "multiply",
                "times": "multiply",
            }.get(parts[-1], parts[-1])
        ]
    held, key = parts[:-1], parts[-1] if parts else ""
    combo = "+".join([*(m for m in MODIFIERS if m in held), key])
    if not (key in KEYS | MARKS or re.fullmatch(r"[a-z0-9]", key)) or set(held) - set(MODIFIERS) or not 0 < times <= 50:
        return None
    if NEVER.fullmatch(combo) or not own and CAREFUL.fullmatch(combo):
        return None
    return combo + (f" x{times}" if times > 1 else "")


def parse(reply, said=""):
    """The model's lines as checked steps. Anything outside the list is dropped, never guessed at."""
    out = Reply([])
    text = re.sub(r"(?m)^\s*```.*$", "", reply)
    text = re.sub(r" / (?=(?:%s)\b)" % "|".join(sorted(KINDS)), "\n", text)
    lines = [line.strip().strip("`").rstrip() for line in text.strip().splitlines()]
    for line in lines[:200]:
        plain = re.sub(r"^\d+[.)]\s+", "", line)
        kind, _, arg = plain.partition(" ")
        kind, arg = kind.rstrip(":="), arg.strip()
        writing = out.steps and out.steps[-1].kind in ("note", "add", "type")
        if writing and kind not in KINDS:
            # The text goes on over several lines. Steps are always lower case, "Read the label" is not one.
            step = out.steps[-1]
            step.arg = (step.arg + "\n" + (re.sub(r"^Add ", "", line) if step.kind == "add" else line))[:6000]
            continue
        kind = kind.lower()
        arg = re.sub(r"^(?:[=:]\s+|(?:QUESTION|TOPIC|TASK|TEXT|NAME|WORDS|ACTION|KEYS):?\s+)+", "", arg)
        if kind in FLOW:
            setattr(out, "ignore" if kind == "none" else kind, True)
        elif kind == "press" and keys(arg):
            out.steps.append(Step("press", keys(arg)))
        elif kind == "volume" and (arg.lower() in CHOICES["volume"] or re.fullmatch(r"\d{1,3}%?", arg)):
            out.steps.append(Step("volume", str(min(100, int(arg.rstrip("%")))) if arg[0].isdigit() else arg.lower()))
        elif kind == "tab" and arg.lower() == "reload":
            out.steps.append(Step("press", "f5"))
        elif kind in CHOICES and arg.lower().split(" ")[0] in CHOICES[kind]:
            out.steps.append(Step(kind, arg.lower().split(" ")[0]))
        elif kind in ("window", "tab") and arg:
            out.steps.append(Step(kind, arg))
        elif kind in FREE and arg:
            if len(arg) > 1 and arg[0] == arg[-1] == '"' and kind not in ("do", "say"):
                arg = arg[1:-1]
            if kind in ("note", "add", "type"):
                arg = arg.replace("\\n", "\n").replace("\\t", "  ").replace('\\"', '"').strip("\n")
            out.steps.append(Step(kind, arg[:6000]))
        elif not out.steps and len(line) > 12 and kind not in KINDS:
            out.steps.append(Step("say", line[:400]))  # a plain sentence instead of a step
            break
    for step in out.steps:
        step.arg = step.arg.strip("\n ")
    if out.steps:
        out.ignore = False
    out.steps = guard(out.steps, said)
    for step in out.steps:
        step.said = said
    return out


MESSENGER = re.compile(
    r"(?:web\.|www\.)?(whatsapp|telegram|signal|messenger|slack|discord|(?:microsoft )?teams|instagram|skype)\b", re.I
)


def unasked(steps, known):
    """Without a messenger that nobody spoke of. “Open the chat with Mina” is about a chat that is open somewhere, and the model once went
    to WhatsApp for it. `known`: all that the model was told, so also what the person asked to remember and what is open."""
    words = re.findall(r"\w+", re.sub(r"['’]", "", known.casefold()))
    spoken = {"".join(words[at : at + n]) for n in (1, 2, 3) for at in range(len(words))}
    if spoken & {"meeting", "call", "join", "besprechung", "anruf"}:
        return steps

    def named(name):
        return any(
            len(word) > 3
            and name.startswith(word)
            or abs(len(word) - len(name)) < 3
            and SequenceMatcher(None, word, name).ratio() >= 0.7
            for word in spoken
        )

    return [
        s
        for n, s in enumerate(steps)
        if not (
            s.kind in ("site", "app")
            and (m := MESSENGER.match(s.arg.strip()))
            and steps[n + 1 : n + 2]
            and steps[n + 1].kind in ("click", "do")
            and not named(m[1].casefold().split()[-1])
        )
    ]


# Only a last sentence of its own, never words inside the text of a message.
UNSENT = re.compile(
    r"(?:(?<=[.!”\"])\s*|\s*[,;]\s*(?:and |but )?|\s+(?:and|but) )(?:do not|don['’]t) send(?: it| the message)?(?: yet)?[.!]?$|,?\s+without sending(?: it)?[.!]?$",
    re.I,
)


def sending(steps, said):
    """“Write that I am late” in a chat means that it goes out. The model added “Do not send it”, and nobody had said so. Before it goes the person is asked."""
    if not re.search(
        r"\b(?:not|draft|without|before|after|later|yet|only|just|never|stop|unsent|hold|leave|wait|until|first|check|myself|nicht|kein\w*|erst|pas|sans)\b|n['’]?t\b",
        said,
        re.I,
    ):
        for s in steps:
            if s.kind == "do":
                s.arg = UNSENT.sub("", s.arg).strip() or s.arg
    return steps


WORK = re.compile(
    r"\b(?:add|type|write|note|calculate|compute|work out|multiply|divide|subtract|search|look up|send|play|create|make|put|delete|remove|rename|copy|find|set|turn|save|book|reply|fill|count)\b",
    re.I,
)
AGAINST = re.compile(
    r"\b(?:no|not|don['’]?t|do not|never|stop|cancel|forget|leave|instead|wait|before|after|later|i will|i['’]ll|i want|i would|i['’]d|so that|i can)\b",
    re.I,
)


def rest(reply, said):
    """“Add up 120 and 45 in the calculator” is more than opening the calculator. The model once left the sum out, and the work looked done."""
    steps = reply.steps
    # “Open the calculator. Add up …”: only what is said in one sentence belongs together for sure. The other may come from a radio.
    one = next((s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", said.strip()) if WORK.search(s)), "")
    if (
        steps
        and not reply.wait
        and not reply.drop
        and one
        and not AGAINST.search(said)
        and all(s.kind == "app" or s.kind == "site" and re.fullmatch(r"[\w .-]+", s.arg) for s in steps)
        and any(re.search(rf"\b{re.escape(s.arg.split()[-1])}\b", one, re.I) for s in steps if s.arg.strip())
        and len(re.findall(r"\w+", WORK.split(one, maxsplit=1)[-1])) > 2
    ):
        steps.append(Step("do", one.rstrip(), said=said))
    return reply


LIMITS = re.compile(
    r"\b(?:except|without|only|just|nothing|none|the ones?|everything|all but|but|unless|if|over|under|than|until|keep|stays?|those|these|it|them|there|we|us|our|my|mine|me|i|you|your|he|she|his|her|should|must|have to|has to|needs?|please|nicht|ohne|nur|außer|sauf|sans|sin|solo)\b",
    re.I,
)


BLIND = re.compile(
    r"(?:sorry,? )?i (?:can['’]?t|cannot|can not|don['’]?t|do not|am unable to|am not able to) (?:\w+ )?(?:tell|see|find|know|read|check|view)\b[^.]*\b(?:window|screen|page|app|site|open)\b",
    re.I,
)


def look(reply, said):
    """The model once asked “Which travel mug? I can't tell from the window”, with the mug in front. It sees nothing itself, but a task does."""
    if (
        len(reply.steps) == 1
        and reply.steps[0].kind in ("say", "ask")
        and not reply.wait
        and not reply.drop
        and BLIND.match(reply.steps[0].arg.replace("’", "'"))
        and len(said.split()) > 3
    ):
        reply.steps = [Step("do", said.strip(), said=said)]
    return reply


def own(said, task):
    """What the user said, without the sentences that the plan left out and that ask for nothing: a radio told the weather, and it went on the list."""
    if sensitive(task) or re.match(r"(?:clear|empty|move|clean|wipe|reset)\b", task, re.I):
        return said  # what limits it must not get lost
    sentences = re.split(r"(?<=[.!?])\s+", said.strip())
    there = set(re.findall(r"\w{3,}", task.casefold()))
    kept = [
        s
        for s in sentences
        if len(re.findall(r"\w+", s)) < 4
        or WORK.search(s)
        or AGAINST.search(s)
        or LIMITS.search(s)
        or there
        & {w for w in re.findall(r"\w{3,}", s.casefold()) if w not in ("the", "and", "for", "with", "this", "that")}
    ]
    return " ".join(kept) if kept else said


def guard(steps, said):
    """Sending, paying and deleting go through the one path that asks first, whatever the model wrote."""
    asked_enter = re.search(r"\b(?:enter|return|new ?line|next line)\b", said, re.I)
    if any(s.kind == "do" and sensitive(s.arg) for s in steps):
        steps = [s for s in steps if s.kind != "type"]  # the do step writes the message itself
    risky = any(
        (s.kind == "press" and s.arg in ("enter", "ctrl+enter", "alt+s") and not asked_enter)
        or (s.kind == "press" and s.arg in ("delete", "ctrl+d") and not re.search(r"\bpress\b", said, re.I))
        or (s.kind == "click" and strong(s.arg))
        for s in steps
    )
    if not risky:
        return steps
    kept = []
    for s in steps:
        if s.kind in ("press", "click", "type", "do"):
            break
        kept.append(s)
    return kept + [Step("do", said.strip() or next((s.arg for s in steps if s.kind == "do"), ""))]


_SITE_WORDS = {
    "google": "Google",
    "youtube": "YouTube",
    "youtube music": "YouTube Music",
    "wikipedia": "Wikipedia",
    "bing": "Bing",
}


def command(step):
    """The step as an ordinary typed request, for routes that already exist. None when it needs its own."""
    kind, arg = step.kind, step.arg.strip()
    if kind == "app":
        return f"Open {arg}"
    if kind == "site":
        return f"Open {arg}"
    if kind == "search":
        where, colon, words = arg.partition(":")
        where = where.strip().lower()
        if not colon:
            where, words = "google", arg
        if where not in _SITE_WORDS:
            words, where = f"{words.strip()} {where}", "google"
        return f"Search {where} for {words.strip()}"
    if kind == "play":
        return f"Play {arg}"
    if kind == "click":
        return f"Click {arg}"
    if kind == "scroll":
        return {"top": "Scroll to the top", "bottom": "Scroll to the bottom"}.get(arg, f"Scroll {arg}")
    if kind == "window":
        fixed = {
            "minimize": "Minimize this window",
            "maximize": "Maximize this window",
            "restore": "Restore this window",
            "close": "Close this window",
            "left": "Snap this window to the left",
            "right": "Snap this window to the right",
            "desktop": "Show desktop",
        }
        plain = re.sub(r"^(?:snap |show |the |this )+", "", arg, flags=re.I)
        verb, _, rest = plain.partition(" ")
        if plain.lower() in fixed:
            return fixed[plain.lower()]
        if verb.lower() in ("minimize", "maximize", "restore", "close") and rest:
            return f"{verb.title()} {rest}"
        return "Switch to " + re.sub(r"^(?:switch )?to ", "", arg, flags=re.I)
    if kind == "tab":
        fixed = {
            "new": "New tab",
            "close": "Close this tab",
            "next": "Next tab",
            "previous": "Previous tab",
            "reopen": "Reopen tab",
            "back": "Go back",
            "forward": "Go forward",
        }
        low = arg.lower()
        return (
            None
            if low == "reload"
            else fixed.get(low)
            or "Switch to the "
            + re.sub(r"\s*tab$", "", re.sub(r"^(?:switch )?to (?:the )?", "", arg, flags=re.I), flags=re.I)
            + " tab"
        )
    return arg if kind in ("do", "run") else None


def describe(step):
    """The step as the user reads it in the plan."""
    arg = " ".join(
        (step.said if step.kind in LOCAL else step.arg.partition("\n")[0] if step.kind == "do" else step.arg).split()
    )
    short = arg if len(arg) <= 60 else arg[:57].rsplit(" ", 1)[0] + "…"
    return {
        "app": f"Open {short}",
        "site": f"Open {short}",
        "search": f"Search {short}",
        "play": f"Play {short}",
        "wiki": f"Read about {short} on Wikipedia",
        "web": f"Look up {short}",
        "read": f"Read this page: {short}",
        "note": "Write the notes in Notepad" if "{notes}" in arg else f"Write in Notepad: {short}",
        "write": f"Write {short}",
        "add": f"Add to the note: {short}",
        "click": f"Click {short}",
        "type": f"Type {short}",
        "press": f"Press {short}",
        "scroll": f"Scroll {short}",
        "window": f"Window: {short}",
        "tab": f"Tab: {short}",
        "volume": f"Volume {short}",
        "media": f"{short.title()} playback",
        "do": short,
        "run": short,
        "say": short,
        "ask": short,
    }.get(step.kind, short)


# ---- words with a fixed meaning, compared with bare()

STOP = {
    "stop",
    "stop now",
    "stop it",
    "stop that",
    "stop this",
    "stop everything",
    "stop the task",
    "cancel",
    "cancel that",
    "cancel it",
    "cancel this",
    "cancel everything",
    "cancel task",
    "cancel the task",
    "never mind",
    "nevermind",
    "forget it",
    "forget that",
    "abort",
    "emergency stop",
    "stop right now",
    "stop immediately",
    "stop working",
    "halt",
    "freeze",
    "stop stop",
    "no stop",
    "stop freefall",
    "free fall stop",
}
HOLD = {
    "wait",
    "wait wait",
    "pause",
    "hold on",
    "hang on",
    "one second",
    "one moment",
    "one minute",
    "just a second",
    "just a moment",
    "wait a second",
    "wait a minute",
    "wait a moment",
    "hold it",
    "pause it",
    "pause the task",
}
GO = {
    "continue",
    "go on",
    "go ahead",
    "carry on",
    "keep going",
    "resume",
    "proceed",
    "continue please",
    "you can continue",
    "okay continue",
    "ok continue",
}
SKIP = {"skip", "skip it", "skip that", "skip this", "skip this step", "skip that step", "next step"}
AGAIN = {"try again", "try it again", "retry", "do it again", "once again", "again", "do that again", "repeat that"}
QUIET = {"quiet", "be quiet", "stop talking", "shut up", "silence", "stop speaking"}
YES = {
    "yes",
    "yeah",
    "yep",
    "yes please",
    "yes send it",
    "yes do it",
    "send it",
    "do it",
    "go ahead",
    "approve",
    "approve this action",
    "confirm",
    "allow",
    "allow it",
    "yes go ahead",
    "sure",
    "yes confirm",
    "okay send it",
    "ok send it",
    "okay",
    "ok",
}
NO = {
    "no",
    "nope",
    "no no",
    "dont",
    "do not",
    "dont send it",
    "do not send it",
    "deny",
    "no dont",
    "no thanks",
    "dont do it",
}


# Answers to “Shall I?”. A yes with anything else behind it is a change, not a yes.
SURE = (
    r"(?:yes|yeah|yep|yup|sure|correct|right|thats right|that is right|thats correct|that is correct|exactly|approved?|confirm(?:ed)?|"
    r"absolutely|definitely|of course|go ahead|do it|do that|send (?:it|that|them)|(?:delete|post|publish|pay|buy|install|uninstall|export|allow|restart|shut down|sign out)(?: (?:it|that|them|now))?|"
    r"i (?:allow|permit|approve|agree|accept)(?: (?:this|that|it|you|to this|to that|to it))?|i ?a?m (?:allowing|permitting|approving|okay with|ok with|fine with)(?: (?:this|that|it|you))?|"
    r"allow (?:this|that)|allowed|(?:i give )?(?:you )?(?:have )?(?:my )?permission(?: granted)?|you (?:may|are allowed(?: to)?)|(?:thats|it is|its) (?:fine|okay|ok|alright|all right)|alright|all right|go for it|"
    r"(?:yes|yeah|okay|ok) (?:keep both|(?:replace|save|close|move|rename) (?:it|that|them))|looks (?:good|right|fine|correct|okay)|sounds good|okay|ok)"
)
AGREED = re.compile(
    rf"(?:{SURE}|it is|you can|please|thanks|thank you)(?: (?:{SURE}|it is|you can|please|thanks|thank you|and))*"
)
REFUSED = re.compile(
    r"(?:i (?=dont|do not|never))?(?:no|nope|nah|not|dont|do not|never|wrong|incorrect|thats wrong|that is wrong|thats not|that is not|cancel)\b"
)


def agreed(key):
    return bool(AGREED.fullmatch(key) and re.search(SURE, key)) or key in YES


def refused(key):
    return key in NO or key in STOP or bool(REFUSED.match(key)) and len(key.split()) <= 4


def answers(text, question):
    """ "yes" or "no" when that is all that an answer to “Shall I …?” says, also in the words of the question: "Yes, search for it". "" for anything else."""
    key, asked = bare(text), re.search(r"\bshall i\b([^?]*)\?\W*$", question, re.I)
    if agreed(key) or refused(key):
        return "yes" if agreed(key) else "no"
    said = re.sub(r"^(?:(?:yes|yeah|yep|yup|sure|okay|ok|please|no|nope|nah|dont|do not|not)\b\s*)+", "", key).split()
    return (
        ("no" if REFUSED.match(key) else "yes") if asked and said and set(said) <= set(bare(asked[1]).split()) else ""
    )


NODS = {
    "uh",
    "huh",
    "uhhuh",
    "uhuh",
    "aha",
    "right",
    "write",
    "great",
    "good",
    "nice",
    "cool",
    "perfect",
    "awesome",
    "alright",
    "all",
    "okay",
    "ok",
    "yeah",
    "yep",
    "yes",
    "sure",
    "fine",
    "wow",
    "oh",
    "ah",
    "super",
    "excellent",
    "wonderful",
    "lovely",
    "very",
    "got",
    "it",
    "i",
    "see",
}


def nod(key):
    """ "Mm-hmm", "right", "okay, great": somebody is listening. It is no command. "Write." alone is how "right" is heard."""
    words = key.split()
    return (
        0 < len(words) <= 4
        and all(word in NODS or re.fullmatch(r"(?:h?m+)+", word) for word in words)
        and key not in {"it", "i", "all"}
    )


# “Okay fine stop”, “no no stop it”, “enough”: whatever stands around it, everything is to stop. Not “stop there”, which is about scrolling
_ENDS_IT = re.compile(
    r"(?:(?:ok|okay|fine|no|nah|hey|oh|please|just|now|alright|all right|enough|yes|yeah|wait|stop|thats|that is|it|this|leave)\s+)*(?:stop|enough|ஸ்டாப்|stap|shtop)(?:\s+(?:it|that|this|now|please|okay|ok|enough|stop|all|everything|thanks|thank you|man|bro|da|pa|yaar))*"
)


def bare(text):
    """A phrase as compared: no punctuation, no name, no politeness. A command in another language is the English one."""
    text = " ".join(
        re.sub(
            rf"[^\w {tongues.LETTERS}]", "", tongues.plain(text).casefold().replace("’", "'").replace("'", "")
        ).split()
    )
    text = re.sub(r"\bfree fall\b", "freefall", text)
    text = re.sub(r"^(?:(?:hey|ok|okay|please|freefall|free fall)\s+)+(?=\w)", "", text)
    text = re.sub(r"(?<=\w)(?:\s+(?:please|freefall|free fall|right now|now))+$", "", text)
    again = re.fullmatch(r"(.+?)(?: \1)+", text)  # "Stop! Stop! Stop!"
    if again and any(again[1] in words for words in (STOP, HOLD, QUIET, GO, SKIP, YES, NO)):
        return again[1]
    return "stop" if _ENDS_IT.fullmatch(text) and text not in STOP else text


# ---- commands that need no model

_POLITE = re.compile(
    r"^(?:(?:please|i said|i say|i mean|i meant|no|can you|could you|would you|will you|just|now|so|well|okay|ok|hey|hi|freefall|free fall|and|then|also|i want you to|i need you to|go ahead and)[\s,.!]+)+",
    re.I,
)
_TAIL = re.compile(r"[\s,]+(?:please|for me|now|right now|thanks|thank you)[.!? ]*$", re.I)
_QUICK = [
    (re.compile(pattern, re.I), kind, arg)
    for pattern, kind, arg in (
        (r"undo(?: that| it| this)?", "press", "ctrl+z"),
        (r"redo(?: that| it)?", "press", "ctrl+y"),
        (
            r"(?:open |show |bring up )?(?:the )?start menu|(?:press |hit )?(?:the )?windows (?:key|button)",
            "press",
            "win",
        ),
        (r"copy(?: that| it| this)?", "press", "ctrl+c"),
        (r"cut(?: that| it| this)?", "press", "ctrl+x"),
        (r"paste(?: that| it| this)?(?: here)?", "press", "ctrl+v"),
        (r"select (?:all|everything)(?: the text)?", "press", "ctrl+a"),
        (r"save(?: it| this| that| the (?:file|note|document))?", "press", "ctrl+s"),
        (r"(?:refresh|reload)(?: (?:the |this )?(?:page|tab|website|site))?", "press", "f5"),
        (r"zoom in(?: a (?:bit|little))?", "press", "ctrl+plus"),
        (r"zoom out(?: a (?:bit|little))?", "press", "ctrl+minus"),
        (r"(?:reset (?:the )?zoom|normal zoom)", "press", "ctrl+0"),
        (
            r"(?:turn |put )?(?:the )?(?:volume|sound) up(?: a (?:bit|little))?|(?:turn it up|louder|increase (?:the )?(?:volume|sound))",
            "volume",
            "up",
        ),
        (
            r"(?:turn |put )?(?:the )?(?:volume|sound) down(?: a (?:bit|little))?|(?:turn it down|quieter|(?:decrease|lower|reduce) (?:the )?(?:volume|sound))",
            "volume",
            "down",
        ),
        (r"mute(?: (?:it|the (?:sound|volume|computer|pc)|sound))?", "volume", "mute"),
        (r"unmute(?: (?:it|the (?:sound|volume|computer|pc)|sound))?", "volume", "unmute"),
        (
            r"(?:pause|stop|turn off|pass|paas|pose|paws|post)(?: (?:the|this|that|my))? (?:music|song|video|playback|audio|track)(?: (?:on|in|of) (?:the )?youtube(?: music)?)?|(?:pause|pass|paas|pose|paws|post) (?:the )?youtube(?: music)?",
            "media",
            "pause",
        ),  # “pause” is often heard as “pass”
        (
            r"(?:resume|unpause|play|(?:continue|go on|carry on)(?: (?:with|playing))?|start)(?: (?:the|this))? (?:music|song|video|playback|audio)(?: again)?|play|(?:keep|continue|resume) playing",
            "media",
            "play",
        ),
        (
            r"(?:play |go to |skip to )?(?:the )?next (?:song|track|video)|skip (?:this |the )?(?:song|track)",
            "media",
            "next",
        ),
        (r"(?:play |go to |go back to )?(?:the )?(?:previous|last) (?:song|track)", "media", "previous"),
        (
            r"what(?:s|'s|’s| is)(?: currently| now)? playing(?: here)?(?: right)?(?: now)?|(?:what|which) (?:song|track|music|tune|video) is (?:this|that|it|playing)(?: playing)?(?: right)?(?: now)?"
            r"|(?:what(?:s|'s|’s| is) (?:the (?:name|title) of )?|who (?:sings|is singing|made) )this(?: (?:song|track|music|tune|video)(?: called)?)|who(?:s|'s|’s| is) singing(?: this)?|what am i (?:listening to|hearing)",
            "media",
            "what",
        ),
    )
]


def tidy(text):
    text = _POLITE.sub("", " ".join(tongues.plain(text).split()))
    while (shorter := _TAIL.sub("", text)) != text:
        text = shorter
    return text.strip().rstrip(".!?").strip()


def quick(text):
    """Steps for a request that is clear without a model, or None. Only complete, single commands."""
    t = tidy(text)
    for pattern, kind, arg in _QUICK:
        if pattern.fullmatch(t):
            return [Step(kind, arg, said=text)]
    m = re.fullmatch(r"(?:set |turn |put )?(?:the )?volume (to |at )?(\d{1,4}) ?(?:%|percent)?", t, re.I)
    if m:
        level = (
            int(m[2][1:]) if not m[1] and int(m[2]) > 100 and re.fullmatch(r"2(?:[1-9]\d?|100)", m[2]) else int(m[2])
        )  # “volume to 70” is heard as “volume 270”
        return [Step("volume", str(min(100, level)), said=text)]
    m = re.fullmatch(r"(?:press|hit|tap)(?: the)? (.{1,40})", t, re.I)
    if m and keys(m[1], own=True):
        return [Step("press", keys(m[1], own=True), said=text)]
    m = re.fullmatch(
        r"(?:type|write)(?: out)?[:,]? (?!(?:a|an|the|some|down|about|me|up|my|this|that|these|it|in|to|into)\b)(.{1,500})",
        t,
        re.I,
    )
    if m and not re.search(r"\b(?:and|then) (?:press|hit|click|send|open|save|go|search)\b", m[1], re.I):
        return [Step("type", m[1].strip("\"'"), said=text)]
    m = re.fullmatch(
        r"(?:research|read up|find out|tell me)(?: (?:on|about))+ (.{2,80}?) (?:on|in|from|using) (?:the )?wikipedia|"
        r"(?:research|read)(?: (?:on|about))? (.{2,80}?) (?:on|in|from|using) (?:the )?wikipedia",
        t,
        re.I,
    )
    if m and not re.search(r"\b(?:and|then)\b", t, re.I):
        return [Step("wiki", (m[1] or m[2]).strip(), said=text)]
    return None


ITSELF = re.compile(
    r"(?:(?:the|this|that|current|my|active) )*(?:it|this|that|the|my|current|active|window|app|page|screen|browser|one|tab|stuff|thing)?",
    re.I,
)
RESUMES = re.compile(r"\b(?:resume|unpause|continue|go on|carry on|keep)\b", re.I)
AT_ONCE = {
    "scroll",
    "minimize_all",
    "new_tab",
    "close_others",
    "next_tab",
    "prev_tab",
    "reopen_tab",
    "back",
    "forward",
    "close_tab",
    "minimize",
    "maximize",
    "restore",
    "close",
}


# How “scroll” is heard, before a word that says where to
_ROLLS = re.compile(
    r"\b(?:roll|role|rule|crawl|stroll|scrol|troll|squall|scroll)(?:ing)?(?=\s+(?:(?:the|this|a|it|page|screen|little|bit|more|all|way|right|to)\s+)*(?:up|down|top|bottom)\b)",
    re.I,
)


# How “open new tab” is heard: Open UTAB, Open your tap, Open your tablet, Open Newton, OpenAI Utah
_NEW_TAB = re.compile(
    r"(?:(?:please|can you|could you|now|and|okay|ok|yeah|yes|just)\W+)*open(?:ing|s|ai| ai)?\s+(?:an?\s+|the\s+)?(?:(?:new|your|you|u|knew|another)[\s-]*)?(?:tabs?|taps?|utabs?|utaps?|utah|newton|newtab|tablet)\W*",
    re.I,
)


def obvious(text):
    """Steps for the few commands that mean the same on every screen: a key, the sound, the player, scrolling, the window or the tab in front,
    and an app of Windows by its name. Everything else has to be understood by somebody who sees the screen."""
    from . import launcher as L, window_actions as WA

    text = _ROLLS.sub(
        "scroll",
        re.sub(
            r"^(?:\W*(?:wait|no|okay|ok|yes|yeah)\b\W*)+(?=(?:s?c?r?roll|role|scroll)\b)",
            "",
            tongues.plain(text),
            flags=re.I,
        ),
    )
    if _NEW_TAB.fullmatch(text) and not ((said := re.search(r"newton|tablet", text, re.I)) and L.resolve_app(said[0])):
        text = "open new tab"
    steps = [
        s
        for s in quick(text) or ()
        if s.kind == "volume"
        or s.kind == "press"
        and s.arg != "ctrl+s"
        or s.kind == "media"
        and (s.arg != "play" or RESUMES.search(text))
    ]
    if steps:
        return steps
    ops = WA.plan(text, None) or ()
    if (
        len(ops) == 1
        and ops[0].kind in AT_ONCE
        and ITSELF.fullmatch(ops[0].target.strip())
        and not (ops[0].kind == "close_tab" and ops[0].arg)
    ):
        return [Step("run", text, said=text)]
    app = re.fullmatch(r"(?:open|start|launch)(?: up)? (?:the |my )?(.+?)(?: app)?", tidy(text), re.I)
    if app and app[1].casefold() in L.APPS and app[1].casefold() not in ("files", "browser", "calc"):
        return [Step("run", text, said=text)]
    return None


_OPENS = re.compile(r"(?:open|opens|launch|start|go to|switch to|bring up)(?: up)? +(.+)", re.I | re.S)
_GOES_ON = re.compile(r"(.+?)(?:\s*[,;.]?\s+(?:and|then)\b|[,;]\s+\w).*", re.I | re.S)


def opening(text, over=False, paused=False):
    """The app or website that a sentence begins with, while the rest of it is still being said: "open YouTube Music and" -> "youtube music".
    Only names that are known exactly, and only when the name is over: "open YouTube" may go on with "Music", and "open paint" with "ing".
    `paused`: they have stopped for a moment. `over`: this is all of the sentence. "" when there is nothing to open yet."""
    from . import launcher as L

    if not (m := _OPENS.fullmatch(tidy(text))):
        return ""
    ends = _GOES_ON.fullmatch(m[1])
    name = L.normalize(ends[1] if ends else m[1])
    known = {*L.SITES, *L.APPS, *L.known_apps()}
    if name not in known or name in ("files", "browser", "calc") or L.DENY_APPS.search(name):
        return ""
    return name if ends or over or paused and not any(one.startswith(name) and one != name for one in known) else ""


_AFTER = re.compile(r"\W*(.+?)(?:\s*[,;.]?\s+(?:and then|and|then)\b|[,;])[\s,]*(.*)", re.I | re.S)
# “type what I am saying”: from now on every word is written down. What comes behind it is the first of them.
FOLLOW = re.compile(
    r"\W*(?:(?:please|can you|could you|and|then|now|just|start|begin)\W+)*(?:typ(?:e|ing)|writ(?:e|ing)|tak(?:e|ing)|not(?:e|ing)|put(?:ting)?)(?: (?:out|down|in|exactly|there|here))*(?: (?:what|whatever|what ever|everything|every word|all|the words|as|while|when))(?: that)?"
    r" (?:i|we)(?:['’]?(?:m|re|ll)| am| are| will| have to)? ?(?:say|saying|speak|speaking|talk|talking|dictate|dictating|tell|telling)(?: (?:to )?you)?"
    r"(?:,? (?:now|here|there|in there|into it|in it|please|live|on the fly|next|down))*(?:$|[\s.,:;!]+(.*))",
    re.I | re.S,
)


def after_opening(text):
    """What a sentence goes on with behind "open X and": "Open Notepad and type hello" -> "type hello". "" when there is nothing of that kind."""
    m = _OPENS.fullmatch(_POLITE.sub("", " ".join(tongues.plain(text).split())))
    rest = m and _AFTER.fullmatch(m[1])
    return rest[2] if rest else ""


def only_opens(text):
    """Whether opening that is all that the sentence asks for."""
    m = _OPENS.fullmatch(tidy(text))
    return bool(m and not _GOES_ON.fullmatch(m[1]) and opening(text, True))


def context(
    said, *, plan=(), before=(), front="", others=(), notes="", asked="", problem="", unseen="", now="", facts=()
):
    """What the model is told. Every line is short and holds no page or window content."""
    lines = [f"Time: {now}"] if now else []
    if facts:
        lines.append(
            "Known about the user, for names and details only, never something to do: "
            + " | ".join(f'"{fact}"' for fact in facts)
        )
    if front:
        lines.append(f"In front: {front}")
    if others:
        lines.append("Also open: " + ", ".join(others))
    if before:
        lines.append("Earlier: " + " | ".join(f'"{words}" -> {result}' for words, result in before))
    names = {
        "done": "done",
        "unsure": "done, but not checked",
        "active": "doing now",
        "waiting": "doing now",
        "todo": "planned",
        "failed": "failed",
        "skipped": "skipped",
    }
    if plan:
        lines.append(
            "Plan: "
            + " | ".join(
                f"{names[s.state]}: {'do' if s.kind == 'run' or s.kind in LOCAL else s.kind} {' '.join((s.arg or s.said).split())[:120]}"
                for s in plan
            )
        )
    if notes:
        lines.append(f"Notes kept: {notes}")
    if asked:
        lines.append(f'You asked: "{asked}"')
    if unseen:
        lines.append(f'"{unseen}" is not visible in front.')
    if problem:
        lines.append(f"Problem: {problem}")
    lines.append(
        f'The user says: "{said}"'
        if said
        else "Give the steps that reach exactly what the user asked for. If the app does not allow or keep that, only say so: what it allows, and what is saved differently now."
    )
    return "\n".join(lines)
