"""From one app or window to another. It knows every open window by what Windows calls its program and by its title, so nobody has to look for it in the taskbar,
and an app that nobody has listed here is as easy to reach as Edge. The titles are compared on this PC."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import launcher as L, window_actions as WA, winutil as wu

NTH = dict(
    first=1,
    second=2,
    third=3,
    fourth=4,
    fifth=5,
    sixth=6,
    **{f"{n}{end}": n for n, end in ((1, "st"), (2, "nd"), (3, "rd"), (4, "th"), (5, "th"), (6, "th"))},
)
OTHER = {"other", "another", "next", "different"}
WINDOW = re.compile(r"\b(?:windows?|apps?|applications?|programs?)\b", re.I)
FILL = WA.FILLER | {"to", "for", "with", "and", "please", "called", "named", "number", "is"}
APPS, LONG = 12, 60  # so many apps are told, and so much of a title
# “go to the second Claude window”, said as plainly as that
GOES = re.compile(
    r"(?:(?:ok(?:ay)?|now|please|so|and|no|i said|i mean|i meant|yeah|can you|could you)[\s,]+)*(?:(?:go|switch|change|jump|move)(?: (?:back|over))? to|focus(?: on)?|bring up|(open|show)(?: me)?)\s+(.{2,90})",
    re.I,
)
MORE = re.compile(
    r"[,;:]|\b(?:and|then|but|not|don.?t|tabs?|pages?|sites?|websites?|links?|posts?|chats?|messages?|folders?|files?|videos?|songs?|buttons?|settings?|new)\b",
    re.I,
)


@dataclass
class Found:
    """`win`: the one that is meant. `several`: the windows of the app that is meant, when it is not clear which. `sure`: from 0 to 1. `how`: number, other, title, app."""

    win: wu.Window | None = None
    several: list = field(default_factory=list)
    sure: float = 0.0
    how: str = ""


def windows(own=0):
    """What a person would call an open window, the one in front first."""
    return [
        w for w in WA.app_windows(own) if not wu.is_tool(w.hwnd) and not wu.is_float(w) and not wu.protected_reason(w)
    ]


def title(w):
    """The title without the name of the app."""
    text = re.sub(r"\s+and \d+ more pages?\b.*$", "", w.title.replace("\u200b", ""), flags=re.I)
    parts = WA._title_parts(text)
    while len(parts) > 1 and any(WA.similarity(parts[-1], name) > 0.9 for name in (*app_names(w), "personal")):
        parts.pop()
    return re.sub(r"^\(\d+\)\s*", "", " - ".join(parts))


def app_names(w):
    """What the app may be called, without what stands in this window."""
    names = [
        WA.display_name(w),
        *WA.EXE_NAMES.get(w.exe, ()),
        *(n for n, (_, owner) in L.APPS.items() if owner == w.exe),
        wu.product(w.pid),
    ]
    if w.app.lower() not in ("applicationframehost", "explorer", "javaw", "python", "pythonw"):
        names.append(w.app)
    return [n for n in dict.fromkeys(WA._norm(n) for n in names) if n]


def groups(own=0):
    """{app: its windows}. The windows of one app keep their order, whichever was used last: “the second one” stays the second one."""
    out = {}
    for w in windows(own):
        out.setdefault(WA.display_name(w), []).append(w)
    return {name: sorted(some, key=lambda w: w.hwnd) for name, some in out.items()}


def quoted(w):
    from .cloud_drive import masked

    text = title(w)
    return f'"{masked(text[:LONG])}{"…" if len(text) > LONG else ""}"'


def numbered(name, some, front=0):
    return ", ".join(
        f"{name} {n} {quoted(w)}" + (" in front" if w.hwnd == front else "") for n, w in enumerate(some, 1)
    )


def told(front=None, own=0):
    """What is open besides the window in front, for the model. The titles only of apps with several windows: there somebody has to choose."""
    here = getattr(front, "hwnd", 0)
    return [
        f"{name} with {len(some)} windows: {numbered(name, some, here)}" if len(some) > 1 else name
        for name, some in groups(own).items()
        if len(some) > 1 or some[0].hwnd != here
    ][:APPS]


def _same(a, b):
    from .names import _sound

    return a == b or len(a) > 3 and (_sound(a) == _sound(b) or SequenceMatcher(None, a, b).ratio() >= 0.8)


def _titled(words, w):
    """How many of these words the title has, when it has nearly all of them."""
    names, there = {word for name in app_names(w) for word in name.split()}, WA._norm(title(w)).split()
    words = [word for word in words if word not in names or word in there]
    hits = sum(any(_same(word, one) for one in there) for word in words)
    return hits if words and hits >= 0.8 * len(words) else 0


def find(words, own=0):
    """Which open window is meant by these words, of the model or of the user."""
    said = WA._norm(words).split()
    number = next((NTH[word] for word in said if word in NTH), 0)
    other = bool(OTHER & set(said))
    rest = [word for word in said if word not in FILL and word not in NTH and word not in OTHER]
    last = int(rest[-1]) if len(rest) > 1 and re.fullmatch(r"[1-9]", rest[-1]) else 0
    some, here = groups(own), (front.hwnd if (front := wu.foreground()) else 0)
    if not some or not rest:
        return Found()

    def app(phrase):
        """[(how well it fits, the windows)], the best first"""
        return sorted(
            (
                (
                    max(
                        WA.similarity(phrase, n) * (0.85 if n in WA.GENERIC else 1)
                        for w in wins[:1]
                        for n in app_names(w)
                    ),
                    wins,
                )
                for wins in some.values()
            ),
            key=lambda one: -one[0],
        )

    whole = app(" ".join(rest))
    if last and not number and whole[0][0] < 0.97:  # “Claude 2”
        number, rest = last, rest[:-1]
        whole = app(" ".join(rest))
    best, wins = whole[0]
    if best < 0.97 and not number:
        hits = sorted(((_titled(rest, w), w) for one in some.values() for w in one), key=lambda one: -one[0])
        if hits[0][0] > 1 and (len(hits) == 1 or hits[0][0] > hits[1][0]):
            return Found(hits[0][1], sure=min(1.0, hits[0][0] / 3), how="title")
    if best < 0.75 or len(whole) > 1 and best < 0.97 and best - whole[1][0] < 0.05:
        return Found()
    if number:
        return Found(wins[number - 1], sure=best, how="number") if number <= len(wins) else Found()
    if other:
        left = [w for w in wins if w.hwnd != here]
        return (
            Found(left[0], sure=best, how="other")
            if len(left) == 1 and len(left) < len(wins)
            else Found(several=wins, sure=best, how="other")
        )
    if len(wins) > 1 and any(w.hwnd == here for w in wins):
        return Found(several=wins, sure=best, how="app")
    order = [w for w in windows(own) if any(w.hwnd == one.hwnd for one in wins)]
    return Found(
        min(order, key=lambda w: (bool(wu.AUTH_TITLE.search(w.title)), wu.minimised(w.hwnd))), sure=best, how="app"
    )


BACK = re.compile(
    r"(?:(?:ok(?:ay)?|now|please|and|can you)[\s,]+)*(?:(?:go|switch|change|jump)(?: back)? to (?:the )?(?:(?:previous|last|other) (?:app|window)|(?:app|window) (?:from )?before)|switch back|(?:the )?previous (?:app|window)|switch (?:apps|windows))",
    re.I,
)


def clear(said, own=0):
    """The window that a sentence asks for so plainly that the model has nothing to decide. None: somebody has to think about it."""
    if BACK.fullmatch(" ".join(said.split()).strip(" .!?")):
        return win.hwnd if (win := before(own)) else None
    m = GOES.fullmatch(" ".join(said.split()).strip(" .!?"))
    if not m or MORE.search(m[2]) or re.search(r"\.[a-z]{2,}\b|://", m[2], re.I):
        return None
    named = bool(
        WINDOW.search(re.sub(r"\bwindows (?=\w)", "", m[2], flags=re.I))
    )  # “Freefall Windows voice …” is a title
    if (
        m[1]
        and not named
        or L.normalize(m[2]) in {*L.known_apps(), *L.SITES}
        and WA._norm(m[2]) not in {n for w in windows(own) for n in app_names(w)}
    ):
        return None  # “go to Microsoft To Do” is no wish for Microsoft Edge
    found = find(m[2], own)
    if not found.win or (front := wu.foreground()) and front.hwnd == found.win.hwnd:
        return None
    if found.how == "app" and not named and 0.88 <= found.sure < 0.97 and alone(m[2], own):
        return found.win.hwnd  # “go to cloud code”: nothing else that is open sounds like it
    enough = {
        "number": named and found.sure >= 0.8,
        "other": found.sure >= 0.97 or named and found.sure >= 0.8,
        "title": found.sure >= 1 or named,
        "app": found.sure >= (0.8 if named else 0.97),
    }[found.how]
    return found.win.hwnd if enough else None


def alone(phrase, own=0):
    """Whether only one of the open apps sounds like this."""
    sounds = sorted(
        (max(WA.similarity(phrase, n) for n in app_names(wins[0])) for wins in groups(own).values()), reverse=True
    )
    return len(sounds) < 2 or sounds[0] - sounds[1] >= 0.3


def nearly(said, own=0):
    """(what was heard, the open app that it sounds like) when somebody wants to go to an app and its name was not understood: “go to Charger PT” with ChatGPT open. Else None."""
    m = re.search(
        r"\b(?:go|switch|change|jump|move|take me)(?: (?:back|over))? to (?:the |my )?(.{3,40}?)(?: (?:app|window|application))?\W*$|\b(?:open|show|bring up) (?:the |my )?(.{3,40}?)(?: (?:app|window|application))?\W*$",
        " ".join(said.split()),
        re.I,
    )
    phrase = m and (m[1] or m[2])
    if not phrase or MORE.search(phrase) or L.normalize(phrase) in {*L.known_apps(), *L.SITES}:
        return None
    sounds = sorted(
        ((max(WA.similarity(phrase, n) for n in app_names(wins[0])), name) for name, wins in groups(own).items()),
        reverse=True,
    )
    return (
        (phrase, sounds[0][1])
        if sounds and 0.66 <= sounds[0][0] < 0.97 and (len(sounds) < 2 or sounds[0][0] - sounds[1][0] >= 0.15)
        else None
    )


PUTS = re.compile(
    r"(?:(?:ok(?:ay)?|now|please|so|and|can you|could you)[\s,]+)*(?:minimi[sz]e|hide|put away)\s+(.{2,60})", re.I
)
NOT_AWAY = re.compile(r"\d\s*%|\b(?:volume|music|sound|list|menu|panel|bar|all|everything|other|others)\b", re.I)


def to_put_away(words, own=0):
    """The window that is to be minimised. Of an app with several of them the one that lies on top, unless a number or a title says another one."""
    found = find(words, own)
    if found.win and found.how in ("number", "title", "other"):
        return None if wu.minimised(found.win.hwnd) else found.win
    wins = found.several or ([found.win] if found.win else [])
    names = {WA.display_name(w) for w in wins}
    return (
        next((w for w in windows(own) if WA.display_name(w) in names and not wu.minimised(w.hwnd)), None)
        if found.sure >= 0.8
        else None
    )


def away(said, own=0):
    """The window that a sentence plainly wants put away: “minimize Claude”. None: somebody has to think about it."""
    m = PUTS.fullmatch(" ".join(said.split()).strip(" .!?"))
    if not m or MORE.search(m[1]) or NOT_AWAY.search(m[1]):
        return None
    win = to_put_away(m[1], own)
    return win.hwnd if win else None


def before(own=0, steps=1):
    """The window that was used before the one in front, as alt+tab knows it."""
    here = front.hwnd if (front := wu.foreground()) else 0
    some = sorted((w for w in windows(own) if w.hwnd != here), key=lambda w: wu.minimised(w.hwnd))
    return some[min(steps, len(some)) - 1] if some else None


def reach(w, own=0):
    """Bring it to the front. (what came of it, whether it is there)"""
    if not wu.focus(w.hwnd, timeout=1.5):
        return "", False
    name = WA.display_name(w)
    some = next((wins for wins in groups(own).values() if any(one.hwnd == w.hwnd for one in wins)), [w])
    return f"{name} is in front" + (
        f", window {quoted(w)}. It has {len(some)} windows: {numbered(name, some, w.hwnd)}" if len(some) > 1 else ""
    ), True
