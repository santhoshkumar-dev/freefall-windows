"""What Freefall is called. Its own name always works, and the user may give it another one: “Hey Ada, open my mail”.

The ear writes such a name as it hears it: Eida for Ada, Skye for Skyle, and in the middle of another language in the letters of that one. So it is compared by its sound, and only
where somebody calls, at the beginning of a phrase. Behind a “hey” it may be a little off. Without one it has to sound exactly like it, and something has to follow that is
said to an assistant: “Luna called me” is about somebody else."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from . import tongues

FREEFALL = "Freefall"
# Short, clear for both ears, and no everyday words. Each was read to them by two voices.
EASY = ("Ada", "Skyle", "Luna", "Leo", "Nova", "Iris")
HEY = {"hey", "hi", "hai", "hello", "helo", "halo", "ok", "okay", "oi", "ei", "he", "yo"}
# What somebody says to an assistant right behind its name
_VERB = re.compile(
    r"\W*(?:open|close|click|go|search|find|look|play|pause|type|write|note|add|read|tell|show|switch|scroll|press|start|stop|make|create|send|reply|turn|set|undo|copy|paste|what|who|how|when|where|why|can|could|"
    r"please|wake|listen|minimi[sz]e|maximi[sz]e|take|put|move|save|download|help|wait|continue|cancel|draw|mark|remind|sleep)\b",
    re.I,
)
_VOWELS = {
    "A": "a",
    "AA": "a",
    "I": "i",
    "II": "i",
    "U": "u",
    "UU": "u",
    "E": "e",
    "EE": "e",
    "AI": "ai",
    "O": "o",
    "OO": "o",
    "AU": "au",
    "SHORT E": "e",
    "SHORT O": "o",
    "CANDRA E": "e",
    "CANDRA O": "o",
    "VOCALIC R": "ri",
}

name = ""  # the one that the user has given it. "" for none


def use(new):
    """From now on it listens to this name as well."""
    global name
    name = " ".join(str(new or "").split()) if not problem(new) else ""


def now():
    """What to say to it: the user's own name for it, else Freefall."""
    return name or FREEFALL


def letters(text):
    """In English letters, whatever script it was written in: லூனா and लूना are both “luna”. Only to compare how it sounds."""
    out = []
    for char in unicodedata.normalize("NFC", text.casefold()):
        if char.isascii():
            out.append(char if char.isalnum() else "")
            continue
        told = unicodedata.name(char, "")
        if m := re.search(r" VOWEL SIGN ([A-Z ]+)$", told):
            if out and out[-1].endswith("a"):
                out[-1] = out[-1][:-1]  # a consonant has an “a” of its own, until something else is said
            out.append(_VOWELS.get(m[1], ""))
        elif "SIGN VIRAMA" in told:
            if out and out[-1].endswith("a"):
                out[-1] = out[-1][:-1]
        elif "ANUSVARA" in told or "CANDRABINDU" in told:
            out.append("n")
        elif told.startswith("LATIN"):
            out.append(unicodedata.normalize("NFD", char)[0])
        elif m := re.search(r" LETTER ([A-Z ]+)$", told):
            out.append(_VOWELS[m[1]] if m[1] in _VOWELS else re.sub(r"(.)\1+", r"\1", m[1].split()[-1].lower()))
    return "".join(out)


def _key(text):
    """How it sounds, roughly: three vowels, and no difference between d and t, which some languages do not write."""
    text = letters(text)
    for old, new in (
        ("ph", "f"),
        ("ck", "k"),
        ("sh", "s"),
        ("ch", "s"),
        ("qu", "k"),
        ("x", "ks"),
        ("oo", "u"),
        ("ee", "i"),
        ("ea", "ia"),
    ):
        text = text.replace(old, new)
    text = (
        re.sub(r"(?<=[^aeiou]{1}[aeiouy][^aeiouy])e$", "", text) if len(text) > 3 else text
    )  # Skyle: the last letter is not heard
    text = text.translate(
        str.maketrans(dict(e="i", y="i", o="u", w="u", c="k", q="k", g="k", d="t", b="p", z="s", j="s", v="f", h=""))
    )
    return re.sub(r"(.)\1+", r"\1", text)


def alike(heard, wanted):
    """Whether this can be the name, behind a “hey”."""
    a, b = _key(heard), _key(wanted)
    if not a or not b:
        return False
    if a == b or SequenceMatcher(None, a, b).ratio() >= 0.8:
        return True
    bones = [re.sub(r"[aiu]", "", one) for one in (a, b)]
    tones = [re.findall(r"[aiu]+", one) for one in (a, b)]
    return (
        bool(bones[0])
        and bones[0] == bones[1]
        and len(tones[0]) == len(tones[1])
        and 2 * sum(p[-1] == q[-1] for p, q in zip(*tones)) >= len(tones[0])
    )


def call(text):
    """What follows behind the call that a phrase begins with, "" when that was all. None when nobody is called."""
    words = text.split()
    at = 0
    while at < len(words) and letters(words[at]) in HEY:
        at += 1
    for one in (FREEFALL, name) if name else (FREEFALL,):
        size = len(one.split()) + (one == FREEFALL)  # the ear also writes “free fall”
        for many in range(size, 0, -1):
            some = words[at : at + many]
            if len(some) < many:
                continue
            said, rest = "".join(some), " ".join(words[at + many :])
            if at and alike(said, one) if one != FREEFALL else letters(said) == "freefall":
                return rest
            if not at and one != FREEFALL and _key(said) == _key(one):
                sure = len(letters(one)) > 3 or letters(said) == letters(one)
                if sure and (
                    not rest or re.search(r"[,.!?:]$", some[-1]) or _VERB.match(rest) or tongues.WANTS.search(rest)
                ):
                    return rest
            # “Hanova”, “Himayath”: it was heard as one word with the “hey”
            if (
                not at
                and one != FREEFALL
                and many == 1
                and len(letters(one)) > 3
                and (m := re.match(r"h(?:ey|ei|ai|ay|a|i|e)(.{3,})", letters(said)))
                and _key(m[1])[: len(_key(one))] == _key(one)
            ):
                return rest
    return None


def plain(text):
    """The phrase with “Freefall” in place of the user's own name for it: everything else in this program knows only that one."""
    if (
        not name
        or (rest := call(text)) is None
        or letters("".join(text.split()[:3])).startswith(
            ("freefall", "heyfreefall", "hifreefall", "okfreefall", "okayfreefall")
        )
    ):
        return text
    return f"{FREEFALL}, {rest}" if rest else FREEFALL


def by_name(text):
    """The same for a few fixed phrases with the name at their end: “close Ada”."""
    return re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", FREEFALL, text, flags=re.I) if name else text


def there(text):
    """Whether somebody calls it here. Then it counts from any distance."""
    return bool(re.search(r"\bfree ?fall\b", text, re.I)) or bool(name) and call(text) is not None


def problem(new):
    """Why this cannot be its name, in plain words. "" when it can."""
    new = " ".join(str(new or "").split())
    if not new or letters(new) == "freefall":
        return ""
    heard = letters(new)
    if len(new.split()) > 2 or len(new) > 24 or re.search(rf"[^\w\s'’{tongues.LETTERS}-]|[\d_]", new):
        return "A name has one or two words, and only letters."
    if len(heard) < 3 or not re.search(r"[aeiouy]", heard):
        return "That is too short to be heard for sure. Take a name with two syllables, such as Luna."
    if (
        heard in HEY
        or _VERB.fullmatch(new)
        or heard
        in {
            "yes",
            "no",
            "yeah",
            "sure",
            "now",
            "call",
            "book",
            "order",
            "will",
            "would",
            "then",
            "this",
            "that",
            "here",
            "there",
            "the",
            "and",
            "enough",
            "thanks",
            "thank",
            "sorry",
            "again",
            "back",
            "next",
            "one",
            "two",
            "three",
        }
    ):
        return f"“{new}” is an everyday word, so I would think all the time that you call me. Take another name."
    return ""


def told():
    """What the model should know about it. "" when there is only Freefall."""
    return (
        f"The user calls you {name}. It is your name as well as Freefall, and what is said to {name} is said to you."
        if name
        else ""
    )


_WISH = re.compile(
    r"\W*(?:(?:please|hey|hi|okay|ok|so|and|now|from now on|freefall|free fall)\W+)*(?:(?:i(?: (?:want to|would like to|will|am going to|wanna)|['’]?(?:ll|d like to|m going to))|can i|may i|could i|let me|let us|we will|i want you to be) ?(?:call(?:ed)? you|name you|called)|"
    r"(?:change|set) your name (?:to|into)|your (?:new )?name (?:is(?: now)?|will be|should be|shall be)|you are (?:now )?called|you will be called|(?:listen|answer|respond|react) to the (?:name|word)|be called)\s+(.{2,30}?)"
    r"(?:\W+(?:from now on|now|instead|please|always|okay|ok))*\W*",
    re.I,
)


def wish(text):
    """The name that somebody wants to give it, "" for its own one again. None when this is no such wish."""
    if not (m := _WISH.fullmatch(" ".join(text.split()))):
        return None
    new = re.sub(r"^(?:just|by|as|again)\s+", "", m[1].strip(" .,!?“”\"'"), flags=re.I)
    if re.fullmatch(
        r"(?:freefall|free fall)(?: again)?|(?:your )?(?:own|old|real|normal|first|usual)(?: name)?(?: again)?",
        new,
        re.I,
    ):
        return ""
    if re.match(r"(?:a|an|the|my|when|if|later|tomorrow|back|what|not)\b", new, re.I) or re.search(r"\d", new):
        return None  # “I will call you later”
    return " ".join(word[:1].upper() + word[1:] for word in new.split())
