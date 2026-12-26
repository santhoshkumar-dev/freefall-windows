"""Muscle memory. A program that the model has written and that worked (reflex.py) is kept. When the same page or app looks the same again and the user wants the same, this PC runs
it at once: nobody has to think about it a second time. When something is different, the model is asked as always, and is told what it has already.

They lie in a file of this Windows user, beside what Freefall remembers (memory.py), and can be emptied in the settings. What the user has typed is not in it.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import zlib
from pathlib import Path

from . import memory
from .mind import bare

MOST = 80  # so many are kept, and the ones that were not used for longest go
WORDS = 12  # ways to say it
APART = 0.012  # so much of the small picture may differ: a clock, a number, a cursor
# Words that only say “go”. Which game or what else is meant shows the page, so on one that looks the same as then they mean the same.
GO = re.compile(
    r"(?:(?:please|now|and|okay|ok|hey|freefall|can|could|would|will|you) )*(?:play|do|start|run|solve|finish|beat|win|try|repeat|go)"
    r"(?: (?:this|it|that|again|one|once|more|for|me|us|now|please|the|a|game|test|round|level|another|same|thing|here|time|by|yourself|on|quickly|fast))*"
)


TYPED = re.compile(r"""\btype\(\s*[fr]?(["'])(.+?)\1""")
SECRET = re.compile(r"\b(?:password|passwort|passcode|kennwort|pin|cvv)\b\s*[:=]", re.I)


def private(code):
    """Whether a program types something that belongs to the user alone. It is no sentence, so only its texts are looked at."""
    from .cloud import withheld

    return bool(SECRET.search(code) or any(withheld(m[2]) for m in TYPED.finditer(code) if len(m[2].strip()) > 3))


def file():
    return Path(os.environ.get("FFBENCH_HABITS") or memory.FOLDER / "habits.json")


def load():
    try:
        kept = json.loads(file().read_text("utf-8"))
        return (
            [
                one
                for one in kept
                if isinstance(one, dict) and isinstance(one.get("code"), str) and isinstance(one.get("place"), str)
            ]
            if isinstance(kept, list)
            else []
        )
    except (OSError, ValueError):
        return []


def save(kept):
    kept = sorted(kept, key=lambda one: -one.get("last", 0))[:MOST]
    try:
        memory._write(file(), json.dumps(kept))
    except OSError:
        pass  # the next time it is learned again


def clear():
    """All of them are forgotten. How many there were."""
    many = len(load())
    for one in (file(), file().with_suffix(".bak")):
        one.unlink(missing_ok=True)
    return many


def packed(shot):
    return base64.b64encode(zlib.compress(shot.tobytes(), 9)).decode() if shot is not None else ""


def unlike(text, shot):
    """How much of the window looks different from how it did then: the share of a small grey picture. 1 when nothing can be said."""
    if not text or shot is None:
        return 1.0
    from PIL import Image, ImageChops

    try:
        old = Image.frombytes("L", shot.size, zlib.decompress(base64.b64decode(text)))
    except (ValueError, zlib.error):
        return 1.0
    dots = ImageChops.difference(old, shot).point([0] * 16 + [255] * 240)
    return dots.histogram()[255] / (shot.size[0] * shot.size[1])


def known(place):
    """What was learned for this page or app, the last one first."""
    return sorted((one for one in load() if one["place"] == place and one["code"]), key=lambda one: -one.get("last", 0))


def tale(place):
    """What it took the last time here, when it did not work at the first try: the programs, and how each of them ended. With that the model writes one that does all of it."""
    return next((one["tale"] for one in load() if one["place"] == place and not one["code"] and one.get("tale")), "")


def remember(place, moves):
    """`moves`: [(program, what came of it)]"""
    text = "\n".join(f"{code.strip()[:1500]}\n-> {how[:500]}" for code, how in moves[-3:])
    if not private(text):
        save(
            [
                dict(place=place, code="", tale=text[:4000], last=round(time.time())),
                *(one for one in load() if one["place"] != place or one["code"]),
            ]
        )


def at_once(place, words, size, shot):
    """(the program that can run without a question to anybody, why there is none): the same place in the same size, it looks the same, the user wants the same, and it went well the last time."""
    said, why = bare(words), "new"
    for one in known(place):
        if one.get("bad"):
            why = "failed"
        elif tuple(one.get("size") or ()) != tuple(size):
            why = "size"
        elif said not in one.get("words", ()) and not GO.fullmatch(said):
            why = "words"
        elif (much := unlike(one.get("shot"), shot)) > APART:
            why = f"looks {100 * much:.1f}"
        else:
            return one, ""
    return None, why


def keep(place, words, what, code, seconds, scale, size, shot, took, title=""):
    """It worked. One for each place and size: the newer one takes the place of the older one."""
    from .cloud import withheld

    if private(code) or withheld(words):
        return None
    kept = load()
    old = next((one for one in kept if one["place"] == place and tuple(one.get("size") or ()) == tuple(size)), {})
    new = dict(
        place=place,
        title=title[:80],
        what=what[:120],
        code=code,
        seconds=seconds,
        scale=list(scale),
        size=list(size),
        shot=packed(shot),
        words=list(dict.fromkeys([bare(words), *old.get("words", ())]))[:WORDS],
        runs=old.get("runs", 0) + 1,
        took=round(took, 2),
        last=round(time.time()),
        bad=0,
    )
    save([new, *(one for one in kept if one is not old and (one["place"] != place or one["code"]))])
    return new


def drop(place, code):
    """This one is forgotten."""
    save([one for one in load() if one["place"] != place or one["code"] != code])


def went(habit, good):
    """It ran again. When it did not work, it does not begin by itself any more, and the second time it is gone."""
    kept = load()
    mine = next((one for one in kept if one["place"] == habit["place"] and one["code"] == habit["code"]), None)
    if not mine:
        return
    if good:
        mine.update(runs=mine.get("runs", 0) + 1, last=round(time.time()), bad=0)
    else:
        mine["bad"] = mine.get("bad", 0) + 1
    save([one for one in kept if one is not mine or mine["bad"] < 2])
