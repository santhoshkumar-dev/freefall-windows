"""Pure request, dispatch and postcondition policy, shared with offline replay."""

from dataclasses import dataclass, field
from enum import StrEnum
import re


class State(StrEnum):
    PROPOSED = "proposed"
    DISPATCHED = "dispatched"
    OBSERVED = "observed"
    VERIFIED = "verified"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass
class Operation:
    verb: str
    target: object
    params: dict
    expected: str
    generation: int
    revision: int
    state: State = State.PROPOSED
    evidence: str = ""

    def validate(self, generation, revision, allowed):
        if self.generation != generation:
            self.state = State.CANCELLED
        elif self.revision != revision or not allowed or not self.verb or not self.expected:
            self.state = State.BLOCKED
        return self.state == State.PROPOSED

    def finish(self, status, source):
        self.state = {
            "done": State.VERIFIED,
            "stopped": State.CANCELLED,
            "failed": State.FAILED,
            "asked": State.BLOCKED,
            "error": State.FAILED,
        }.get(status, State.UNKNOWN)
        self.evidence = source
        return self.state


def destination(text):
    match = re.fullmatch(
        r"(?:(?:please|can you|could you) )?(?:(?:open|launch|start) [^,\n]+?(?:, | and then | and | then ))?(?:go to|navigate to|switch to|go into|open folder|open the folder)\s+(?:the )?([^\n,]+?)(?: folder)?[.!?]*",
        text.strip(),
        re.I,
    )
    return match[1].strip(" \"'").casefold() if match else ""


def locations(rows):
    return {r["location"].strip().casefold() for r in rows if r.get("location")}


def at(rows, goal):
    return bool(goal) and any(re.split(r"[\\/>›]", s)[-1].strip() == goal.casefold() for s in locations(rows))


def select(rows, name, parent="", role=""):
    hits = [
        r
        for r in rows
        if r.get("enabled")
        and not r.get("protected")
        and r["title"].casefold() == name.casefold()
        and (not parent or r.get("parent") == parent)
        and (not role or r["role"] == role)
    ]
    return hits[0] if len(hits) == 1 else None


def ordered(files, suffix="", rank=1):
    candidates = [f for f in files if f["name"].casefold().endswith(suffix.casefold())]
    if rank < 1 or rank > len(candidates) or any(f.get("modified") is None for f in candidates):
        return None
    item = sorted(candidates, key=lambda f: f["modified"], reverse=True)[rank - 1]
    return item if sum(f["modified"] == item["modified"] for f in candidates) == 1 else None


def sensitive(text):
    return bool(
        re.search(
            r"\b(?:send|submit|buy|purchase|order|pay|delete|remove|post|publish|transfer|confirm|discard|overwrite|share|"
            r"senden|absenden|abschicken|löschen|kaufen|bestellen|bezahlen|veröffentlichen|envoyer|supprimer|acheter|payer|publier|"
            r"enviar|eliminar|borrar|comprar|pagar|publicar)\b",
            text,
            re.I,
        )
    )


# What cannot be taken back, costs money, opens a door or leaves the user without an ear. A plain “yes” is not enough for it.
ACTS = [
    (
        "pay",
        r"pay(?!pal\b)|pay now|make (?:a |the )?payment|transfer (?:the )?(?:money|funds|\W?\d)|donate|bezahlen|payer|pagar",
    ),
    (
        "buy",
        r"buy|purchase|place (?:the |my |your )?order|order now|complete (?:the |my |your )?(?:order|purchase|booking)|check ?out now|subscribe|book now|reserve now|place (?:a |my )?bid|renew now|upgrade now|"
        r"start (?:my |your )?(?:free )?trial|kaufen|(?:zahlungs|kosten)pflichtig bestellen|acheter|valider la commande|comprar",
    ),
    (
        "delete",
        r"(?:delete|remove|erase)\b.*\b(?:permanently|for good|forever)|permanently (?:delete|remove|erase)|shift ?\+ ?delete|empty (?:the )?(?:recycle bin|trash|bin)|"
        r"uninstall|format (?:the |this )?(?:disk|drive|[a-z]:)|factory reset|(?:delete|close|deactivate) (?:my |your |the )?account|reset this pc|"
        r"endgültig löschen|papierkorb leeren|supprimer définitivement|vider la corbeille|eliminar (?:definitiva|permanente)mente|vaciar (?:la )?papelera",
    ),
    (
        "publish",
        r"publish|post(?: (?:it|this|now|publicly|comment|reply))?(?=\W*$)|go live|tweet|veröffentlichen|publier|publicar",
    ),
    (
        "allow",
        r"allow|authori[sz]e|grant(?: access)?|install|run anyway|keep anyway|zulassen|erlauben|installieren|autoriser|permitir|instalar",
    ),
    ("export", r"export (?:my |the |all )?(?:logins?|passwords?)"),
    (
        "deaf",
        r"shut ?down|restart (?:the |this |my )?(?:pc|computer|windows)|sign out of windows|log ?off|hibernate|restart now|(?:update|install) and (?:restart|shut down)|airplane mode|turn off (?:the )?(?:wi-?fi|bluetooth)",
    ),
]
ANSWER = {
    "shut down": "shut (?:it )?down|shutdown",
    "sign out": "(?:sign|log)(?: me)? ?(?:out|off)",
    "sleep": "sleep|hibernate",
    "turn off": "turn (?:it )?off",
    "turn on": "turn (?:it )?on",
    "pay": "pay",
    "buy": "buy",
    "delete": "delete",
    "forget everything": "forget (?:it all|all|everything)|delete",
    "publish": "publish|post",
    "allow": "allow|install|agree",
    "export": "export",
    "deaf": "restart|shut|sign|log|turn|sleep|hibernate|do it",
}


def strong(name):
    """Whether a button of this name is never clicked without a question: it sends, pays, buys, deletes, publishes, or ends Freefall."""
    return sensitive(name) or act(name) not in ("", "ask", "allow")


def act(text):
    """How much a yes has to say. "": nothing to ask. "ask": a clear yes. Else what the answer has to name, like "pay".
    Only the part before the first full stop counts: what is written in a message says nothing about the act."""
    head = re.sub(r'"([^"]*)"', lambda m: m[1] if len(m[1]) <= 40 else "…", text.split(". ")[0])
    for name, words in ACTS:
        if re.search(rf"\b(?:{words})\b", head, re.I):
            return name
    return "ask" if sensitive(text) or LOSING.search(head) else ""


LOSING = re.compile(
    r"\b(?:don['’]?t save|replace|erase|sign out|log out|accept|agree|close without|unsubscribe|leave (?:the )?(?:group|channel|team|server|chat)|(?:block|report) (?:this )?(?:user|contact|person|sender|number|account)|"
    r"clear (?:all|everything|history|data|browsing data|chat)|cancel (?:the |my |your )?(?:subscription|order|booking|reservation|appointment|membership|plan)|"
    r"(?:move|put) (?:it |this )?(?:in)?to (?:the )?(?:recycle bin|trash|bin)|nicht speichern|ersetzen|abmelden|ne pas enregistrer|remplacer|no guardar|reemplazar)\b",
    re.I,
)


def named(key, wanted):
    """Whether this answer names the act: “yes, pay it”."""
    return bool(re.search(rf"\b(?:{ANSWER.get(wanted, re.escape(wanted))})\b", key, re.I))


def only_names(key, wanted, question):
    """An answer without a yes that says nothing but what was asked: “shut it down”. “Turn down the music” is about something else."""
    said = set(re.findall(r"\w+", question.casefold())) | {
        "it",
        "that",
        "this",
        "them",
        "now",
        "please",
        "the",
        "just",
        "go",
        "ahead",
        "and",
        "do",
        "all",
        "of",
        "for",
        "me",
    }
    return named(key, wanted) and set(re.findall(r"\w+", key.casefold())) <= said


def differs(key, wanted, question):
    """An answer that names something else than what was asked: “delete it” is no yes to sending."""
    verbs = re.findall(
        r"\b(send|delete|post|publish|pay|buy|install|uninstall|export|restart|shut|sign|replace|save|close|move|rename|keep)\b",
        key,
        re.I,
    )
    return any(not re.search(rf"\b{v}", question, re.I) for v in verbs) and (wanted == "deaf" or not named(key, wanted))


def word(wanted, question):
    """What the answer has to name, as the user is told: “pay”, or the verb of the question, like “shut down”."""
    if wanted != "deaf":
        return wanted
    said = re.findall(r"\b(restart|shut ?down|sign out|log ?off|turn off|hibernate|sleep)", question, re.I)
    return said[-1].lower() if said else "do it"


def read_only(text):
    return bool(
        re.match(
            r"^(?:(?:can|could|would) you |please )?(?:what(?:'s| is|\b)|which |where |how |who |why |when |describe |summari[sz]e |read |explain |tell me |is there |do you see )",
            text.strip(),
            re.I,
        )
    )


def followup(text, question, starts):
    from . import mind

    if mind.answers(text, question):
        return True
    if re.search(r"search (?:for|on)|look up|topic|search.*\?", question, re.I) and not re.search(
        r"\bshall i\b[^?]*\?\W*$", question, re.I
    ):
        if re.match(r"^(?:open|play|search|go|close)\s", text, re.I):
            if not re.match(
                r"^(?:open (?:the |my |a )?(?:file explorer|file manager|notepad|calculator|settings|browser|edge|chrome|firefox|gmail|youtube|spotify|word|excel|outlook|[a-z0-9-]+\.\w+)|go (?:back|to)|close (?:this |the |my )?(?:tab|window|browser|app)|play (?:the |a )?(?:song|music)|search (?:for|on))\b",
                text,
                re.I,
            ):
                return True
        if re.match(r"^(?:about|for|the topic is)\s", text, re.I):
            return True
    return not starts(text)


def fill_answer(request, question, answer):
    # Only fill the field we asked for. Keep all other follow-ups structured.
    if re.fullmatch(r"[\w .'-]{1,80}", answer) and not sensitive(answer):
        if question == "I could not verify a unique enabled button. Which section is it in?":
            m = re.fullmatch(r"((?:click|press|invoke) (?:the )?.+? button)(?: in .+?)?[.!?]*", request, re.I)
            if m:
                return m[1] + " in " + re.sub(r"^(?:in )?(?:the )?", "", answer, flags=re.I)
        if (
            question.startswith("Which window or control")
            and destination(request)
            and re.match(r"^(?:actually|instead|i meant)\b", answer, re.I)
        ):
            return correct(answer, request)
    return f"{request}\nYou asked: {question}\nThe user answered: {answer}"


def correct(text, previous):
    m = re.match(r"^(?:no|actually|instead|i meant|change that to|make that|scratch that)[,.: ]+(.+)", text, re.I)
    if not m and not re.search(r"\s+instead[.?!]?$", text, re.I):
        return text
    replacement = re.sub(r"\s+instead[.?!]?$", "", m[1] if m else text, flags=re.I).strip()
    if re.match(
        r"(?:open|launch|go|search|look|show|switch|find|play|type|stop|cancel|close|calculate|can you|please)\b",
        replacement,
        re.I,
    ):
        return replacement
    if destination(previous):
        return re.sub(
            r"(?i)((?:go to|navigate to|switch to|go into|open (?:the )?folder) ).+$",
            lambda x: x[1] + replacement,
            previous,
        )
    if re.search(r"\blatest\b", previous, re.I):
        if re.fullmatch(r"(?:the )?(?:second|third|first)(?: one)?[.!]?", replacement, re.I):
            ordinal = re.search("first|second|third", replacement, re.I)[0]
            return re.sub(r"\blatest\b", ordinal + " most recent", previous, flags=re.I)
        if re.fullmatch(r"(?:the )?(?:pdf|document|file|image)[.!]?", replacement, re.I):
            return re.sub(
                r"(?i)\blatest(?: one| file| pdf| document| image)?", "latest " + replacement.split()[-1], previous
            )
    verb = re.match(
        r"(?:(?:can|could|would) you |please )?(search (?:(?:youtube music|google|wikipedia|youtube) )?for|look up|open|play|calculate)\s+",
        previous,
        re.I,
    )
    return f"{verb[1]} {replacement}" if verb else replacement


@dataclass
class Goal:
    original: str
    generation: int
    completed: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    attempts: set = field(default_factory=set)
    selected: str = ""
    active: object = None
    remaining: list = field(default_factory=list)
    question: str = ""
    facts: dict = field(default_factory=dict)
    revision: int = 0

    def __post_init__(self):
        self.remaining = re.split(
            r"\s+(?:and then|then|and)\s+(?=go |open |select |switch |click |write |prepare )",
            self.original,
            flags=re.I,
        )

    def observe(self, scope, rows, revision=None):
        self.revision = self.revision + 1 if revision is None else revision
        if scope != self.active:
            self.selected = ""
            self.active = scope
        selected = [r["title"] for r in rows if r.get("selected")]
        self.selected = selected[0] if len(selected) == 1 else ""

    def remember_amount(self, document, visible_text):
        self.facts.pop("amount", None)
        matches = re.findall(
            r"(?i)\b(?:total due|amount due|invoice total)\s*[:=]?\s*(USD|INR|EUR|GBP|CAD|AUD|JPY|CHF|SGD|[$€£₹])\s*([0-9]+(?:,[0-9]{3})*\.[0-9]{2})(?!\d)",
            visible_text,
        )
        if len(matches) != 1 or not document:
            return False
        currency, amount = matches[0]
        self.facts["amount"] = (document, currency.upper(), amount)
        return True

    def draft_matches(self, document, contents, sent):
        expected = self.facts.get("amount")
        return bool(
            expected
            and expected[0] == document
            and sent is False
            and re.search(re.escape(expected[1]) + r"\s*" + re.escape(expected[2]) + r"(?!\d)", contents)
        )

    def note(self, op):
        if op.state == State.VERIFIED:
            self.completed.append((op.verb, op.evidence))
        else:
            self.failed.append((op.verb, op.state))

    def permit(self, op, revision, allowed):
        if not op.validate(self.generation, revision, allowed):
            return False
        token = (op.verb, op.target)
        if token in self.attempts:
            op.state = State.BLOCKED
            return False
        self.attempts.add(token)
        return True
