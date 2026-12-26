"""How names sound: finds the name on the screen that was meant when something similar was heard. “Mirasha” is Meera Shah then. The ear and everything that looks for a name use it."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .names import _sound

OFFERED = 6  # so many names at most
LEAST = 2.0  # a name counts when it explains at least so many of the letters heard, beyond what fits by chance,
SHARE = 0.5  # and at least such a part of what the best one explains. Unsuitable names lead astray
WIDEST = 12  # so many words at most are compared with one name
SURE = 0.95  # a word that was heard at least so well is not doubted (499 recordings, 2026-12-24)


def own_words(path, limit=60):
    """The user's own words, the newest last. Read again for every phrase, so a new one counts at once."""
    try:
        return (
            [word for line in Path(path).read_text("utf-8").splitlines() if (word := line.strip())][-limit:]
            if path
            else []
        )
    except (OSError, ValueError):
        return []


# ---- names that sound alike

_BONES = [
    (re.compile(pattern), plain)
    for pattern, plain in (
        (r"[^a-z0-9 ]", ""),
        (r"(?<=[aeo])w(?![aeiou])", ""),
        (r"\bkn", "n"),
        (r"sch|tch|ch|sh|zh", "S"),
        (r"ph", "F"),
        (r"th", "T"),
        (r"gh", "K"),
        (r"dg", "S"),
        (r"ck", "K"),
        (r"c(?=[eiy])", "S"),
        (r"x", "KS"),
        (r"[ckq]", "K"),
        (r"g(?=[eiy])", "S"),
        (r"g", "K"),
        (r"[szj]", "S"),
        (r"[dt]", "T"),
        (r"[bp]", "P"),
        (r"[fvw]", "F"),
        (r"[mn]", "N"),
        (r"l", "L"),
        (r"r", "R"),
        (r"[aeiouyh ]", ""),
        (r"(.)\1+", r"\1"),
    )
]


_SPOKEN = (
    dict(
        zip(
            "bcdfghjklmnpqrstuvwxyz",
            "bee see dee ef jee aitch jay kay el em en pee kyu ar es tee you vee double ex wai zee".split(),
        )
    )
    | dict(zip("0123456789", "zero wan tu three for five six seven eight nine".split()))
    | dict(two="tu", to="tu", too="tu", four="for", one="wan")
)


def _letters(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def aloud(text):
    """Written as it is spoken: "2 mil G" is "tu mil jee", and "high" has nothing at its end."""
    text = " ".join(_SPOKEN.get(word, word) for word in re.sub(r"[^\w ]|_", "", _letters(text)).split())
    return re.sub(r"igh", "i", re.sub(r"(?<=l)g\b", "j", text))


@lru_cache(4096)
def bones(text):
    """The consonants, those that are mixed up as one: what stays of a name however it is misheard."""
    text = aloud(text)
    for pattern, plain in _BONES:
        text = pattern.sub(plain, text)
    return text


def _within(name, heard):
    """How well the bones of a name fit somewhere into those of a phrase, from 0 to 1."""
    row = [0] * (len(heard) + 1)
    for n, a in enumerate(name, 1):
        before, row = row, [n] + [0] * len(heard)
        for k, b in enumerate(heard, 1):
            row[k] = min(before[k] + 1, row[k - 1] + 1, before[k - 1] + (a != b))
    return 1 - min(row) / len(name)


def _plain(text):
    return re.sub(r"\W", "", _letters(text))


@lru_cache(4096)
def _sounds(text):
    return "".join(map(_sound, aloud(text).split()))


def _shared(name, parts):
    """How many letters of a name are heard at the best place, beyond what fits by chance."""
    best = 0
    for part in parts:
        if 0.5 < len(part) / len(name) < 2:
            match = SequenceMatcher(None, name, part, autojunk=False)
            if (
                len(name) * (2 * match.real_quick_ratio() - 1) > best
                and len(name) * (2 * match.quick_ratio() - 1) > best
            ):
                best = max(best, len(name) * (2 * match.ratio() - 1))
    return best


# What to do, not whom or what it is about: "Play" is no reason to think of a playlist
_FRAME = set(
    "freefall hey please can could would will you i want to the a an play open click press tap select choose pick show find search close start call send message tell write reply read go switch put add on in with for me "
    "song video playlist album chat name called named".split()
)
_SMALL = _FRAME | set(
    "what is are was it this that these and or of at by from my your his her how when where who which do does did there here".split()
)  # words that are no part of a name on their own


def alike(names, words):
    """The few names that sound like something in the phrase, the likeliest one last, where it helps most.

    `words`: what was heard, and how sure that is. Of a chat only the name is offered, not the message behind it."""
    said = " ".join(word for word, _ in words).casefold()
    words = [(re.sub(r"['’]s\b", "", word), chance) for word, chance in words]
    same = {_sound(plain): plain for word, _ in words if word[:1].isupper() and len(plain := _plain(word)) > 2}
    while len(words) > 1 and words[0][1] >= SURE and _plain(words[0][0]) in _FRAME:
        words = words[1:]
    unsure, telling = (
        {n for n, (_, chance) in enumerate(words) if chance < SURE},
        {n for n, (word, _) in enumerate(words) if _plain(word) not in _SMALL},
    )
    spans = [
        (at, at + size)
        for size in range(1, min(WIDEST, len(words)) + 1)
        for at in range(len(words) - size + 1)
        if not unsure.isdisjoint(range(at, at + size)) and not telling.isdisjoint(range(at, at + size))
    ]
    written, spoken = [
        {"".join(plain(word) for word, _ in words[a:b]) for a, b in spans} - {""} for plain in (_plain, _sounds)
    ]
    phrase, found = bones(" ".join(word for word, _ in words)), {}
    for name in dict.fromkeys(names):
        parts, best, offer = name.split(), 0, ""
        for size in (
            dict.fromkeys((len(parts), *range(1, min(3, len(parts) - 1) + 1))) if unsure else ()
        ):  # behind the name may be the message
            piece = " ".join(parts[:size])
            own, plain = bones(piece), _plain(piece)
            if (
                len(plain) < 3
                or plain in written
                or own
                and _within(own, phrase) < (0.5 if len(own) > 4 else 0.66 if len(own) > 2 else 1)
            ):
                continue
            much = max(_shared(plain, written), _shared(_sounds(piece) or "-", spoken))
            if much > best + (1 if best else 0):  # a part of a name has to fit clearly better than all of it
                best, offer = much, piece
        if best >= LEAST:
            found[offer] = max(best, found.get(offer, 0))
        else:
            for part in parts[:2]:  # "Mira" is written with full confidence where Meera is on the screen
                plain = _plain(part)
                if part[:1].isupper() and len(plain) > 2 and same.get(_sound(plain), plain) != plain:
                    found[part] = max(1, found.get(part, 0))
    near = sorted((name for name in found if name.casefold() not in said), key=found.get)[-OFFERED:]
    return [name for name in near if found[name] >= SHARE * found[near[-1]]]


def _apart(a, b):
    """How many letters have to be changed to get from one to the other."""
    row = range(len(b) + 1)
    for n, x in enumerate(a, 1):
        before, row = row, [n]
        for k, y in enumerate(b, 1):
            row.append(min(before[k] + 1, row[-1] + 1, before[k - 1] + (x != y)))
    return row[-1]


def _consonants(heard, name):
    """Every consonant is where it belongs: Rain is not Train."""
    a, b = [[bones(word) for word in text.split()] for text in (heard, name)]
    return (
        a == b if len(a) == len(b) else re.sub(r"(.)\1+", r"\1", "".join(a)) == re.sub(r"(.)\1+", r"\1", "".join(b))
    )  # “Educart” for “Add to cart”


def _same(heard, name):
    """The same sounds. A short name has to have all of them: Mario is not Maria."""
    own = _sounds(name)
    return bool(own) and _consonants(heard, name) and _apart(_sounds(heard), own) <= len(own) // 8


def _nearly(heard, name):
    """A vowel or the end is another one: "two milg" for "Tu Mil Jaaye"."""
    a, b = _sounds(heard), _sounds(name)
    return len(b) > 5 and _consonants(heard, name) and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8


def _with(words, name, fits):
    """The phrase with a name written as on the screen, at the first place that it fits; None when there is no such place."""
    size = len(name.split())
    for size in dict.fromkeys((size, size - 1, size + 1)):
        for at in range(len(words) - size + 1) if size else ():
            head, core, tail = re.fullmatch(
                r"(\W*)(.*?)((?:['’]s)?\W*)", " ".join(word for word, _ in words[at : at + size]), re.S
            ).groups()
            sure = min(chance for _, chance in words[at : at + size])
            if core and fits(core, name, sure):
                return [*words[:at], *((word, sure) for word in (head + name + tail).split()), *words[at + size :]]
    return None
