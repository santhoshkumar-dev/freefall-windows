"""What somebody reads out, letter by letter or in one word, and what it is for: a password, a code, a user name, a number.

It is only taken apart here. Nothing in this file keeps, logs or sends anything."""

from __future__ import annotations

import re
from typing import NamedTuple

from . import spelling
from .cloud import _numbers

# What the words before it say about it. The first that fits counts: a one-time password is a code.
WHAT = [
    (kind, re.compile(rf"\b(?:{words})\b", re.I))
    for kind, words in (
        (
            "code",
            r"o\.?\s?t\.?\s?p\.?|one[- ]?time (?:pass ?word|pass ?code|code|pin)|(?:verification|security|login|sign[- ]?in|confirmation|access|authenticat\w+|sms|text|\w+[- ]digit) (?:code|number)|2fa(?: code)?",
        ),
        ("card", r"(?:(?:credit|debit|bank|visa|master ?card) )?card(?: number)?"),
        ("cvv", r"cv[vc](?:2)?(?: (?:code|number))?"),
        ("expiry", r"expir(?:y|ation|es|e)(?: date)?|valid (?:till|until|thru|through)"),
        ("password", r"pass ?(?:word|phrase|code)s?"),
        ("pin", r"pin(?: (?:code|number))?"),
        ("user", r"user ?(?:name|id)|e-?mail(?: (?:address|id))?|login (?:name|id)"),
        ("phone", r"(?:phone|mobile|contact|cell|whatsapp)(?: number)?"),
        ("code", r"code"),
    )
]
DIGITS = {"code", "card", "cvv", "expiry", "pin", "phone"}  # these are numbers, when they can be read as one
# Names of signs that are no words of a password by accident.
SIGNS = {
    name: sign
    for name, sign in spelling.SYMBOLS.items()
    if " " in name
    or name
    in ("underscore", "hashtag", "hash", "asterisk", "ampersand", "dash", "hyphen", "slash", "backslash", "percent")
}
_START = re.compile(
    r"^\W*(?:(?:hey|hi|ok|okay|so|and|now|then|please|freefall|free fall|can you|could you|just|yes|yeah|it'?s|it is|that'?s|that is)\b[\s,.:]*)+",
    re.I,
)
_DO = re.compile(
    r"^(?:enter|type|put|fill|write|use|insert|key|punch|add|give|set)\b(?:\s+(?:in|it|this|that|down|there|here))*[\s,:]*",
    re.I,
)
_THE = re.compile(r"^(?:(?:the|my|this|a|an|your|for|as|new|old|current|same)\b\s*)+", re.I)
_IS = re.compile(r"^\W*(?:(?:is|are|was|to|as|it'?s|its|it is|equals?|with|number|here|goes|now)\b\W*)*", re.I)
_INTO = re.compile(
    r"[\s,]+(?:in|into|in to|for|as|on)\s+(?:the|that|this|my)\s+(.{2,40}?)(?:\s+(?:field|box|line|place))?[\s.!?]*$",
    re.I,
)
# What is to be done once it is written: “my password is …, log me in”.
_THEN = re.compile(
    r"(?<=\w)[\s,.;!]+(?:(?:and|then|now|so|please)\s+)*(?P<then>(?:log|sign) me in|(?:log|sign) in|(?:press|hit|click|tap)(?: on)?(?: the)? (?:enter|return|sign in|log ?in|continue|next|submit|okay|ok|verify|confirm)(?: button)?|"
    r"(?:submit|verify|confirm)(?: it| that)?|continue|go on)[\s.!]*$",
    re.I,
)
_END = re.compile(r"(?:[\s,.!?]*\b(?:please|thanks|thank you|okay|that'?s it|that is it|done)\b)+[\s,.!?]*$", re.I)


class Told(NamedTuple):
    what: str  # what it is for: "password", "code" ... "" when the words do not say it
    place: str  # what the field is called, as far as they said it
    text: str  # the characters
    plain: bool  # it was only read out, and nothing else is wanted but
    then: str = ""  # this, once it is written: "log me in"


_KINDS = "|".join(pattern.pattern[2:-2] for _, pattern in WHAT)
_NEXT = re.compile(
    rf"(?:[,.;]\s*(?:(?:and|then)\s+)?|\s+(?:and|then)\s+)(?:(?:the|my|your)\s+)*(?=(?:{_KINDS})(?:\s*(?:is\b|:|=)|\s+\S))",
    re.I,
)


def _what(words):
    return next((kind for kind, pattern in WHAT if pattern.search(words)), "")


def characters(heard, kind=""):
    """What is to be typed. "" when nothing can be made of it. Letters one by one stay as they were read out, words are put together: no
    password has a blank in it because somebody took a breath."""
    text = _numbers(heard.strip())
    if kind in DIGITS and re.search(r"\d", text) and not re.search(r"[^\W\d_]", text):
        return re.sub(r"\D", "", text)
    found, unknown = spelling.characters(text)
    if kind == "user" and re.search(r"\S\s+at\s+\S.*\sdot\s", heard, re.I):  # “omar at example dot com”
        return re.sub(
            r"\s+",
            "",
            re.sub(
                r"\s+dot\s+",
                ".",
                re.sub(r"\s+at\s+", "@", re.sub(r"[,!?]|\.(?=\s|$)", " ", heard.strip()), flags=re.I),
                flags=re.I,
            ),
        ).lower()
    if found and not unknown:
        return found
    for name in sorted(SIGNS, key=len, reverse=True):
        heard = re.sub(rf"\b{re.escape(name)}\b", f" {SIGNS[name]} ", heard, flags=re.I)
    parts, big, capital = [], False, False
    for word in re.findall(r"[^\s,;:\"“”]+", re.sub(r"(?<=\w)[.!?]+(?=\s|$)", "", _numbers(heard.strip()))):
        if word.casefold() in ("capital", "uppercase"):
            big = True
            continue
        one, strange = spelling.characters(_numbers(word))
        if (
            len(word) > 2
            and parts
            and len(parts[-1]) == 1
            and parts[-1].isupper()
            and word[0].casefold() == parts[-1].casefold()
            and capital
        ):
            parts[-1], capital = word[0].upper() + word[1:], False  # “capital H, Harbour”
            continue
        part = (
            one
            if one
            and not strange
            and (
                len(word) == 1
                or not word[0].isupper()
                and word.casefold() not in spelling.WORDS
                or re.search(r"\d", one)
            )
            else word
        )
        parts.append(part[:1].upper() + part[1:] if big else part)
        big, capital = False, big
    return "".join(parts)


def read_out(text):
    """Whether these words are nothing but characters, one after the other."""
    found, unknown = spelling.characters(_numbers(text))
    return bool(found) and not unknown


def told(text):
    """What somebody has read out, and what for."""
    rest = _END.sub("", _START.sub("", text.replace("’", "'").strip()))
    if after := _THEN.search(rest):
        found = told(rest[: after.start()])
        return (
            found._replace(then=after["then"])
            if found.plain and found.text and (found.what or len(found.text) > 2)
            else Told(found.what, found.place, found.text, False)
        )
    rest = _DO.sub("", rest)
    place = ""
    if (into := _INTO.search(rest)) and len(rest[: into.start()].strip()) > 0:
        place, rest = into[1].strip(), rest[: into.start()]
    kind = _what(place)
    bare = _START.sub("", _THE.sub("", rest))
    for near in (True, False):  # “Netflix password: blue bird 77” has a word or two before it
        for what, pattern in WHAT:
            m = pattern.match(bare) if near else pattern.search(bare)
            if near and m and re.match(rf"\s+(?:{_KINDS})\b", bare[m.end() :], re.I):
                continue  # “email password is …” is about the password
            if (
                m
                and (near or m.start() < 32 and re.match(r"\s*(?:is\b|:|=|,)", bare[m.end() :]))
                and (after := _IS.sub("", bare[m.end() :])).strip(" .,!?")
            ):
                return Told(what, place or m[0], characters(after, what), True)
    return Told(kind, place, characters(rest, kind), bool(place and kind) or read_out(rest))


def parts(text):
    """“My user name is omar and my password is tiger 77, log me in”: each of them for itself, in this order."""
    cuts = [m.span() for m in _NEXT.finditer(text)]
    pieces = [text[a:b] for a, b in zip([0, *(end for _, end in cuts)], [*(start for start, _ in cuts), len(text)])]
    found = [told(piece) for piece in pieces]
    return found if len(found) > 1 and all(one.plain and one.text and one.what for one in found) else [told(text)]


def begins(text):
    """Whether somebody has said what comes next, and then took a breath: “My password is …”. What it is for, or ""."""
    words = _START.sub("", text.replace("’", "'").strip())
    if not (
        m := re.fullmatch(
            rf"(?P<my>(?:(?:the|my|your|our|new|old|current)\s+)*)(?P<what>{_KINDS})(?P<is>\s*(?:is|equals|:|=|goes)?)[\s.,:!…-]*",
            words,
            re.I,
        )
    ) or not (m["my"] or m["is"].strip()):
        return ""
    return _what(m["what"])


def secret(text):
    """Whether these words hold a password, a code or the number of a card, said with its name. `cloud.withheld` knows it by its look."""
    found = told(text)
    if not found.text:
        return False
    return (
        found.what in ("code", "pin", "card", "cvv")
        and found.text.isdigit()
        and len(found.text) > 2
        or found.what == "password"
        and bool(
            re.search(r"\bpass ?(?:word|phrase|code)s?\b\W+(?:it'?s|it is|that'?s)\b", text.replace("’", "'"), re.I)
        )
    )


# What an answer begins with that is no password but another wish, or words about it.
_ELSE = re.compile(
    r"(?:(?:ok|okay|so|and|now|please|hey|hi|freefall|actually|but|oh|well|just|then)\W+)*(?:(?:sign|log)(?: ?in| on| out| up| me)?|open|close|click|press|tap|go|search|find|look|scroll|stop|cancel|wait|hold|skip|never ?mind|forget|forgot|play|pause|"
    r"switch|show|read|tell|send|call|delete|remove|clear|erase|retry|retray|try|repeat|undo|use (?:(?:my|the|a|an|another) )?(?:google|saved|different|other|passkey|fingerprint|authenticator|old|same|apple|facebook)|google|facebook|apple|passkey|"
    r"why|what|which|where|who|when|how|can|could|do|does|did|is|are|will|would|shall|should|i (?:do|don|did|can|could|for|forgot|forget|lost|want|need|will|have|am|m|haven|think|already)|it (?:is |s )?(?:wrong|not|correct|right|already|saved)|"
    r"no|not|nope|don|yes|yeah|yep|sure|later|there|that|you|let|we|minimi[sz]e|maximi[sz]e|create|generate|change|reset|first|second|third|next|back|the (?:first|second|last|other|saved|same))\b",
    re.I,
)
_MIXED = re.compile(
    r"(?!\d+(?:st|nd|rd|th)\b)(?=[^\s]*[^\W\d_])(?=[^\s]*\d)[^\s,.;]{3,}|[^\W_][@#$%^&*!_][^\W_]", re.I
)  # tiger77, T@iger
_MAIL = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|[\w.+-]+(?:\s+dot\s+\w+)*\s+at\s+(?!the rate\b)[\w-]+(?:\s+dot\s+\w+)+", re.I
)


# No, I do not want that, I do not know it, I have forgotten it: in the languages that the ear writes in their own letters
_NOT = re.compile(
    "வேண்டா|வேணா|இல்ல|தெரியா|தெரியல|மறந்து|விடு|அப்புறம்|ஏன்|என்ன|எதுக்கு|नहीं|नही|मत|भूल|पता नह|छोड़|रहने दो|बाद में|क्यों|क्या|వద్దు|లేదు|తెలియ|మర్చి|ఎందుకు|ಬೇಡ|ಇಲ್ಲ|ಗೊತ್ತಿಲ್ಲ|ಮರೆತ|വേണ്ട|ഇല്ല|അറിയില്ല|മറന്നു|না|জানি না|ভুলে|नको|नाही|ના|નથી|ਨਹੀਂ|نہیں"
)


def _spelled(text):
    """Whether characters are read out here, whatever word stands between them."""
    heard = _numbers(text)
    for name in sorted((name for name in spelling.SYMBOLS if len(name) > 3), key=len, reverse=True):
        heard = re.sub(rf"\b{re.escape(name)}\b", " @ ", heard, flags=re.I)
    words = re.findall(r"[^\s,.;:]+", heard)
    single = sum(len(word) == 1 or word.isdigit() for word in words)
    return single >= 3 and single >= 0.5 * len(words)


def answer(text, asked, question="", letters=""):
    """What somebody says to a question for something secret: [Told]. It belongs to nobody but this PC, so all counts as the answer that is not clearly something else: then None.
    A Told without text: it was meant as an answer, and cannot be typed. `letters`: the same phrase in English letters, when the ear wrote it in those of another language."""
    from . import tongues

    text = " ".join(text.replace("’", "'").split())
    if (
        (m := re.match(r"(?:(?:no|nope|make(?: it)?|change it to|try)\b[\s,.]*)+(?=\S)", text, re.I))
        and (rest := text[m.end() :])
        and (re.search(r"\d", _numbers(rest)) or _spelled(rest) or re.match(r"it'?s\b|it is\b", rest, re.I))
    ):
        return answer(rest, asked, question)  # “No, it's Tiger 78”
    figures = len(re.findall(r"\d", _numbers(text)))
    tight = _spelled(text) or bool(_MIXED.search(text)) or figures >= 3 and len(text.split()) <= 8
    if not tight and (_ELSE.match(text) or len(text.split()) > 25 or tongues.WANTS.search(text) or _NOT.search(text)):
        return None
    nothing = Told(asked, "", "", False)
    before = []
    if asked == "password" and (mail := _MAIL.search(text)) and re.search(r"user|e-?mail|login", question, re.I):
        before = [Told("user", "", characters(mail[0], "user"), True)]
        text = " ".join((text[: mail.start()] + " " + text[mail.end() :]).split()).strip(" .,;")
        text = re.sub(
            r"^(?:and|then|with)\b\W*",
            "",
            re.sub(r"(?i)\bmy (?:e-?mail|user ?name)(?: address)? is\b", "", text).strip(" ,."),
            flags=re.I,
        )
        if not text:
            return before
    if tongues.OTHER.search(text):
        plain = (
            letters
            and not tongues.OTHER.search(letters)
            and (_spelled(letters) or _MIXED.search(letters) or len(letters.split()) < 4)
        )  # a whole sentence would only be a translation
        return plain and answer(letters, asked, question) or [*before, nothing]
    found = told(text)
    if not (found.what == asked and found.plain):
        rest, then = _END.sub("", _START.sub("", text)), found.then
        if after := _THEN.search(rest):
            rest, then = rest[: after.start()], after["then"]
        rest = _START.sub("", _IS.sub("", _DO.sub("", rest)))
        found = Told(asked, "", characters(rest, asked), True, then)
    if asked in DIGITS and not found.text.isdigit():
        return [*before, nothing]
    return [*before, found if found.text else nothing]


def wants(question):
    """What a question of Freefall asks for, when that is nobody else's business: "password", "code", "pin", "card" or "cvv". Else "".
    “Shall I enter the code?” and “Which card shall I use?” ask for something else."""
    for sentence in re.split(r"(?<=[.?!:\n])\s+", question.replace("’", "'")):
        if re.match(
            r"\W*(?:(?:shall|should|may|can|could|do|did) (?:i|we|it)|do you|did you|is|are|was|does)\b", sentence, re.I
        ):
            continue
        for asks in re.finditer(
            r"\b(?:say|tell|spell|enter|type|give|need|read out|what(?:'?s| is| are))\b", sentence, re.I
        ):
            rest = sentence[asks.end() :][:70]
            hit = min(
                (
                    (m.start(), n, m.end(), kind)
                    for n, (kind, pattern) in enumerate(WHAT)
                    if (m := pattern.search(rest))
                ),
                default=None,
            )
            if hit and hit[3] == "user" and re.search(r"\bpass ?(?:word|phrase|code)\b", rest[hit[2] :], re.I):
                return "password"  # “your email address and password”
            if (
                hit
                and hit[3] in ("password", "code", "pin", "card", "cvv")
                and not re.match(
                    r"\W*(?:manager|field|page|box|reset|hint|settings?|screen|again\?)\b", rest[hit[2] :], re.I
                )
            ):
                return hit[3]
    return ""
