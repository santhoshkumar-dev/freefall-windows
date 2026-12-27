"""Carries out a task inside apps: looks, acts, checks what happened, and finds another way when something fails.

The model gets the names of the controls as text (listed.py), and a picture of the window only when names are not
enough. It answers with all the actions that are possible there. Every click and key goes through the same checks
as elsewhere. "Done" counts only after a second look by somebody who did not do the work.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from types import SimpleNamespace

from . import consent
from .intent import act, read_only, strong
from .listed import (
    LINK,
    _inside,
    fits,
    recipient,
    brief,
    overtaken,
    rivals,
    BROWSERS,
    BUTTON,
    CELL,
    DOC,
    FIELDS,
    HINT,
    MENU,
    OPTION,
    PRESS,
    ROW,
    SPLIT,
    TAB,
    TEXT,
    TIPS,
    TREE,
    WRITING,
    addressed,
    again,
    heading,
    meant,
    named,
    news,
    numbers,
    only_a_clock,
    parse,
    private,
    public,
    question,
    shortlist,
    together,
    written,
)
from .cloud_drive import HIDDEN, masked, safe_context, secret, theirs, without_codes
from .steps import Hands

TURNS = 40  # questions for one task
EFFORT = ("low", "medium", "high")  # how long the model may think: longer after trouble
AGAIN = "again"  # the rest of an answer no longer fits the screen: look and ask anew
MESSAGE = re.compile(
    r"\b(?:messages?|reply|comments?|chat|post|status|compose|say something|write a|e-?mail body|body)\b", re.I
)
REWRITE = re.compile(
    r"\b(?:replace|rewrite|overwrite|clear|empty|delete|remove|instead|start over|from scratch|only|change|translate|shorten|correct|fix)\b",
    re.I,
)
LEFT = re.compile(
    r"\b(?:can(?:no|['’]?)t|could(?: no|n['’]?)t|unable|still (?:need|have) to|remaining|the rest|left to do|updated (?:list|controls))\b",
    re.I,
)
TOOLBAR = re.compile(
    r"\b(?:address|bookmarks?|favou?rites?|downloads?|extensions?|browser|history|permissions?|allow|block|print|zoom|translate)\b",
    re.I,
)
NOTE = re.compile(
    r"\b(?:my|the|this|that|existing|last) (?:note|notes|text|document|file)\b", re.I
)  # one that is there already
# What could be lost. A word of the task covers only its own line: whoever asks to delete has not agreed to replacing.
LOSES = [
    re.compile(words, re.I)
    for words in (
        r"\b(?:replac\w*|overwrit\w+|already exists|ersetzen|remplacer|reemplazar)\b",
        r"\b(?:don.?t save|discard|los[et]|unsaved|nicht speichern|no guardar)\b",
        r"\b(?:eras\w+|delet\w+|remov\w+|wipe|recycle bin|löschen|supprimer|eliminar|borrar)\b",
        r"\buninstall\w*",
        r"\b(?:permanent\w*|undone|for good|forever)\b",
    )
]
ASKS = re.compile(
    r"(?:(?:is|are|was|were|does|did|has|am|any)|(?:do|have) (?:i|we|you|they|any)|check (?:if|whether)|find out)\b",
    re.I,
)
ALSO = re.compile(
    r"\b(?:and|then|,)\s+(?:please |then |also )?(?:answer|reply|send|write|add|create|make|put|save|book|order|buy|pay|post|delete|remove|move|archive|open|close|turn|set|change|tell|forward|copy)\b",
    re.I,
)
COMMIT = re.compile(
    r"(?:save|send|submit|create|add|book|order|buy|pay|post|publish|upload|delete|remove|apply|confirm)\b", re.I
)
GRANTS = re.compile(
    r"(?:allow|authori[sz]e|grant|agree|accept|install|run anyway|keep anyway|subscribe|save password|sign out|log ?out|unsubscribe|leave (?:the )?(?:group|channel|team|server|chat)|"
    r"(?:block|report) (?:this )?(?:user|contact|person|sender|number|account)|clear (?:all|everything|history|data|browsing data|chat)|cancel (?:the |my |your )?(?:subscription|order|booking|reservation|appointment|membership|plan))\b",
    re.I,
)
BIN = re.compile(r"\b(?:recycle bin|trash|bin|deleted items|papierkorb|corbeille|papelera)\b", re.I)
YES = re.compile(
    r"(?:yes|ok(?:ay)?|continue|proceed|leave|start|apply|accept|allow|confirm|ja|weiter|oui|s[ií])\b", re.I
)
SEND = re.compile(r"\b(?:send|reply|senden|absenden|abschicken|envoyer|enviar)\b", re.I)
PUBLIC = re.compile(
    r"(?:reply|comment|add (?:a )?comment|forward|invite|share|kommentieren|commenter|comentar)\b", re.I
)  # sends only when something was written
HANDS_IN = re.compile(
    r"(?:send|submit|pay|buy|place|post|publish|transfer|senden|absenden|bezahlen|kaufen|envoyer|payer|enviar|pagar|comprar)\b",
    re.I,
)
ADDS = re.compile(
    r"(?:add|create|book|order|buy|pay|post|publish|submit|send)\b", re.I
)  # done twice, it is there twice
# These mean something that is there already. It is never made first, only to tick it off then.
THERE = re.compile(
    r"\W*(?:please |can you |could you )*(?:(?:un)?tick\b|uncheck\b|(?:check|cross)\b(?: [\w“”\"'’-]+){0,8}? off\b|check off\b|mark\b.{1,80}\bas (?:done|complete|completed|finished)\b)"
    r"(?!.*\b(?:add|create|new|make|put|write|type|enter|note|insert|say|tell|send|reply|fill|invite|schedule|instead)\b)",
    re.I | re.S,
)
AWAY = re.compile(
    r"(?:not now|no,? thanks|maybe later|later|remind me later|skip(?: for now)?|dismiss|got it|close|decline|reject(?: all)?)$",
    re.I,
)  # buttons of a message that lies over a page
TAKEN = "There is already a file with that name in that folder. Say “replace it”, “skip it” or “keep both”."
CUTS = re.compile(r'^click "(?:cut|paste)"|^press ctrl\+[xv]\b|^Not done: it was cut', re.I)
FAILED = re.compile(r"that did not work|nothing on the screen changed|had come up")
SHOWS = re.compile(r"(?:new|gone|now): |another page")  # news that tell what a click did
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
MAKES = re.compile(r"(?:add|new|create)\b", re.I)
# The app or Windows says no to this very thing. Another try could only get round that by changing something that nobody named.
REFUSED = re.compile(
    r"\b(?:already (?:exists?|taken|used|in use|a (?:file|folder|note|event))|(?:is|was) (?:already )?taken|in use by|(?:is|still) open in|being used|outside (?:the |its |of )?\w* ?hours)\b",
    re.I,
)
SEEKS = re.compile(
    r"\b(?:search|find|filter|address (?:and search )?bar|go to|such\w*|cherch\w*|recherch\w*|busc\w*)\b", re.I
)
RECEIVER = re.compile(r"\W*(?:to|cc|bcc|subject|recipients?|an|betreff|à|para|asunto|objet)\W*", re.I)
SIGN_IN = re.compile(
    r"\b(?:sign ?in|log ?in|log ?on|anmelden|einloggen|se connecter|connexion|iniciar sesi[oó]n)\b", re.I
)
# No other way leads around these: a page that is only for those who have an account there.
WALL = re.compile(
    r"\b(?:requir\w+|needs?|wants?|demands?|asks?(?: \w+)? (?:for|to)|must|have to|has to|need to|without|behind|only for)\b.{0,40}\b(?:accounts?|sign(?:ed|ing)?[ -]?(?:in|up)|log(?:ged|ging)?[ -]?(?:in|on)|register(?:ed|ing)?|subscri\w+|membership|paywall)\b",
    re.I,
)
LOG_IN = "This page wants you to sign in. Say “log me in”, or do it and say “continue”."


def worded(task, said="", whole=True):
    """The task as the planner put it, with the user's own words beside it, so that nothing gets lost on the way."""
    if not said or said.strip(" .").casefold() == task.strip(" .").casefold():
        return task
    return task + (
        f'\nIn the user\'s own words, all of it is to be done: "{said}"'
        if whole
        else f'\nThis is one part of what the user said, the rest is done by others: "{said}"'
    )


def proof_of(words, rows, seen="", what=""):
    """Whether these words speak of something that is in the list, or was in what was seen before. `what` has to be proved:
    “Milk -> checkbox shown” is enough when there is a Milk."""

    def plain(text):
        return (
            str(text or "").replace("’", "'").replace("‘", "'")
        )  # the model writes o’clock where the page says o'clock

    words, seen, what, rows = (
        plain(words),
        plain(seen),
        plain(what),
        [dict(r, title=plain(r["title"]), value=plain(r.get("value"))) for r in rows],
    )
    if any(r["title"].casefold() == what.strip(' "“”').casefold() for r in rows) and re.search(
        r"\b(?:shown|there|listed|visible|on|off|selected)\b", words, re.I
    ):
        words += " " + what
    words, seen = words.casefold(), seen.casefold()
    if re.search(r"\b(?:missing|wrong|not shown|not visible|cannot be seen)\b", words):
        return False
    if re.search(r"\b(?:not there|not listed|no longer|not on)\b", words) and any(
        r["title"].casefold() == what.strip(' "“”').casefold() for r in rows
    ):
        return False  # it is there still
    if number := re.fullmatch(r"\W*(\d+)\W*", words):
        return 0 < int(number[1]) <= len(rows) and not (
            rows[int(number[1]) - 1]["kind"] in (BUTTON, SPLIT, MENU)
            and COMMIT.match(rows[int(number[1]) - 1]["title"])
        )
    # That there is a button "Save" says nothing about whether something was saved.
    names = [r["title"] for r in rows if not (r["kind"] in (BUTTON, SPLIT, MENU) and COMMIT.match(r["title"]))]
    names += [
        m[2]
        for m in re.finditer(r"(?m)^(?:- )?(menu item|[a-z]+) (.+?)(?: = \".*| \(.*| \[.*)?$", seen)
        if not (m[1] in ("button", "menu item") and COMMIT.match(m[2]))
    ]
    names += [
        text
        for kind, text in re.findall(r'(\w+ )?"([^"\n]+)"', seen)
        if not (kind in ("button ", "item ") and COMMIT.match(text))
    ]
    names += [text for part in re.findall(r"gone: ([^;\n]*)", seen) for text in re.findall(r'"([^"]+)"', part)]
    held = seen + "\n".join(str(r.get("value") or "") for r in rows).casefold()
    starts = {" ".join(name.casefold().split()[:2]) for name in names if len(name.split()) > 1 and len(name) > 5}
    return (
        any(len(name) > 2 and re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", words) for name in names)
        or any(re.search(r"(?<!\w)" + re.escape(start) + r"(?!\w)", words) for start in starts)
        or any(
            " ".join(text.split()) in " ".join(held.split()) for text in re.findall(r"[\"“]([^\"”]{3,})[\"”]", words)
        )
    )


GOES = re.compile(
    r"(?:drafts?|inbox|outbox|sent(?: items| mail)?|all(?: (?:mails?|items|notes|files|tasks|events|lists|photos|messages|chats|products|orders))?|history|(?:my )?(?:orders|bookings|events|tasks|files|notes|lists|cart)|back|next|previous|home|refresh|reload|menu|"
    r"(?:show|view|see|open)\b.*|today|day|week|month|calendar|downloads|entwürfe|zurück|weiter|posteingang|gesendet.*)",
    re.I,
)
CHANGES = re.compile(
    r"(?:resend|check ?out|unfollow|rsvp|request|report|block|remind|restore|undo|redo|archive|decline|accept|call|clear|empty|log ?out|sign ?out|log ?in|sign ?in|unsubscribe|subscribe|cancel|follow|join|leave|like|mark|move|speichern|löschen|senden|hinzufügen)\b",
    re.I,
)


def looks(row):
    """Whether a click there only shows something: it goes to another page, and nothing is changed."""
    if row.get("togglable"):
        return False
    return (
        row["kind"] in (ROW, CELL, TREE, TAB)
        or row["kind"] == LINK
        and not CHANGES.match(row["title"])
        or row["kind"] in (BUTTON, SPLIT, MENU)
        and bool(GOES.fullmatch(row["title"].strip()))
    )


def squeezed(text):
    """“12:00 PM” and “12:00pm” are the same choice."""
    return "".join(str(text or "").casefold().split())


def choice(want, offers):
    """Which of these names is meant: the same one, else the only one that begins with it, as “2:30am (1 hr)” for “2:30am”. "" when none is."""
    want = squeezed(want)
    if same := next((one for one in offers if squeezed(one) == want), ""):
        return same
    longer = {one for one in offers if want and re.match(re.escape(want) + r"(?!\w)(?![.,:]\d)", squeezed(one))}
    return longer.pop() if len(longer) == 1 else ""


class Agent(Hands):
    QUALITY = 85  # of the pictures that are sent

    def __init__(
        self,
        emit,
        stopped,
        *,
        ask,
        confirm,
        apps,
        task,
        ui_pid=0,
        focus_hwnd=0,
        flight=None,
        stale_diff=30.0,
        named_apps=(),
        auto=False,
        memo=None,
    ):
        super().__init__(emit, stopped, ui_pid=ui_pid, focus_hwnd=focus_hwnd, named_apps=named_apps)
        self.ask, self.confirm, self.apps, self.task = ask, confirm, {a.lower() for a in apps}, task
        self.flight, self.stale_diff, self.auto_verified = flight, stale_diff, auto
        memo = memo or {}  # how far an earlier try of this task got
        self.story, self.facts = list(memo.get("story", ())), list(memo.get("facts", ()))
        self.asks = self.count = 0
        self.doubts = self.eyes = self.strangers = self.waits = 0
        self.trouble = memo.get("trouble", 0)
        self.stuck = -1  # how much was done when the model last said that it cannot be done
        self.places, self.dead = Counter(), Counter()  # how often this screen was seen; clicks without effect
        self.hung = False  # it had to be waited for the app
        self.slow = False  # whether the app was silent after the last action
        self.found = ""  # what the last check of the result found wrong
        self.typed, self.taken, self.saw = (
            {},
            set(),
            [],
        )  # texts in fields; texts that were saved or sent; what the actions did
        self.given = Counter()  # what was saved, sent, paid or deleted, with the texts that were in the fields then
        self.sent = {
            name
            for line in self.story
            for name in re.findall(
                r'^(?:click|double|press \S+ (?:in|on)) "([^"]*)": (?!refused|not done|that did not work)', line
            )
        }
        self.hinted = 0
        self.silent = Counter()  # forms that were handed in without any sign
        self.unsure = set(memo.get("silent", ()))  # the buttons of such forms, also from an earlier try
        self.kept_in = ""  # the folder of the last file that was saved
        self.warned = set()  # chats that were refused once because they are not the one that was named
        self.known, self.sought = {}, False
        self.asked_again = False
        self.worked = set()  # what had worked when a check said that the result is not right
        self.saying, self.cursor, self.options = "", "", []
        self.been, self.acted = {}, 0.0  # windows of this task by name; when something was last clicked or pressed
        self.here_now = self.left = None  # (window, title, name, text) of this page; name and text of the one before
        self.secure = None, 0.0, False  # which list was looked at for a password field, when, and the answer
        self.pages = {}  # name and text of every page of this task, as it was last seen
        self.clicked = {}  # what came of the last click: whether it was done, and why not

    def work(self, seconds=600):
        from .router import _Stopped, _Unexpected
        from . import winutil as wu

        try:
            result = self._work(time.monotonic() + seconds)
        except _Stopped:
            wu.release_modifiers()
            result = dict(status="stopped", summary="Stopped.")
        except _Unexpected as problem:
            wu.release_modifiers()
            result = self.fail(str(problem)[:1].upper() + str(problem)[1:] + ".")
            if getattr(problem, "sign_in", False):
                result = dict(status="asked", summary=LOG_IN)  # the step waits, and goes on where it was
        if (
            self.kept_in
            and result["status"] in ("done", "unverified")
            and self.kept_in.casefold() not in result["summary"].casefold()
        ):
            result["summary"] = result["summary"].rstrip() + f" It is in the folder {self.kept_in}."
        result.update(asks=self.asks, actions=self.count, facts=self.facts, story=self.past())
        return result

    sees = False  # it can have a picture whenever it wants one

    @property
    def level(self):
        """0: names are enough. After trouble it looks at a picture as well, and thinks longer."""
        return min(2, self.trouble // 2)

    def tell(self, line, good=True):
        """One line of the story that every later question carries."""
        self.story.append(line)
        self.trouble += not good

    def _work(self, end):
        seen = {}
        for turn in range(TURNS):
            win, rows = self.look(first=not turn)
            if not self.belongs(win):
                continue
            self._check()
            if (
                win.exe.lower() == "explorer.exe"
                and all(any(r["title"].startswith(start) for r in rows) for start in ("Replace the file", "Skip"))
                and not re.search(r"\b(?:replac\w*|overwrit\w*|skip|both|user answered)\b", self.task, re.I)
            ):
                return dict(status="asked", summary=TAKEN)
            if (
                self.story
                and FAILED.search(self.story[-1])
                and (
                    away := next(
                        (r["title"] for r in rows if r["kind"] == BUTTON and AWAY.match(r["title"].strip())), ""
                    )
                )
                and ("away", away) not in self.warned
            ):
                self.warned.add(("away", away))
                self.story.append(
                    f"“{away}” is on the screen. A message may lie over the page, so that nothing else can be clicked. If so, deal with it first"
                )
            if self.refuses(win, rows):
                continue
            self.turned(win, rows)
            self.spot = (
                win.exe,
                frozenset((r["kind"], re.sub(r"\d+", "", r["title"]), r["selected"], r.get("toggle")) for r in rows),
            )  # no clock, no typed text
            self.places[self.spot] += 1
            if self.places[self.spot] == 1:
                self.trouble = max(0, self.trouble - 1)
            elif self.places[self.spot] > 3:
                self.trouble += 1
            view = self.picture(win, rows) if self.eyes or self.level or len(rows) < 3 else None
            self.eyes = max(0, self.eyes - 1)
            reply = self.put_question(win, rows, view, hint=HINT if self.level else "")
            orders = parse(reply)
            if not [o for o in orders if o.verb != "now"]:
                self.tell("Your answer had no usable line", False)
                if self.trouble >= 6:
                    break
                continue
            key = tuple((o.verb, o.n, o.name, o.text, o.at) for o in orders if o.verb != "now"), written(rows)
            if self.asked_again:
                self.asked_again = False
                seen.pop(key, None)
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1 and orders[-1].verb != "wait":
                self.trouble += 2  # the same answer to the same screen
                if self.trouble >= 6 or seen[key] > 3:
                    return self.give_up("The same steps led to the same screen again and again.")
            result = self.carry(orders, win, rows, view)
            self.progress()
            if result and result["status"] == "done" and (self.count or not self.only_asks()):
                why = self.doubt(result["summary"])
                if why is None and self.count and not self.sought:
                    self.sought = True
                    self.story.append(
                        "All of that is carried out, but this screen does not prove it. Go where the result shows, read it there and write done. Change nothing"
                    )
                    continue
                if why is None:
                    return dict(
                        status="unverified",
                        summary=result["summary"].rstrip(".") + ". I could not check that on the screen.",
                    )
                if why:
                    self.doubts += 1
                    self.found = why
                    self.tell(
                        f"Somebody checked your work and says: {why.rstrip('.')}. Look whether that is true. If it is, put it right, else write done again",
                        False,
                    )
                    self.worked = {given for given, n in self.given.items() if n and given[0] not in self.unsure}
                    self.trouble, self.sought = 2, False  # now it pays to think longer, and to see the window
                    if self.doubts > 2:
                        return dict(
                            status="unverified", summary=f"I tried that, but I could not confirm it: {why.rstrip('.')}."
                        )
                    continue
            if result:
                return result
            if self.trouble >= 6:
                return self.give_up("Nothing I tried there worked.")
            if time.monotonic() > end:
                break
        return self.give_up("That took too long.")

    def refuses(self, win, rows):
        """A question about cookies lies over the page: it is answered with no, once for each window. Nobody has to be asked for that."""
        no = (
            consent.refusal(rows)
            if win.exe in BROWSERS and not re.search(r"\b(?:cookies?|consent|banner|privacy)\b", self.task, re.I)
            else None
        )
        if not no or ("cookies", win.hwnd, no["title"]) in self.warned:
            return False
        self.warned.add(("cookies", win.hwnd, no["title"]))
        if not self.press_on(win, no):
            return False
        self.changed(self.sign(win, rows))
        self.story.append(f'A question about cookies lay over the page. It was answered with "{no["title"][:40]}"')
        return True

    def only_asks(self):
        """The user wants to know something, and nothing is to be done."""
        return bool((read_only(self.task) or ASKS.match(self.task)) and not ALSO.search(self.task))

    # ---- asking the model
    def put_question(self, win, rows, view=None, use="act", **more):
        self._check()
        self.asks += 1
        tips = TIPS.get("calculator" if win.title == "Calculator" else win.exe, "")
        if any(r.get("locked") for r in rows):
            tips += (
                " One field here is only for the user and not in the list. If nothing goes on without it, write stuck."
            )
        text = question(
            self.task,
            self.name(win),
            rows,
            self.story,
            self.others(win),
            self.facts,
            title=win.title if win.exe.lower() in self.apps else "",
            before=self.left if use == "act" else None,
            seen=()
            if use == "act"
            else [page for key, page in self.pages.items() if key != (win.hwnd, win.title)][-3:],
            tips=tips.strip() if use == "act" else "",
            picture=bool(view),
            **more,
        )
        reply = self.ask(
            text, use=use, jpeg=view[0] if view else None, effort=EFFORT[self.level] if use == "act" else "low"
        )
        self._check()
        return reply

    def doubt(self, claim):
        """What a second look finds wrong or missing. "" when all is well, None when it cannot be told."""
        view = None
        for _ in range(2):
            win, rows = self.look()
            self.turned(win, rows)
            if not (own := win.exe.lower() in self.apps) and self.back():
                win, rows = self.look()
                own = win.exe.lower() in self.apps
            answer = self.put_question(win, rows if own else [], view, use="check", claim=claim)
            verdict = next(
                filter(
                    None,
                    (
                        re.match(r"\W*(?:verdict\W*)?(yes|no|look|unseen)\b(?!.*->)[\s:.,-]*(.*)", line, re.I)
                        for line in reversed(answer.splitlines())
                    ),
                ),
                None,
            )
            if not verdict or verdict[1].lower() == "look":
                if view or not own or not (view := self.picture(win, rows)):
                    return None
                continue
            if (
                verdict[1].lower() == "unseen"
                or verdict[1].lower() == "yes"
                and not view
                and not self.proven(answer, rows)
            ):
                return None
            if verdict[1].lower() == "yes" and (new := overtaken(claim, self.saw, public(rows))):
                return f"{new}. Say how it is now"
            return (
                ""
                if verdict[1].lower() == "yes"
                else " ".join(verdict[2].split())[:300] or "something of it is missing"
            )

    def proven(self, answer, rows):
        """Whether every part names something that is or was on the screen, or that an action was seen to change. The model may
        put it in its own words, but it cannot make up a name."""
        parts = [
            line.rpartition("->")
            for line in answer.splitlines()
            if "->" in line and not re.match(r"\W*claim\b", line, re.I)
        ]
        return bool(parts) and all(
            proof_of(proof, public(rows), "\n".join(self.saw + [text for _, text in self.pages.values()]), what)
            for what, _, proof in parts
        )

    def give_up(self, why):
        """The end of a task that cannot be done: what is done, what stopped it, what is left to try."""
        from .router import _Unexpected

        if self.sought and self.count:  # it is carried out, only not seen. "failed" would have it done a second time
            return dict(
                status="unverified", summary="I did the steps, but I could not see the result. Please have a look."
            )
        try:
            win, rows = self.look()
            now = written(public(rows)) if win.exe.lower() in self.apps else ""
        except _Unexpected:
            now = ""  # the window is gone. What was done still has to be told
        try:
            text = (
                f"Task: {self.task}\nWhat was tried:\n"
                + "\n".join("- " + line for line in brief(self.past()))
                + (
                    f"\nThe last check of the result found: {self.found}. If the screen shows it otherwise by now, the screen counts"
                    if self.found
                    else ""
                )
            )
            text += (
                (f"\nOn the screen now (only to read):\n{safe_context(now)}" if now else "")
                + f"\nIt stopped because: {why}"
                + (f"\n{style}" if (style := getattr(self, "style", "")) else "")
            )
            why = " ".join(self.ask(text, use="explain", jpeg=None, effort="low").split())[:500] or why
        except _Unexpected:
            pass  # without the model the plain reason has to do
        return dict(status="failed", summary=why)

    def needed(self, name):
        """Whether the task needs an app that it does not name. The answer comes from the request alone: a page cannot talk anybody into it."""
        self.asks += 1
        return (
            self.ask(
                f"The user asked: {self.task}\nThe assistant wants to open: {name[:60]}",
                use="scope",
                jpeg=None,
                effort="none",
            )
            .strip()
            .lower()
            .startswith("yes")
        )

    def wanted(self, name):
        if name not in self.known:
            self.known[name] = self.needed(name)
        return self.known[name]

    def past(self):
        """The story as it leaves this process: it is kept, and given to the next try on its command line."""
        return without_codes(self.story)

    def progress(self):
        self.emit(
            "progress", now=self.saying, story=brief(self.past()), facts=list(self.facts), silent=sorted(self.unsure)
        )

    # ---- windows
    def name(self, win):
        from .window_actions import display_name

        return display_name(win) if hasattr(win, "cls") else win.app

    def belongs(self, win):
        """Whether this window is part of the task. What came up by itself is none of our business: back to where the work is."""
        exe = win.exe.lower()
        if exe not in self.apps and not (
            self.acted and time.monotonic() - self.acted < 8 and self.wanted(self.name(win))
        ):
            from .router import _Unexpected

            self.strangers += 1
            if self.strangers > 3 or not self.back():
                raise _Unexpected(f"{self.name(win)} is in front and does not belong to this task")
            self.story.append("Another app came to the front by itself. The window of the task is in front again")
            return False
        self.apps.add(exe)  # our own click opened it, or it will not go away
        self.been.pop(self.name(win), None)
        self.been[self.name(win)] = win.hwnd  # the last one is the one that is worked in
        return True

    def turned(self, win, rows):
        """Keep what the page before said: a small model writes down too little before it leaves."""
        text = "\n".join(re.sub(r" #\d+(?= |$)", "", line) for line in written(public(rows)).splitlines())[:2500]
        old, self.here_now = self.here_now, (win.hwnd, win.title, self.name(win), text)
        if old and old[:2] != self.here_now[:2]:
            self.left = old[2:]
        self.pages.pop(self.here_now[:2], None)  # the page seen last is the last one
        self.pages[self.here_now[:2]] = self.here_now[2:]

    # ---- one answer
    def carry(self, orders, win, rows, view=None):
        """Do the lines of one answer. A result, or None: look again and ask for more."""
        # `listing` is what the model saw, with the same numbers. `moved`: something was done, so places may be out of date.
        self.t = SimpleNamespace(
            win=win, rows=rows, listing=public(rows), view=view, orders=orders, moved=False, still=False
        )
        for order in orders:
            self._check()
            outcome = getattr(self, "on_" + order.verb)(order)
            if outcome:
                return None if outcome == AGAIN else outcome
        return None

    def on_now(self, order):
        self.saying = order.text[:80]
        self.progress()

    def on_keep(self, order):
        if order.text not in self.facts:
            self.facts = [*self.facts, masked(order.text[:400])][-12:]

    def on_done(self, order):
        t = self.t
        last = next((line for line in reversed(self.story) if CUTS.search(line)), "")
        if (
            re.search(r"cut|ctrl\+x", last, re.I)
            and re.match(r"(?:move|put|sort)\b", self.task, re.I)
            and "cut" not in self.warned
        ):
            self.warned.add("cut")
            self.story.append(
                "Not done: it was cut, but never pasted, so nothing is moved yet. Go to the place where it belongs and press ctrl+v"
            )
            return AGAIN
        if t.moved and LEFT.search(order.text):
            self.story.append("You wrote done although something is left. Go on with the rest")
            return AGAIN
        known = " ".join(
            [
                self.task,
                *self.facts,
                *(f"{r['title']} {r.get('value') or ''}" for r in t.rows),
                *(o.text for o in t.orders if o.verb != "done"),
            ]
        )
        if t.moved and set(numbers(order.text)) - set(numbers(known)):
            self.story.append("All of that is carried out. Now read the result from this list and give it with done")
            return AGAIN
        return AGAIN if t.still else dict(status="done", summary=order.text or "Done.")

    def on_ask(self, order):
        return dict(status="asked", summary=order.text or "What should I do there?")

    def on_stuck(self, order):
        if (
            not self.sees
            and any(r.get("locked") for r in self.t.rows)
            and any(SIGN_IN.search(r["title"]) for r in self.t.rows)
        ):
            return dict(status="asked", summary=LOG_IN)
        if (
            self.level or REFUSED.search(order.text) or WALL.search(order.text) or self.stuck == self.count
        ):  # the last: it said so before, and did nothing since
            return self.give_up(order.text or "I could not do that there.")
        self.stuck = self.count
        self.tell(f"You wrote stuck: {order.text}", False)
        self.trouble = max(2, self.trouble)
        return AGAIN

    def on_look(self, order):
        self.eyes = 3
        if self.t.view:
            self.tell("You have the picture already. Use click at X,Y", False)
        return AGAIN

    def on_wait(self, order):
        self.waits += 1  # 5, 10, 15, 15 seconds: a slow page gets most of a minute
        seconds = 5 * min(self.waits, 3)
        if self.changed(self.sign(self.t.win, self.t.rows), seconds):
            self.waits = 0
        else:
            self.tell(f"waited {seconds} s: nothing changed", self.waits < 3)
            if self.waits > 3:
                return self.give_up("It was still loading after most of a minute.")
        self.places[self.spot] -= self.waits < 3
        return AGAIN

    def on_open(self, order):
        name = order.text
        if (
            not named(name, self.task)
            and name.casefold() not in (b.casefold() for b in self.been)
            and not self.needed(name)
        ):
            self.tell(f"open {name}: refused, that does not belong to the task", False)
            return AGAIN
        if self.t.moved:
            self.turned(*self.look())  # how this page looks when it is left
        exe = self.start(name)
        self.did()
        if exe:
            self.apps.add(exe.lower())
        self.tell(f"open {name}: " + ("it is in front" if exe else "that did not work"), bool(exe))
        return AGAIN

    def on_close(self, order):
        gone = self.shut(self.t.win)
        self.did()
        self.tell("close the window" + ("" if gone else ": it is still there, maybe it asks something"), gone)
        return None if gone else AGAIN

    def on_press(self, order):
        combo = order.text.partition(" x")[0]
        if self.t.moved and combo in ("enter", "space", "ctrl+enter", "alt+s", "delete"):
            self.t.win, self.t.rows = self.look()  # a question may have come up that the last list does not show
            if self.t.win.exe.lower() not in self.apps:
                self.story.append(f"press {order.text}: not done, another app had come up")
                return AGAIN
        self.t.agreed = ""
        if combo in ("enter", "space", "ctrl+enter") and (
            form := next(
                (
                    key[0]
                    for key, n in self.given.items()
                    if n and key[2] and key[0] in self.unsure and key[2] == frozenset(self.typed.items())
                ),
                "",
            )
        ):
            self.tell(
                f'press {order.text}: refused, that could send the same form a second time. "{form[:40]}" may have worked without a sign. Look where it would be listed',
                False,
            )
            return AGAIN
        if refusal := self.enter(combo):
            return refusal
        before, agreed = (self.t.win, self.t.rows), self.t.agreed
        self.hit(combo if agreed else order.text)  # the yes was for one time
        self.did()
        what = self.effect(before)
        if order.text == "ctrl+s" and (name := self.saved()):
            what = f'"{name}" is saved, nothing in it is unsaved' + (f"; {what}" if what else "")
            self.saw.append(what)
        if agreed:
            return self.settled(agreed, before, what)
        self.t.still = not what and order.text not in ("ctrl+s", "ctrl+c", "ctrl+a", "tab")
        self.tell(f"press {order.text}: " + (what or "nothing on the screen changed"), not self.t.still)

    def folder(self):
        from . import winutil as wu

        return wu.dialog_folder(self.t.win)

    def saved(self):
        """The name of the file in Notepad when nothing in it is unsaved: Windows puts a * before the name of one that has changes."""
        for _ in range(8):
            win, _ = self.look()
            if win.exe != "notepad.exe" or " - " not in win.title:
                return ""
            if not win.title.startswith("*"):
                return win.title.rpartition(" - ")[0]
            self.pause(0.15)
        return ""

    def settled(self, doing, before, what):
        """After something that cannot be taken back. When nothing shows that it worked, it is not done a second time: the person looks."""
        what = what or self.effect(before, 5.0)
        if self.story and self.story[-1].startswith(doing):
            self.story.pop()  # the line that was written before, in case the task ends in between
        self.tell(
            f"{doing}: " + (what or "nothing on the screen changed, so it is not sure whether it worked"), bool(what)
        )
        self.progress()
        if not what:
            return dict(
                status="unverified",
                summary=(
                    "I'm not sure it went out."
                    if SEND.search(doing) or doing.startswith("press") and ' in "' in doing
                    else "I'm not sure that worked."
                )
                + " Please look before I try again.",
            )

    def effect(self, before, timeout=1.2, takes=True):
        """What the last click or key did to the screen. "" when nothing. `takes`: a form or chat may have taken the texts that are gone now."""
        since, self.hung = time.monotonic(), False
        self.awake(before[0])
        self.slow = time.monotonic() - since > 1
        if self.slow:
            timeout = max(timeout, 6.0)  # it was silent: what the click did shows only now
        for _ in range(3):
            if not self.changed(self.sign(*before), timeout):
                if self.hung and not self.slow:  # it still answered right after the click, and only then fell silent
                    self.slow, timeout = True, 6.0
                    continue
                return ""
            win, rows = self.look()
            self.slow = self.slow or self.hung
            if win.hwnd != before[0].hwnd or win.title != before[0].title or not only_a_clock(before[1], rows):
                break
            before = win, rows  # only the time went on
        else:
            return ""
        self.kept = time.monotonic(), win, rows
        if win.exe.lower() not in self.apps:
            return "another app is in front now"

        def told(win, rows):
            return (
                f'the window "{win.title[:60]}" is in front now'
                if win.hwnd != before[0].hwnd
                else safe_context(news(public(before[1]), public(rows))) or "something on it moved"
            )

        what = told(win, rows)
        if self.slow:  # it woke up. What it shows first may still be the picture that Windows made of it
            self.pause(0.8)
            for _ in range(2):
                self.kept = None
                win, rows = self.look()
                self.kept, what = (time.monotonic(), win, rows), told(win, rows)
                if SHOWS.match(what) or not self.changed(self.sign(win, rows), 5.0):
                    break
        if (
            SHOWS.match(what) or win.hwnd != before[0].hwnd and not win.title.startswith(before[0].title)
        ):  # Windows shows a picture of a silent app under its old title
            self.slow = False
        self.saw = [*self.saw, what][-12:]
        for name, text in list(self.typed.items()):
            if not any(r["title"] == name and text in str(r.get("value") or "") for r in rows):
                text = self.typed.pop(name)
                if takes:
                    self.taken.add((name, text))
        return what

    def on_here(self, order):
        sums = self.calculator()
        kind, place = ("field", "the calculator") if sums else self.focused(0 if self.painted() else 1.0)
        if sums and not re.fullmatch(r"[\d\s.,+*/×÷()=−-]+", order.text):
            self.tell("type: refused, the calculator only takes numbers and signs", False)
            return AGAIN
        if (
            theirs(place)
            and not self.sees
            or not (
                kind in ("field", "cell", "line")
                or (self.t.view or self.sees)
                and kind not in (("button",) if self.sees else ("button", "secret"))
            )
        ):
            self.tell(
                "type: refused, "
                + ("the user has to do that" if place and kind != "button" else "the cursor is in no field"),
                False,
            )
            return AGAIN
        if self.sought and not sums and not SEEKS.search(place):
            return self.only_look("type")
        self.keys = kind not in ("field", "cell", "secret")
        try:
            good = self.here(order.text) or sums or kind != "field"
        finally:
            self.keys = False
        self.did()
        self.tell(f'type "{order.text[:60]}" where the cursor was' + ("" if good else ": it does not show there"), good)
        return None if good else AGAIN

    def on_select(self, order):
        good = self.mark(self.t.win, order.text)
        self.tell(
            f'select "{order.text[:60]}"'
            + (
                ""
                if good
                else ": these words are not in the text with the cursor. Click into it first, and copy them exactly"
            ),
            good,
        )
        return None if good else AGAIN

    def on_find(self, order):
        found = self.reveal(self.t.win, order.text) or self.hunt(order.text)
        self.did()
        self.tell(
            f'find "{order.text[:60]}"'
            + (f': "{found[:60]}" is on the screen now' if found else ": nothing on this page says that"),
            bool(found),
        )
        return AGAIN

    def hunt(self, words):
        """Go down a long list that gets more lines only while it is scrolled, such as many chats."""
        # Lines below each other. The days of a calendar are not: it would go on for years.
        found = [r for r in self.t.rows if r["kind"] in (ROW, CELL, TREE, OPTION)]
        inner = {
            id(r): [o for o in found if o is not r and o["rect"][2] < r["rect"][2] and _inside(o["rect"], r["rect"])]
            for r in found
        }
        weeks = [
            r
            for r in found
            if len(inner[id(r)]) > 4
            and max(o["rect"][2] for o in inner[id(r)]) - min(o["rect"][2] for o in inner[id(r)]) < 6
        ]
        columns = {id(o) for cells in inner.values() for o in cells} | {id(r) for r in weeks}
        found = [r for r in found if id(r) not in columns]
        lines = max(
            ([r for r in found if abs(r["rect"][0] - one["rect"][0]) < 6] for one in found), key=len, default=[]
        )
        beside = sum(
            any(o is not r and abs(o["rect"][1] - r["rect"][1]) < 6 and o["rect"][0] != r["rect"][0] for o in found)
            for r in lines
        )
        lines = sorted(lines, key=lambda r: r["rect"][1]) if beside * 2 < len(lines) else []
        end, still, down = time.monotonic() + 40, 0, 0
        while len(lines) > 5 and still < 2 and time.monotonic() < end:
            self._check()
            before = self.sign(self.t.win, self.look()[1])
            self.saying = "Looking further down the list"
            self.progress()
            self.plunge(self.t.win, lines[len(lines) // 2])
            down += 1
            still = 0 if self.changed(before) else still + 1
            if found := self.reveal(self.t.win, words):
                return found
        for _ in range(down):  # as it was before
            self._check()
            self.plunge(self.t.win, lines[len(lines) // 2], -1)
        return ""

    def on_read(self, order):
        from . import research

        text = self.text_of(self.t.win)
        if len(text.strip()) < 12:
            self.tell("read: this window hands out no text. Use look", False)
            return AGAIN
        self.asks += 1
        said, lines = research.digest(
            self.ask(research.material(text, order.text, self.name(self.t.win)), use="read", jpeg=None, effort="low")
        )
        self.tell(f"read {order.text[:80]}: " + " | ".join([said, *lines])[:1500])
        return AGAIN

    def on_scroll(self, order):
        row = meant(order, self.t.listing) if order.name or order.n else None
        before = self.sign(self.t.win, self.t.rows)
        self.roll(self.t.win, row, order.text)
        self.did()
        moved = self.changed(before)
        self.tell(f"scroll {order.text}" + ("" if moved else ": this is the end of it"), moved)
        return AGAIN

    def target(self, order):
        """The control that an answer means, or a place in the picture: (row, point). (None, None) when there is none, and the story says why."""
        t, tail = self.t, ""
        if order.at:
            if not t.view:
                self.tell(f"{order.verb} at {order.at[0]},{order.at[1]}: you had no picture. Reply look first", False)
                return None, None
            x, y = (round(edge + pixel / t.view[1]) for edge, pixel in zip(t.win.rect, order.at))
            l, u, r, b = t.win.rect
            under = [
                r_
                for r_ in t.listing
                if r_["kind"] in PRESS
                and r_["rect"][0] <= x < r_["rect"][0] + r_["rect"][2]
                and r_["rect"][1] <= y < r_["rect"][1] + r_["rect"][3]
                and r_["rect"][2] * r_["rect"][3] < 0.2 * (r - l) * (b - u)
            ]
            row = min(under, key=lambda r_: r_["rect"][2] * r_["rect"][3], default=None)
            if not row:
                return None, (x, y)
        else:
            row = meant(order, t.listing)
            if not row:
                at = t.listing[order.n - 1]["title"] if 0 < order.n <= len(t.listing) else ""
                self.tell(
                    f"{order.verb} {order.name[:60] or order.n}: nothing in the list has that name"
                    + (f'. #{order.n} is "{at[:40]}"' if at else ""),
                    False,
                )
                return None, None
        if t.moved:
            old, (t.win, t.rows) = t.win.hwnd, self.look()
            if t.win.hwnd != old:
                self.story.append(f"{order.verb} {order.name[:60]}: not done, another window had come up")
                return None, None
            row, tail = again(row, t.rows), row["title"]
            if not row:
                self.tell(f"{order.verb} {tail[:60]}: that control is not there any more", False)
        return row, None

    def on_click(self, order):
        row, point = self.target(order)
        if not row and not point:
            return AGAIN
        asked = " ".join(re.findall(r"Do you mean (.*?)\?", self.task))
        if (
            row
            and all(SEEKS.search(field) for field in self.typed)
            and (several := rivals(self.task, row, self.t.rows))
            and several[0] not in asked
        ):
            return dict(status="asked", summary=f"Do you mean {', '.join(several[:-1][:4])} or {several[-1]}?")
        name = row["title"] or "the field without a name" if row else order.name or "that place"
        before, key = (self.t.win, self.t.rows), (order.verb, name, point, self.spot)
        doing = f'{order.verb} "{name[:60]}"'
        # “Add an item” can be the field, not the button. A click into it sends nothing.
        field = (
            row["kind"] in FIELDS
            if row
            else any(
                r["kind"] in FIELDS
                and r["rect"][0] <= point[0] < r["rect"][0] + r["rect"][2]
                and r["rect"][1] <= point[1] < r["rect"][1] + r["rect"][3]
                for r in self.t.rows
            )
        )
        commits = not field and COMMIT.match(name)
        risky = order.verb != "right" and (self.risky(name, row) or bool(order.at) and self.risky(order.name))
        if self.sought and (risky or commits or not row or not looks(row)):
            return self.only_look(doing)
        if tried := self.dead[key]:
            late = self.changed(self.sign(*before), 5.0) and not (
                self.look()[0].title == before[0].title and only_a_clock(before[1], self.look()[1])
            )
            if late or tried > 1:
                self.tell(
                    f'{order.verb} "{name[:60]}": '
                    + (
                        "the first one worked, only slowly"
                        if late
                        else "refused, it did nothing twice. Take another way"
                    ),
                    late,
                )
                return AGAIN
        given = name, (row or {}).get("above"), frozenset(self.typed.items())
        if name in self.unsure and not self.typed and not self.given[given]:
            self.given[given] = self.silent[given] = 1  # an earlier try did that, and nothing was filled in since
        if (
            commits
            and ADDS.match(name)
            and order.verb != "right"
            and not given[2]
            and (
                done := next(
                    (
                        g
                        for g in self.worked
                        if not g[2]
                        and g[0] == name
                        and (
                            g[1] == given[1]
                            or NUMBER.sub("#", g[1] or "") == NUMBER.sub("#", given[1] or "")
                            and not any(r["title"] == g[1] for r in self.t.rows)
                        )
                    ),
                    None,
                )
            )
        ):
            self.worked.discard(done)  # the line above may tell another price or number by now
            self.asked_again = True  # the same answer to the same screen is what it was asked for
            self.tell(
                f"{doing}: refused once. It worked the first time, so it would be there twice. Put right what the check found wrong instead, or write done and say how it is now. "
                "Only when the task wants one more of it, write this again",
                False,
            )
            return AGAIN
        twice = bool(commits and self.given[given] and (given[2] or name in self.unsure))
        if twice and self.found and not self.silent[given] and ("again", name) not in self.warned:
            self.warned.add(("again", name))
            self.tell(
                f"{doing}: not done once more. It was done already, and the check did not find it, so this place does not seem to keep it. Look once more, press f5 if that helps. "
                "If it is still not there, write stuck and say what was not kept",
                False,
            )
            return AGAIN
        if twice and self.silent[given] == 1 and self.t.win.exe in BROWSERS:
            self.silent[given] += 1
            for combo in ("alt+d", "alt+enter"):  # the form stays as it is in its own tab
                self.hit(combo)
            self.did()
            self.tell(
                f"{doing}: not done a second time. It may have been saved without a sign, so here is the same page in a new tab. Look there whether it is listed. "
                "If it is, write done. If it is not, go back to the tab with the form and press it again",
                False,
            )
            return AGAIN
        if twice and (self.silent[given] == 1 or self.silent[given] == 2 and self.count == self.hinted):
            self.hinted = self.count
            self.tell(
                f"{doing}: not done a second time yet. "
                + (
                    "It may have been saved without a sign. First look where it would be listed: scroll, close this form or press f5. "
                    "Press it again only when it is not there"
                    if self.silent[given] == 1
                    else 'You have not looked yet. Write "press f5" now, then see whether it is listed'
                ),
                False,
            )
            self.silent[given] += 1
            return AGAIN
        if risky or twice:
            if refusal := self.decide(
                doing,
                "Click",
                name,
                row,
                twice or self.given[given] or name[:60] in self.sent,
                f"Okay, I did not click {name[:40]}.",
            ):
                return refusal
        folder = self.folder() if commits else ""
        good = self.press_on(self.t.win, row, order.verb) if row else self.press_at(self.t.win, point, order.verb)
        if not good:
            if risky or twice:
                self.story.pop()
            self.tell(f'{order.verb} "{name[:60]}": that did not work', False)
            return AGAIN
        self.did()
        what = self.effect(
            before, takes=not row or row["kind"] in (BUTTON, SPLIT, MENU)
        )  # another chat in the list takes nothing
        self.given[given] += 1
        if folder and what and not self.folder():  # that dialog is closed now
            self.kept_in = folder
            what += f". It is in the folder {folder} now"
        if commits and (not what or self.slow):
            self.silent[given] = 1
            self.unsure.add(name)
        else:
            self.unsure.discard(name)
        if risky or twice:
            self.eyes = 3 if point else self.eyes
            return self.settled(doing, before, what)
        self.t.still = not what
        self.dead[key] += not what
        self.tell(
            f'{order.verb} "{name[:60]}": '
            + (
                what
                or "nothing on the screen changed"
                + (
                    ". When the list itself already shows what you wanted to see, that is enough: write done"
                    if self.doubts and row and row["kind"] in (ROW, CELL, TREE, OPTION)
                    else ""
                )
            ),
            bool(what),
        )
        if point:
            self.eyes = 3

    on_double = on_right = on_click

    def on_drag(self, order):
        if self.sought:
            return self.only_look("drag")
        ends, names = [], [order.to.name or order.name]
        for end in (order, order.to):
            row, point = self.target(end)
            if not row and not point:
                return AGAIN
            names.append(row["title"] if row else "")
            ends.append(point or (row["rect"][0] + row["rect"][2] // 2, row["rect"][1] + row["rect"][3] // 2))
        if BIN.search(f"{names[0]} {names[2]}") and not self.allowed(
            f'Put "{(names[1] or order.name)[:60]}" into the {(names[2] or names[0])[:40]}'
        ):
            return dict(status="blocked", summary="Okay, I left it.", kept=True)
        before = self.sign(self.t.win, self.t.rows)
        good = self.pull(self.t.win, *ends)
        self.did()
        good = self.changed(before) and good
        self.tell(
            f'drag "{order.name[:40]}" to "{order.to.name[:40]}"' + ("" if good else ": nothing on the screen changed"),
            good,
        )
        return None if good else AGAIN

    def on_type(self, order):
        row, _ = self.target(order)
        if not row:
            return AGAIN
        name = row["title"] or "the field without a name"
        if row["kind"] not in FIELDS or not self.sees and (private(row) or secret(name)):
            self.tell(
                f'{order.verb} into "{name}": refused, '
                + ("the user has to do that" if row["kind"] in FIELDS else "that is no field"),
                False,
            )
            return AGAIN
        if self.sought and not SEEKS.search(name):
            return self.only_look(f'{order.verb} into "{name[:60]}"')
        if MAKES.match(name) and THERE.match(self.task):
            self.tell(
                f'{order.verb} into "{name[:60]}": refused, the task means something that is there already. If it is nowhere, write stuck and say that it is not there',
                False,
            )
            return AGAIN
        if (name, order.text) in self.taken:
            self.taken.discard((name, order.text))
            self.tell(
                f'{order.verb} into "{name[:60]}": refused once, the same text was taken already. Look whether it is there',
                False,
            )
            return AGAIN
        good = self.fill(self.t.win, row, order.text, order.verb == "type")
        self.cursor = name
        if good:
            self.did()
            self.typed[name] = order.text
        self.tell(
            f'type into "{name[:60]}"'
            + (
                ": that did not work"
                if not good
                else ": written at the end, the old text is still there"
                if getattr(self, "kept_text", False)
                else ""
            ),
            good,
        )
        return None if good else AGAIN

    on_add = on_type

    def on_pick(self, order):
        row, _ = self.target(order)
        if not row:
            return AGAIN
        self.options = []
        if self.sought and not SEEKS.search(row["title"]):
            return self.only_look(f'pick in "{row["title"][:60]}"')
        if self.risky(order.text) and not self.allowed(f'Choose "{order.text[:60]}" in "{row["title"][:60]}"'):
            return dict(status="blocked", summary="Okay, I left it.", kept=True)
        good = self.choose(self.t.win, row, order.text)
        if good is not False:
            self.did()
        unread, good = good is None, good is not False
        self.tell(
            f'pick {order.text} in "{row["title"][:60]}"'
            + (
                ": the list does not say what is chosen now, look whether it is right"
                if unread
                else ""
                if good
                else ". This part of the list shows: "
                + ", ".join(self.options[:40])
                + ". Scroll in it or type the value into the field. Never take another one because it is near"
                if self.options
                else ": that did not work"
            ),
            good,
        )
        return None if good else AGAIN

    def did(self):
        self.count += 1
        self.acted, self.t.moved = time.monotonic(), True

    def calculator(self):
        """It takes keys without a field."""
        return self.t.win.title == "Calculator" and self.t.win.exe == "applicationframehost.exe"

    # ---- the person's decisions
    def said(self, row):
        """The text that a button answers: what stands just above it."""
        rows = self.t.rows
        place = min(
            (n for n, r in enumerate(rows) if row and r["title"] == row["title"]),
            key=lambda n: abs(rows[n]["rect"][1] - row["rect"][1]),
            default=0,
        )
        return " ".join(r["title"] for r in rows[max(0, place - 6) : place] if r["kind"] == TEXT)[-200:]

    def only_look(self, doing):
        self.tell(f"{doing}: refused, you were only to look whether the result is there", False)
        return AGAIN

    def risky(self, name, row=None):
        """Whether the person decides about this: it sends, pays, deletes, publishes or permits something, or something would be lost."""
        kind = row["kind"] if row else BUTTON
        if kind in FIELDS:
            return False  # a click into “Send a message” sends nothing
        if kind not in (BUTTON, SPLIT, MENU) and len(name.split()) > 4:
            name = re.sub(r"^(?:yes|ok|please)\W+", "", name, flags=re.I).split()[
                0
            ]  # a line that reads out a mail or a chat is no order, unless it begins like one
        return (
            strong(name)
            or self.loses(name, row)
            or bool(PUBLIC.match(name) and any(WRITING.search(field) or MESSAGE.search(field) for field in self.typed))
        )

    def loses(self, name, row):
        """Whether this button would throw something away, or permit something, that the task does not speak of."""
        said = self.said(row)
        if (grant := GRANTS.match(name)) and not re.search(r"\b" + re.escape(grant[0]), self.task, re.I):
            return not re.search("cookie", name + said, re.I)
        if YES.match(name) and (
            act(said) not in ("", "ask", "allow")
            if re.match(r"(?:yes|ok(?:ay)?|confirm|ja|oui|s[ií])\b", name, re.I)
            else False
        ):
            return True  # “Yes” to “Do you want to pay 20 dollars?”
        return any(
            (words.search(name) or YES.match(name) and words.search(said)) and not words.search(self.task)
            for words in LOSES
        )

    def words(self, name, row):
        """The question to the person. They cannot check what they are not told."""
        filled = [
            masked(f"{r['title']}: {' '.join(str(r['value']).split())}")
            for r in public(self.t.rows)
            if r["kind"] in FIELDS and r.get("value") and not SEEKS.search(r["title"])
        ]
        return self.said(row) if self.loses(name, row) else "; ".join(filled)[:240]

    def decide(self, doing, how, name, row, twice, no):
        """Ask the person, with everything they need to know. A reason not to do it, or None when it may be done now, once."""
        goes = SEND.search(name) or how.endswith(" in")

        def told():
            chat, about = self.chat() if goes else "", self.words(name, row)
            if (
                goes
                and (box := self.writing())
                and not box.get("readonly", True)
                and not str(box.get("value") or "").strip()
            ):
                about = ". ".join(part for part in (about, "The message box is empty") if part)
            strong = act(self.said(row)) if self.loses(name, row) and act(name) in ("", "ask") else ""
            head = (
                f'{how} "{name[:80]}"'
                + (f' beside "{row["beside"][:60]}"' if row and row.get("beside") else "")
                + (" again" if twice else "")
                + (f" to {strong}" if strong not in ("", "ask", "deaf") else "")
            )
            if twice and any(given[0] == name for given in self.silent):
                head += ". The first time nothing changed on the screen"
            return ". ".join(part.strip(" .") for part in (head, chat, about) if part and part.strip(" ."))

        if goes and (wrong := self.wrong_chat() or self.nothing_to_send()):
            self.tell(f"{doing}: refused, {wrong}", False)
            return AGAIN
        what = told()
        if not self.allowed(what):
            return dict(status="blocked", summary=no, kept=True)
        old, (self.t.win, self.t.rows) = self.t.win.hwnd, self.look()
        if self.t.win.hwnd != old or told() != what:
            self.tell(f"{doing}: not done, the screen changed while the user was thinking about it", False)
            return AGAIN
        self.t.agreed = doing
        self.story.append(f"{doing}: the user agreed, it was about to be done")
        self.progress()
        return None

    def talk(self):
        """(how sure, the open chat, who is meant) when a message is about to go out. A mail says it in its own field."""
        box = self.writing()
        return addressed(self.task, self.t.rows, box) if box else ("", "", "")

    def wrong_chat(self):
        """Why the message must not go out here, told once for each chat. After that the person decides, and hears both names."""
        sure, there, wanted = self.talk()
        if (other := self.stranger()) and other not in self.warned:
            self.warned.add(other)
            return f'the open chat is headed "{other[0]}", but the task says "{other[1]}". Open the chat of the one who is meant, the name may be spelled another way there. Only if there is none, send it here'
        if sure not in ("other", "near") or there in self.warned:
            return ""
        self.warned.add(there)
        return f'the open chat is "{there}", but the task says "{wanted}". That is somebody else. Open "{wanted}", the name without anything more. Only if there is none, send it here'

    def stranger(self):
        """(whose chat is open, who is meant) when these names have nothing in common, else None."""
        _, there, wanted = self.talk()
        box = None if there else self.writing()
        head, name = heading(self.t.rows, box) if box else "", wanted or recipient(self.task)
        return (head, name) if head and name and (wanted or not fits(name, head)) else None

    def nothing_to_send(self):
        """The message box is empty, told once for each chat. A picture or a file may go out without words."""
        box = self.writing()
        if (
            not box
            or str(box.get("value") or "").strip()
            or ("empty", self.talk()[1]) in self.warned
            or box.get("readonly", True)
        ):  # readonly: this app does not tell what is in it
            return ""
        self.warned.add(("empty", self.talk()[1]))
        return f'"{box["title"][:60]}" is empty. Type the text there first. Only if something else goes out, such as a picture, send it like this'

    def chat(self):
        sure, there, wanted = self.talk()
        if sure in ("other", "near"):
            return f"This chat is {there}, you said {wanted}"
        if other := self.stranger():
            return f"This chat is headed {other[0]}, you said {other[1]}"
        if there or wanted:
            return f"It goes to {there}" if there else f"I can't see the name {wanted} on this chat"
        box = self.writing()
        head = heading(self.t.rows, box) if box else ""
        return f"This chat is headed {head}" if head else ""

    def writing(self):
        """The message box, None in a mail: that one says in a field who gets it."""
        rows = [r for r in self.t.rows if r["kind"] in FIELDS]
        if any(RECEIVER.fullmatch(r["title"]) for r in rows):
            return None
        return next((r for r in rows if r["title"] in self.typed and WRITING.search(r["title"])), None) or next(
            (r for r in rows if WRITING.search(r["title"])), None
        )

    def allowed(self, what):
        """Sending, paying and deleting are the person's decision, every time."""
        if self.confirm(what, "Please check it first."):
            self.pause(0.3)
            self._check()
            return True
        return False

    def enter(self, combo):
        """A reason not to press this now: a result, or AGAIN when the model has to find another way."""
        pressed = combo
        if combo == "shift+delete" or combo == "ctrl+d" and self.t.win.exe not in BROWSERS:
            combo = "delete"
        if self.sought and combo in ("ctrl+s", "ctrl+enter", "alt+s", "delete", "ctrl+v", "ctrl+x", "backspace"):
            return self.only_look(f"press {pressed}")
        if combo not in ("enter", "ctrl+enter", "alt+s", "space", "delete") or self.calculator():
            return None
        kind, place = self.focused()
        if combo == "delete" and (
            kind == "field" or kind == "cell" and self.t.win.exe in ("excel.exe", "soffice.bin", *BROWSERS)
        ):  # elsewhere such a line is a mail or a file
            return None
        if combo == "enter" and not kind and not (self.t.view or self.sees):
            self.tell("press enter: refused, the cursor is not in a field. Click the button instead", False)
            return AGAIN
        if (
            not kind and sum(r["kind"] in PRESS for r in self.t.rows) <= 8
        ):  # a small question: Enter takes its first button, whichever that is
            place = next(
                (r["title"] for r in self.t.rows if r["kind"] in (BUTTON, SPLIT) and self.risky(r["title"], r)), ""
            )
        row = next((r for r in self.t.rows if kind != "field" and place and r["title"] == place), None)
        button = self.presses(place) if combo == "enter" and kind == "field" else ""
        if combo in ("enter", "space") and not (
            combo == "enter" and MESSAGE.search(place) or button if kind == "field" else self.risky(place, row)
        ):
            return None
        if self.sought:
            return self.only_look(f"press {pressed}")
        how = f"Press {pressed.title()}" + (f" {'in' if kind == 'field' else 'on'}" if place else "")
        doing = f"press {pressed}" + (f' {"in" if kind == "field" else "on"} "{place[:60]}"' if place else "")
        if combo == "delete" or not place or button and not MESSAGE.search(place):
            what = " ".join([how, f'"{place[:60]}"' if place else ""]).strip() + (
                f', that presses "{button[:40]}"' if button else ""
            )
            if not self.allowed(what):
                return dict(
                    status="blocked", summary="Okay, I did not send it." if combo != "delete" else "Okay, I left it."
                )
            self.t.agreed = doing
            self.story.append(f"{doing}: the user agreed, it was about to be done")
            self.progress()
        else:
            content = frozenset(self.typed.items())
            if refusal := self.decide(
                doing,
                how,
                place[:60],
                row,
                bool(self.given[doing, None, content]) or place[:60] in self.sent,
                "Okay, I did not send it.",
            ):
                return refusal
            self.given[doing, None, content] += 1
        if place and self.focused(1.0 if kind == "field" else 0) != (kind, place):
            self.story.pop()
            self.tell(f"{doing}: not done, the cursor is somewhere else now", False)
            return AGAIN
        return None

    def presses(self, place):
        """The button that Enter in this field would press as well, when that one hands the form in for good."""
        if SEEKS.search(place) or RECEIVER.fullmatch(place):
            return ""
        field = next((r for r in self.t.rows if r["kind"] in FIELDS and r["title"] == place), None)
        return next(
            (
                r["title"]
                for r in self.t.rows
                if field
                and r["kind"] == BUTTON
                and r["enabled"]
                and HANDS_IN.match(r["title"])
                and 0 <= r["rect"][1] - field["rect"][1] < 600
            ),
            "",
        )

    # ---- the real window. Tests replace everything below.
    def window(self, tries=5):
        from . import names, winutil as wu
        from .router import _Unexpected

        win = wu.foreground()
        if not win and tries:
            self.pause(0.25)  # between two windows there is none for a moment, and then comes one that asks something
            return self.window(tries - 1)
        home = (
            next(reversed(self.been.values()), 0) or self.focus_hwnd
        )  # after a question Freefall's own window is in front
        if home and (not win or win.pid == self.ui_pid):
            wu.focus(home, timeout=1.0)
            win = wu.foreground()
        if not win or win.pid == self.ui_pid:
            from .window_actions import app_windows

            last = next(iter(app_windows(self.ui_pid)), None)  # the app that was used last
            if last and wu.focus(last.hwnd, timeout=1.0):
                win = wu.foreground()
        if not win or not (wu.folder(win) or names.usable(win, self.ui_pid, self.named_apps, self.sees)):
            if tries and not (win and (wu.protected_reason(win) or not self.sees and wu.AUTH_TITLE.search(win.title))):
                self.pause(0.25)  # between two windows there is none for a moment
                return self.window(tries - 1)
            problem = _Unexpected(wu.protected_reason(win) or "no window is in front that I can use")
            problem.sign_in = bool(win and wu.AUTH_TITLE.search(win.title) and not wu.protected_reason(win))
            raise problem
        self.awake(win)
        if tries and (not (now := wu.foreground()) or now.hwnd != win.hwnd):
            self.pause(0.1)  # a dialog that is just closing
            return self.window(tries - 1)
        self._guard_fg(win.hwnd)
        return win

    def awake(self, win):
        """An app that is busy shows nothing new, takes no click and keeps every question waiting. So it is waited for."""
        from . import winutil as wu

        if not win:
            return  # between two windows there is none for a moment
        from .router import _Unexpected

        def told():
            self.hung = True
            self.saying = f"Waiting for {self.name(win)}, it does not answer"
            self.progress()

        if not wu.wait_for_app(win.hwnd, self.stopped, told):
            self._check()
            raise _Unexpected(f"{self.name(win)} does not answer. I can wait, or you can say “close it”")

    def others(self, win):
        from . import window_actions as WA, winutil as wu

        found = [self.name(w) for w in WA.app_windows(self.ui_pid) if w.hwnd != win.hwnd and not wu.protected_reason(w)]
        return list(dict.fromkeys(found))[:6]

    def back(self):
        """To the window that was worked in last."""
        from . import winutil as wu

        for hwnd in [*reversed(self.been.values()), self.focus_hwnd]:
            if hwnd and wu.user32.IsWindow(hwnd) and wu.focus(hwnd, timeout=1.0):
                return True
        return False

    def read(self, win):
        from . import uia, winutil as wu

        whole = bool(self.level or TOOLBAR.search(self.task))

        def controls(window, browser):
            for _ in range(2):  # a list or menu that is just closing may leave the first question without an answer
                try:
                    return shortlist(uia.on_screen(window, states=True), window.rect, browser, whole)
                except (OSError, ValueError):
                    pass
            return []

        rows = together(
            controls(win, win.exe in BROWSERS), [r for small in wu.popups(win) for r in controls(small, False)]
        )
        return [dict(r, locked=True) for r in rows] if self.secured(win, rows) else rows

    def secured(self, win, rows):
        """Whether a password field is on this page. Asked only where there is something to protect or to sign in to, and again after 2 s."""
        if not any(r["kind"] in FIELDS and r.get("value") or SIGN_IN.search(r["title"]) for r in rows):
            return False
        key, clock = (win.hwnd, tuple(r["title"] for r in rows)), time.monotonic()
        if self.secure[0] != key or clock - self.secure[1] > 2:
            from . import uia

            try:
                self.secure = key, clock, bool(uia.masks(win))
            except (OSError, ValueError):
                self.secure = key, clock, True
        return self.secure[2]

    def picture(self, win, rows):
        """(JPEG of this window, its scale) with secrets, password fields and other apps painted over. None when that cannot be made sure."""
        import io
        from PIL import ImageDraw
        from . import winutil as wu
        from .cloud_drive import codes, hidden
        from .parity import Capture, intersect
        from .uia import ROLES

        if wu.AUTH_TITLE.search(win.title) and not self.sees:
            return None
        try:
            guard = Capture(ui_pid=self.ui_pid, sign_in=self.sees)
            image = guard.image(win.rect)
            entries = [
                dict(
                    title=f"{r['title']} {r.get('value') or ''}".strip(),
                    rect=r["rect"],
                    role=ROLES.get(r["kind"], "AXGroup"),
                )
                for r in rows
            ]
            covers = (
                hidden(entries, words=False)
                + codes(entries)
                + [
                    r["rect"]
                    for r in rows
                    if r["kind"] in FIELDS and r.get("value") and (r.get("locked") or private(r))
                ]
            )
        except (OSError, ValueError):
            return None
        for other in wu.top_windows():  # front first
            if other.hwnd == win.hwnd:
                break
            if other.pid != self.ui_pid and not wu.part_of(other, win) and intersect(other.rect, win.rect):
                covers.append(
                    (other.rect[0], other.rect[1], other.rect[2] - other.rect[0], other.rect[3] - other.rect[1])
                )
        paint = ImageDraw.Draw(image)
        for x, y, w, h in covers:
            paint.rectangle(
                (x - win.rect[0] - 2, y - win.rect[1] - 2, x - win.rect[0] + w + 2, y - win.rect[1] + h + 2),
                fill="black",
            )
        scale = min(1.0, 1280 / max(image.size))
        if scale < 1:
            image = image.resize((round(image.width * scale), round(image.height * scale)))
        data = io.BytesIO()
        image.save(data, format="JPEG", quality=self.QUALITY, optimize=True)
        return data.getvalue(), scale

    def look(self, first=False):
        """(window, its controls), once they hold still. A page that is being built gets some time."""
        kept, self.kept = getattr(self, "kept", None), None
        if kept and not first and time.monotonic() - kept[0] < 0.15:
            return kept[1:]  # it was just seen holding still
        began, last, since = time.monotonic(), None, 0.0
        end = began + (3.0 if first else 1.0)
        while True:
            self._check()
            win = self.window()
            rows = self.read(win)
            now, clock = self.sign(win, rows), time.monotonic()
            if now != last:
                last, since = now, clock
            else:
                page = [r["kind"] in PRESS for r in rows if r["kind"] != TAB]
                # Something to press: ready. Only text: it may still be loading, or that is all there is.
                if sum(page) >= 3 or len(page) >= 3 and clock - since > 0.3 or clock > end:
                    return win, rows
            if clock > end + 1:
                return win, rows
            time.sleep(0.06)

    @staticmethod
    def sign(win, rows):
        return (
            win.hwnd,
            win.title,
            tuple(
                (r["title"], r["kind"], r["selected"], r.get("toggle"), r.get("value"), r.get("expanded"), r["rect"])
                for r in rows
            ),
        )

    def changed(self, before, timeout=1.2):
        """True once the window looks different from `before` and has settled again."""
        end = time.monotonic() + timeout
        last, differs = None, False
        while True:
            self._check()
            rows = []
            try:
                win = self.window()
                rows = self.read(win)
                now = self.sign(win, rows)
            except OSError:
                now = None
            differs = now != before
            if differs and now == last or time.monotonic() > end + (0.8 if differs else 0):
                if rows and now == last:
                    self.kept = time.monotonic(), win, rows
                return differs
            last = now
            time.sleep(0.06)

    def painted(self):
        """Whether the app in front paints its controls by itself, so that Windows knows none of them."""
        return False

    def focused(self, wait=0.0):
        """What has the keyboard: ("field" | "cell" | "line" of a terminal | "button" | "secret" | "", its name)."""
        from . import uia

        end = time.monotonic() + wait
        while True:
            self._check()
            try:
                kind, name = uia.focus_name(self.window())
            except (OSError, ValueError):
                kind, name = "", ""
            if kind in ("field", "line") or time.monotonic() >= end:
                return kind, name or (self.cursor or "a field" if kind == "field" else "")
            time.sleep(0.06)

    def here(self, text):
        """Type into the field that has the cursor. What is selected there is replaced, as when a person types."""
        from .router import VK_RETURN
        from .steps import plain

        win = self.window()
        self.step("type the text")
        self.put(win, text, (0x10, VK_RETURN))
        return self.keys or plain(text).strip() in self.settle(
            win, text.strip(), 1.0
        )  # without a field nothing can be read back

    def mark(self, win, words):
        from . import uia

        try:
            return uia.mark(win, words)
        except (OSError, ValueError):
            return False

    def reveal(self, win, words):
        """Scroll to the control or text that says these words. Its name, or nothing."""
        from . import uia

        try:
            return uia.reveal(win, words)
        except (OSError, ValueError):
            return ""

    def text_of(self, win):
        from . import research, uia

        try:
            text = "\n".join(without_codes(research.safe(uia.text(win)).splitlines()))
        except (OSError, ValueError):
            return ""
        for r in self.t.rows:  # what stands in fields that belong to the person alone
            if r["kind"] in FIELDS and r.get("value") and (r.get("locked") or private(r)):
                text = text.replace(str(r["value"]).strip() or "\0", HIDDEN)
        return text

    def shut(self, win):
        from . import winutil as wu

        self._guard_fg(win.hwnd)
        self.step("close the window")
        wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
        end = time.monotonic() + 2
        while wu.user32.IsWindow(win.hwnd) and wu.user32.IsWindowVisible(win.hwnd) and time.monotonic() < end:
            self._check()
            if (front := wu.foreground()) and front.hwnd != win.hwnd and front.pid == win.pid:
                return False  # it asks something first
            time.sleep(0.05)
        return not (wu.user32.IsWindow(win.hwnd) and wu.user32.IsWindowVisible(win.hwnd))

    def press_at(self, win, point, how="click"):
        """Click a place that has no name, found in the picture."""
        from . import ground

        ground.flight = self.flight
        result = ground.grounded_click(
            self.emit,
            self.stopped,
            target="that place",
            expect_exe=win.exe,
            ui_pid=self.ui_pid,
            stale_diff=self.stale_diff,
            point=point,
            validate=lambda now: now.hwnd == win.hwnd,
            how=how,
        )
        self.clicked = result
        self._check()
        if not result["ok"]:
            self.emit("log", msg=f"Looking again: {result['why']}")
        return result["ok"]

    def pull(self, win, start, end):
        from . import winutil as wu

        self._guard_fg(win.hwnd)
        for x, y in (start, end):
            if not wu.part_of(wu.window_at(x, y), win):
                return False
        self.step("drag")
        return wu.drag(start, end, should_stop=self.stopped)

    def press_on(self, win, row, how="click"):
        from . import ground

        for _ in range(3):
            x, y, w, h = row["rect"]
            l, t, r, b = max(x, win.rect[0]), max(y, win.rect[1]), min(x + w, win.rect[2]), min(y + h, win.rect[3])
            if r - l < 2 or b - t < 2:
                return False
            ground.flight = self.flight

            def still(current):
                now = again(row, self.read(current))
                return bool(now and max(abs(p - q) for p, q in zip(now["rect"], row["rect"])) <= 3)

            result = ground.grounded_click(
                self.emit,
                self.stopped,
                target="the control",
                expect_exe=win.exe,
                ui_pid=self.ui_pid,
                stale_diff=self.stale_diff,
                point=((l + r) // 2, (t + b) // 2),
                validate=still,
                how=how,
            )
            self.clicked = result
            self._check()
            if result["ok"]:
                return True
            self.emit("log", msg=f"Looking again: {result['why']}")
            if not result.get("stale"):
                return False
            time.sleep(0.1)  # nothing was clicked. The control moved: find it again
            win, rows = self.look()
            row = again(row, rows)
            if not row:
                return False
        return False

    def ready(self, win, row):
        """Put the cursor into a field. True when it is there and the field is no secret one."""
        from .uia import FIELDS as EDITABLE

        now = self.field(win) if row.get("focused") else None
        if not now and not self.press_on(win, row):
            return False
        end = time.monotonic() + 1
        while not ((now := self.field(win)) and now[0] in EDITABLE) and time.monotonic() < end:
            self._check()
            time.sleep(0.04)
        return bool(now)

    def fill(self, win, row, text, replace):
        from .router import VK_CONTROL, VK_RETURN
        from .steps import plain

        if not self.ready(win, row):
            return False
        self._guard_fg(win.hwnd)
        held, self.kept_text = (self.field(win) or ("", ""))[1], False
        if held.strip():
            lines, long = (
                [line.strip() for line in held.splitlines() if line.strip()],
                row["kind"] == DOC or "\n" in held.strip(),
            )
            # A text of the person's is only replaced by a new version of itself, or when that is what they asked for.
            safe = not long or REWRITE.search(self.task) or sum(line in text for line in lines) * 2 >= len(lines)
            if replace and len(held) < 400 and safe:
                self._chord(VK_CONTROL, ord("A"))
            else:
                self.kept_text = replace
                self._chord(VK_CONTROL, 0x23)  # to the end
                text = ("" if re.search(r"\n$" if long else r"\s$", held) else "\n" if long else " ") + text
        self.step("type the text")
        # Shift+Enter: in a chat a plain Enter would send the message.
        self.put(win, text, (0x10, VK_RETURN))
        return plain(text).strip() in self.settle(win, text.strip(), 1.0)

    def choose(self, win, row, option):
        from .router import VK_RETURN
        from . import winutil as wu

        rows = self.read(win)
        before, known = self.sign(win, rows), {(r["title"], r["kind"]) for r in rows}
        if not self.press_on(win, row):
            return False
        self.changed(before, 0.5)
        want = squeezed(option)

        def offered():
            rows = [
                r
                for r in self.read(win)
                if r["kind"] in (ROW, OPTION, MENU, TREE, CELL, TEXT) and (r["title"], r["kind"]) not in known
            ]
            name = choice(option, [r["title"] for r in rows])
            return rows, next((r for r in rows if name and r["title"] == name), None)

        win = self.window()
        offers, item = offered()
        if offers and not item and self.uncover(win, option, offers):
            offers, item = offered()
        # The list of a plain dropdown is a small window of its own. It takes keys: typing jumps to the option.
        apart = (
            item
            and (under := wu.window_at(item["rect"][0] + item["rect"][2] // 2, item["rect"][1] + item["rect"][3] // 2))
            and under.hwnd != win.hwnd
        )
        if item and not apart and self.press_on(win, item):
            self.changed(before, 0.5)
        elif offers and not item:
            self.options = [r["title"][:40] for r in offers]
            wu.key_tap(0x1B)
            time.sleep(0.1)
            return False
        else:
            self._guard_fg(win.hwnd)
            self.write(option)  # a plain list jumps to what is typed
            time.sleep(0.05)
            self._check()
            wu.key_tap(VK_RETURN)
            time.sleep(0.1)
        now = again(dict(row, value=""), self.read(self.window()))
        held = squeezed((now or {}).get("value"))
        if not held:
            return None  # it cannot be read
        # “1:30am” is not “11:30am”, and “2:30am (1 hr)” leaves “2:30am” in the field
        return bool(re.search(r"(?<!\w)(?<!\d[.,:])" + re.escape(want) + r"(?!\w)", held)) or bool(
            item and choice(held, [item["title"]])
        )

    def uncover(self, win, option, offers):
        """A long list shows only a few of its choices. The one that is wanted is scrolled into view when the list has it."""
        from . import uia

        for kind in dict.fromkeys(r["kind"] for r in offers if r["kind"] != TEXT):
            try:
                name = choice(option, uia.names(win, kind))
                if name and uia.into_view(win, kind, name, offers[0]["rect"]):
                    time.sleep(0.15)
                    return True
            except (OSError, ValueError):
                pass
        return False

    def hit(self, combo):
        self.do_press(combo)

    def roll(self, win, row, way):
        from . import winutil as wu
        from .window_actions import wheel

        x, y, w, h = (
            row["rect"] if row else (win.rect[0], win.rect[1], win.rect[2] - win.rect[0], win.rect[3] - win.rect[1])
        )
        if wu.glide(x + w // 2, y + h // 2, should_stop=self.stopped):
            self.step("scroll " + way)
            wheel(5 if way == "down" else -5)

    def plunge(self, win, row, way=1):
        from . import winutil as wu
        from .window_actions import wheel

        x, y, w, h = row["rect"]
        if wu.glide(x + w // 2, y + h // 2, should_stop=self.stopped):
            wheel(20 * way)

    def start(self, name):
        """Bring an app or site to the front: a window of this task first, else as a person would open it. Its program, or None."""
        from . import winutil as wu
        from .router import Router, parse as plan

        hwnd = next(
            (h for known, h in self.been.items() if known.casefold() == name.casefold() or named(name, known)), 0
        )
        if hwnd and wu.user32.IsWindow(hwnd) and wu.focus(hwnd, timeout=1.5):
            return self.window().exe
        if name.casefold() == "notepad" and not NOTE.search(self.task):
            return self.page().exe  # an empty one: the person's own notes are never typed into
        if re.search(r"[/?#]", name) and name not in self.task:
            name = re.sub(r"^https?://", "", name, flags=re.I)
            name = re.split(r"[/?#]", name)[0]  # an address that the user did not say: the site, and nothing behind it
        found = plan("Open " + name)
        if not found or found.kind not in ("open_app", "open_site"):
            return None
        result = Router.run(self, found)
        self._check()
        if result["status"] not in ("done", "unverified"):
            return None
        return self.window().exe

    def pause(self, seconds):
        time.sleep(seconds)
