"""What the user asked Freefall to keep: facts, own commands, own words. Only on request, in plain files of this Windows user.

Facts leave the PC only with a request that they fit (`lines`). Secrets are refused, because the files are not encrypted.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from .cloud import permits_text
from .mind import AGAIN, GO, HOLD, QUIET, SKIP, STOP, agreed, bare, nod, quick, refused

FOLDER = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallLocal"
FILE = FOLDER / "memory.json"
WORDS = FOLDER / "words.txt"        # one per line: the ear reads it
MOST, MOST_WORDS, LONGEST = 200, 60, 200
SECRET = "I don't keep passwords, codes, bank details or long numbers."
LOCKED = "I can't open my memory right now. Please try again in a moment."
FULL = "My memory is full. Say “forget”, and what is not needed any more."

NUMBER = r"(?:\d|zero|oh|one|two|three|four|five|six|seven|eight|nine)"
CODE = re.compile(rf"\b(?:codes?|pin|combination|passwords?|passcode|key|login)\b.*\b{NUMBER}(?:[\s,.-]*{NUMBER}){{2}}|\b{NUMBER}(?:[\s,.-]+{NUMBER}){{5}}\b", re.I)
SMALL = set("a an the my your our his her its their i im you we he she they it is are am was were be that this these those of to in on at for from with and or "
            "about me what when who which how do does did have has had not please s t open close call say".split())


def _read(file, check):
    """(what is in it, whether it may be written again)"""
    free = True
    for one in (file, file.with_suffix(".bak")):
        try:
            return check(one.read_text("utf-8")), free
        except FileNotFoundError:
            pass
        except OSError:
            free = False            # in use: it must not be replaced by an empty one
        except (ValueError, TypeError, AttributeError, KeyError):
            pass
    return ([] if file == WORDS else dict(facts=[], commands={})), free


def _write(file, text):
    """Both copies get the new text, so nothing that was forgotten stays on the disk."""
    file.parent.mkdir(parents=True, exist_ok=True)
    for one in (file, file.with_suffix(".bak")):
        handle, name = tempfile.mkstemp(dir=file.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(text)
            os.replace(name, one)
        except OSError:
            Path(name).unlink(missing_ok=True)
            raise


def _facts(text):
    data = json.loads(text)
    facts, commands = data["facts"], data["commands"]
    if not isinstance(facts, list) or not all(isinstance(one, str) for one in [*facts, *commands, *commands.values()]):
        raise ValueError
    return dict(facts=facts, commands=dict(commands))


def _lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def load():
    """{"facts": [text], "commands": {phrase: request}}"""
    return _read(FILE, _facts)[0]


def words():
    return _read(WORDS, _lines)[0]


def _change(file, check, change):
    data, free = _read(file, check)
    if not free:
        return LOCKED
    if reason := change(data):
        return reason
    try:
        _write(file, "\n".join(data) if file == WORDS else json.dumps(data, ensure_ascii=False, indent=1))
    except OSError:
        return "I could not save that."
    return ""


def secret(text):
    return not permits_text(text) or bool(CODE.search(text))


def meaning(phrase):
    """Whether a phrase already does something for everybody."""
    key = bare(phrase)
    return key in STOP | HOLD | GO | SKIP | AGAIN | QUIET or agreed(key) or refused(key) or nod(key) or bool(quick(phrase))


def add(kind, *values):
    """Keep a fact, a command (phrase, request) or a word. "" or the reason why not, as it is spoken."""
    values = [" ".join(value.split()).strip(" .!?,") for value in values]
    if not all(re.search(r"[^\W_]", value) for value in values):
        return "I did not get that. Please say it in one go."
    if any(map(secret, values)):
        return SECRET
    if any(len(value) > LONGEST for value in values):
        return "That is too long for me to keep. Please say it in one short sentence."
    if kind == "word":
        word = values[0]
        if len(word) > 40 or len(word.split()) > 4 or re.search(r"\d{4}", word):
            return "That is no single word or name."

        def change(known):
            known[:] = [one for one in known if one.casefold() != word.casefold()]
            if len(known) >= MOST_WORDS:
                return f"I can keep {MOST_WORDS} words. Say “forget the word”, and one that is not needed any more."
            known.append(word)
        return _change(WORDS, _lines, change)
    if kind == "command":
        phrase, request = bare(values[0]), values[1]
        if len(phrase) < 2 or meaning(values[0]):
            return f"“{values[0]}” already means something. Please take other words."
        if len(phrase.split()) > 6:
            return "Please take a shorter phrase, up to six words."
        if agreed(bare(request)) or refused(bare(request)) and bare(request) not in STOP:
            return "An answer to my questions has to come from you each time."

    def change(data):
        if kind == "command":
            if bare(request) in {phrase, *data["commands"]}:
                return "A command can't call another one of yours. Please say what I should do."
            data["commands"].pop(phrase, None)
            data["commands"][phrase] = request
        else:
            data["facts"][:] = [one for one in data["facts"] if bare(one) != bare(values[0])] + values
        return FULL if len(data["facts"]) > MOST or len(data["commands"]) > MOST else ""
    return _change(FILE, _facts, change)


def content(text):
    """The words that say what a sentence is about: "my doctor's office" -> doctor, office."""
    plain = re.sub(r"['’]s?\b", "", text.casefold())
    return {word[:-1] if len(word) > 3 and word.endswith("s") else word for word in re.findall(r"[^\W_]+", plain)} - SMALL


def matches(asked):
    """What `asked` names: [(kind, text as the user would say it)]. Every word of it has to be there."""
    data, only = load(), re.match(r"\W*(?:the |my own )?(word|name|command|phrase)\s+(\S.*)", asked, re.I)
    kind = {"word": "word", "name": "word", "command": "command", "phrase": "command"}.get(only[1].lower()) if only else ""
    key, wanted = bare(only[2] if only else asked), content(asked)
    found = [] if kind else [("fact", fact) for fact in data["facts"] if key == bare(fact) or wanted and wanted <= content(fact)]
    if kind != "word":
        key_ = re.sub(r"^when i say ", "", key)
        found += [("command", phrase) for phrase in data["commands"] if phrase == key_]
    if kind != "command":
        found += [("word", word) for word in words() if bare(word) == key]
    return found


def drop(asked):
    """Forget what `asked` names, or "everything". What was forgotten, or None when it could not be."""
    data = load()
    gone = ([("fact", one) for one in data["facts"]] + [("command", one) for one in data["commands"]] + [("word", one) for one in words()]
            if bare(asked) == "everything" else matches(asked))
    texts = {kind: {text for one, text in gone if one == kind} for kind in ("fact", "command", "word")}

    def facts(data):
        data["facts"][:] = [one for one in data["facts"] if one not in texts["fact"]]
        data["commands"] = {phrase: request for phrase, request in data["commands"].items() if phrase not in texts["command"]}

    def own(known):
        known[:] = [one for one in known if one not in texts["word"]]
    if (texts["fact"] or texts["command"]) and _change(FILE, _facts, facts) or texts["word"] and _change(WORDS, _lines, own):
        return None
    return [text if kind == "fact" else f"the {kind} {text}" for kind, text in gone]


def lines(request):
    """The facts that share a word with a request, best first, newest before older: at most 8, and 600 characters."""
    wanted, facts = content(request), load()["facts"]
    fits = sorted(((len(wanted & content(fact)), n, fact) for n, fact in enumerate(facts) if wanted & content(fact)), reverse=True)
    out = []
    for *_, fact in fits[:8]:
        if sum(map(len, out)) + len(fact) > 600:
            break
        out.append(fact)
    return out
