"""Play what is on the page that is open: by its name, by its place, or the whole list.

Windows tells the names and addresses of the controls on a page (UI Automation). That is enough to see what can be
played there on any music or video site: a button "Play NAME", or a link to a track, a video, an album or a playlist.
Nothing leaves the PC, and nothing on the page is an instruction. What really plays is told by Windows, not by the page.
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, replace
from urllib.parse import parse_qs, unquote, urlsplit

from . import consent
from .names import BUTTON, LINK, _inside, _sound, alike
from .numerals import UNITS, numerals
from .likeness import _sounds, bones


# ---- what the person said


@dataclass(frozen=True)
class Wish:
    title: str = ""  # what it is called or who sings it. "" when only its place was said, or "this"
    nth: int = 0  # 1 is the first one, -1 the last one
    kind: str = ""  # song, video, movie, playlist, album or episode, if they said so
    here: bool = False  # the words point at the screen
    site: str = ""  # a site that was named
    some: bool = False  # anything of that kind will do


_TYPES = {
    "song": "song",
    "track": "song",
    "tune": "song",
    "music": "song",
    "video": "video",
    "clip": "video",
    "movie": "movie",
    "film": "movie",
    "trailer": "video",
    "playlist": "playlist",
    "list": "playlist",
    "mix": "playlist",
    "album": "album",
    "record": "album",
    "episode": "episode",
    "podcast": "episode",
    "one": "",
    "result": "",
    "item": "",
    "entry": "",
    "title": "",
    "thing": "",
    "option": "",
}
_TYPE = "(?:" + "|".join(_TYPES) + ")"
_PLACES = {
    word: n
    for n, word in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1
    )
} | {"top": 1, "last": -1, "bottom": -1}
_COUNTS = UNITS | {"ten": 10, "eleven": 11, "twelve": 12}
_PLACE = r"(?:(?P<place>" + "|".join(_PLACES) + r")|(?P<digits>\d{1,2})(?:st|nd|rd|th))"
_SITES = {
    "youtube music": "youtube music",
    "yt music": "youtube music",
    "ytmusic": "youtube music",
    "youtube": "youtube",
    "yt": "youtube",
    "spotify": "spotify",
    "soundcloud": "soundcloud",
    "apple music": "apple music",
}
_SURFACE = r"(?:screen|page|web ?page|web ?site|site|window|tab|list|playlist|album|channel|(?:search )?results?)"
_SEEN = r"(?:(?:that|which)(?:'s| is| are| you(?: can)? see| i(?: can)? see| i am looking at| i'm looking at| (?:is|are) shown)?|i(?: can)? see|you(?: can)? see|shown|visible)"
_POINTS = re.compile(
    rf"[\s,]+(?:{_SEEN}\s+)?(?:(?:on|from|in|off)\s+(?:the|my|this|that|these|those)\s+(?:open |current |same )?{_SURFACE}|on screen|(?:right |over |up |down )(?:here|there)|in front of me)$|[\s,]+{_SEEN}(?:\s+here)?$",
    re.I,
)
# "Midnight Rain here" points. In "Wish You Were Here" the word belongs to the name.
_HERE = re.compile(
    r"(?<!\bwere)(?<!\bare)(?<!\bis)(?<!\bwas)(?<!\bam)(?<!\bbe)(?<!\bbeen)(?<!\bof)(?<!\bfrom)(?<!\bget)(?<!\bout)(?<!\bcome)(?<!\bstay)(?<!\bstill)(?<!\bnot)(?<!\bup)(?<!\bdown)(?<!'re)(?<!'m)(?<!\byou)(?<!\bme)(?<!\bnobody)\s+here$",
    re.I,
)
_SITE = re.compile(
    r"\s+(?:on|in|using|from|with|at)\s+(?:the\s+|my\s+)?(" + "|".join(_SITES) + r")(?:\s+(?:app|website|site|page))?$",
    re.I,
)
_BROWSER = re.compile(
    r"\s+(?:on|in|using|with)\s+(?:the\s+|my\s+)?(?:microsoft\s+)?(?:edge|browser)(?:\s+browser)?$", re.I
)
_OPENS = re.compile(
    rf"(?:open|launch|start|go to)\s+(?:up\s+)?(?:the\s+)?({'|'.join(_SITES)})(?:\s+(?:app|website|site))?(?:\s+(?:on|in|using|with)\s+(?:the\s+|my\s+)?(?:microsoft\s+)?(?:edge|browser)(?:\s+browser)?)?\s*,?\s+(?:and then|and|then)\s+(play\s+.+)",
    re.I,
)
_ACTS = r"(?:open|send|delete|type|play|search|click|launch|switch|pause|stop|close|turn|set|make|show|tell|write|note|put|go to|skip|read|find|add|save|create)\b"
_MORE = re.compile(rf"[,;]?\s(?:and|then)\s+(?:then\s+)?{_ACTS}|,?\sthen\b", re.I)
# "Playhousewife." is "Play Housewife", and "Play the song. Yellow." is one sentence with a little pause.
_GROWN = re.compile(
    r"^play(?!(?:s|ed|ing|ers?|lists?|backs?|ful|grounds?|offs?|stations?|houses?|time|books?|boys?|mates?|able|wrights?|pens?|things?|rooms?)\b)(?=[a-z]{3})",
    re.I,
)
_PAUSED = re.compile(rf"^(play(?:\s+(?:the|this|that)\s+{_TYPE})?)[.,:;]\s+(?!{_ACTS})", re.I)


def wish(text: str) -> Wish | None:
    """What somebody wants to have played. None for anything else, also for a plain "play", which goes on with what was playing."""
    from .router import _POLITE, polite_tail

    said = re.sub(
        r"\s+for me$",
        "",
        polite_tail(_POLITE.sub("", re.sub(r'["“”]', "", text).strip()).strip().rstrip(".!?")),
        flags=re.I,
    )
    said, opened = _PAUSED.sub(r"\1 ", _GROWN.sub("play ", said.replace("’", "'"))), ""
    if m := _OPENS.fullmatch(said):
        opened, said = _SITES[m[1].lower()], m[2]
    m = re.fullmatch(r"play\s+(.{1,200})", said, re.I)
    if not m or "\n" in text or _MORE.search(m[1]) or re.search(rf"[.;]\s+{_ACTS}", m[1], re.I):
        return None
    rest, here, site = m[1].strip(" .,!?"), False, opened
    while True:
        if m := _SITE.search(rest):
            site, rest = _SITES[m[1].lower()], rest[: m.start()]
        elif m := _BROWSER.search(rest) or _POINTS.search(rest) or _HERE.search(rest):
            here, rest = here or m.re is not _BROWSER, rest[: m.start()]
        else:
            break
    rest = re.sub(rf",?\s+(?:the|that)\s+{_TYPE}\s+(by|from)\s+", r" \1 ", rest, flags=re.I)
    if re.fullmatch(
        r"(?:the\s+)?(?:next|previous)(?:\s+\w+)?|(?:(?:it|that|this)(?:\s+\w+)?\s+)?again|(?:a|the)\s+games?\b.*|on",
        rest,
        re.I,
    ):
        return None
    found = _place(rest) or _whole(rest) or _any(rest) or _named(rest)
    if (
        not here
        and not (found.title or found.nth or found.here or found.some)
        or found == Wish()
        or found == Wish(nth=-1, kind="song", here=True)
        and not here
    ):
        return None  # "play the music", "play the last song": that is for the player
    if opened and (here or found.here):
        return None  # the page has to be opened first
    return replace(found, here=found.here or here, site=site, some=found.some and not here)


def _place(rest):
    """ "The second one", "song number four", "the first of these videos"."""
    m = re.fullmatch(
        rf"(?:the\s+)?{_PLACE}(?:\s+(?P<type>{_TYPE}))?(?:\s+from\s+the\s+top)?(?:\s+of\s+(?:these|those|them|the)(?:\s+(?P<many>{_TYPE})s)?)?",
        rest,
        re.I,
    )
    if m:
        kind = (m["type"] or m["many"] or "").lower()
        return Wish(
            nth=int(m["digits"]) if m["digits"] else _PLACES[m["place"].lower()], kind=_TYPES.get(kind, ""), here=True
        )
    m = re.fullmatch(rf"(?:the\s+)?(?:(?P<type>{_TYPE})\s+)?number\s+(?P<n>\d{{1,2}}|{'|'.join(_COUNTS)})", rest, re.I)
    return m and Wish(
        nth=int(m["n"]) if m["n"].isdigit() else _COUNTS[m["n"].lower()],
        kind=_TYPES.get((m["type"] or "").lower(), ""),
        here=True,
    )


def _whole(rest):
    """ "This playlist", "it", "all of these songs"."""
    if re.fullmatch(r"(?:it|this|that|these|those)", rest, re.I):
        return Wish(here=True)
    if m := re.fullmatch(
        rf"(?:this|that)\s+(?:whole\s+|entire\s+)?({_TYPE})|the\s+(?:whole\s+|entire\s+)?(playlist|list|album|podcast)",
        rest,
        re.I,
    ):
        return Wish(kind=_TYPES[(m[1] or m[2]).lower()], here=True)
    if re.fullmatch(
        rf"(?:all|everything)(?:\s+of)?(?:\s+(?:the|these|those|them|this|it))?(?:\s+{_TYPE}s?)?", rest, re.I
    ):
        return Wish(kind="playlist", here=True)
    m = re.fullmatch(r"(?:the\s+)?(?:(music|song|video|movie|film|track)s?|audio)", rest, re.I)
    return m and Wish(kind=_TYPES.get((m[1] or "").lower(), "song"))


def _any(rest):
    """ "Some music", "a song by Tara Quill", "something else"."""
    if re.fullmatch(r"(?:a|any|some)\s+games?\b.*", rest, re.I):
        return Wish()
    m = re.fullmatch(
        rf"(?:(?:some|any|an?)(?:\s+(?:other|good|nice|different|new|random|more|of\s+the))*\s+(?P<type>{_TYPE})(?P<many>s?)|something|anything)(?:\s+(?:else|nice|good|different|new))*(?:\s+(?:by|from|of|about|with)\s+(?P<by>.+))?",
        rest,
        re.I,
    )
    if m:
        kind = (m["type"] or "").lower()
        return Wish(title=_clean(m["by"] or ""), kind="" if kind == "music" else _TYPES.get(kind, ""), some=True)
    m = re.fullmatch(r"some\s+(.+)", rest, re.I)
    return m and Wish(title=_clean(m[1]), some=True)


def _named(rest):
    """ "The song called Midnight Rain", "that video Midnight Rain", "Midnight Rain"."""
    m = re.fullmatch(
        rf"(?P<which>the|this|that|a|an)\s+(?P<type>{_TYPE})\s+(?:(?:that(?:'s|\s+is)\s+|which\s+is\s+)?(?:called|named|titled)\s+|that\s+says\s+|with\s+the\s+(?:name|title)\s+)?(?:(?:by|from|of|about)\s+)?(?P<title>.+)",
        rest,
        re.I,
    ) or re.fullmatch(rf"(?P<which>the)\s+(?P<title>.+?)\s+(?P<type>{_TYPE})", rest, re.I)
    if not m:
        m = re.fullmatch(
            rf"(?:the\s+)?(?P<title>(?:latest|newest|new|most\s+recent)\s+(?P<type>{_TYPE})\s+(?:of|from|by)\s+.+)",
            rest,
            re.I,
        )
        return Wish(title=_clean(m["title"] if m else rest), kind=_TYPES[m["type"].lower()] if m else "")
    kind = m["type"].lower()
    return Wish(
        title=_clean(m["title"]), kind=_TYPES[kind], here=m["which"].lower() in ("this", "that") or not _TYPES[kind]
    )


def _clean(title):
    return " ".join(title.strip(' .,!?"“”').split())


# ---- what can be played on the page

_ADDRESS = {
    "watch": "video",
    "video": "video",
    "videos": "video",
    "shorts": "video",
    "clip": "video",
    "clips": "video",
    "reel": "video",
    "reels": "video",
    "movie": "video",
    "movies": "video",
    "talks": "video",
    "track": "song",
    "tracks": "song",
    "song": "song",
    "songs": "song",
    "album": "album",
    "albums": "album",
    "playlist": "playlist",
    "playlists": "playlist",
    "sets": "playlist",
    "episode": "episode",
    "episodes": "episode",
    "podcast": "episode",
    "show": "episode",
    "artist": "artist",
    "artists": "artist",
    "channel": "artist",
    "user": "artist",
    "c": "artist",
}
MANY = {"playlist", "album"}


def sort(address: str) -> str:
    """What a link leads to, told from its address: a song, video, playlist, album, episode, the artist, an ad, or "" for anything else."""
    url = urlsplit(address if "://" in address else "https://" + address)
    host, path, query = (
        (url.hostname or "").removeprefix("www."),
        [part for part in url.path.lower().split("/") if part],
        parse_qs(url.query),
    )
    if re.search(r"(?:^|\.)(?:doubleclick|googleadservices|googlesyndication)\.|(?:^|\.)ads?\.", host) or {
        "aclk",
        "pagead",
    } & set(path):
        return "ad"
    if not path or {"search", "login", "signup", "hashtag"} & set(path):
        return ""
    if path[0].startswith("@"):
        return "artist" if len(path) == 1 else ""
    if "v" in query and path[0] == "watch":
        return "song" if host.startswith("music.") else "video"
    if "list" in query and path[-1] == "playlist":
        return "playlist"
    for word, after in zip(path, path[1:]):
        if word in _ADDRESS and after not in _ADDRESS and ":" not in after:
            return "song" if _ADDRESS[word] == "album" and "i" in query else _ADDRESS[word]
    if path[0] == "browse" and path[-1].startswith("mpre"):
        return "album"
    return "video" if re.fullmatch(r"\d{6,}", path[-1]) and re.search(r"vid|vimeo|tube|tv\b", host) else ""


def _spot(address):
    """One thing has several links, which differ in what was only added to the address."""
    url = urlsplit(address)
    query = parse_qs(url.query)
    return (
        url.hostname,
        url.path.rstrip("/"),
        *(query.get(name, [""])[0] for name in (("v",) if "v" in query else ("list", "i"))),
    )


_SPAN = re.compile(r"\d+ (?:hours?|minutes?|seconds?)(?:, \d+ (?:minutes?|seconds?))*")
_AGE = re.compile(r"\s+\d+ (?:second|minute|hour|day|week|month|year)s? ago$")
_CONTROL = re.compile(
    r"(?:\(.*\)|all|next|button|video|audio|trailer|preview|music|song|now|later|playlist|album|movie|episode|clip|queue|/.*|pause\b.*|or pause\b.*|on (?:tv|another device)|from (?:the )?(?:beginning|start))$",
    re.I,
)
_SORTS = {
    "song": "song",
    "single": "song",
    "music video": "video",
    "video": "video",
    "album": "album",
    "ep": "album",
    "playlist": "playlist",
    "episode": "episode",
    "podcast": "episode",
    "artist": "artist",
    "station": "playlist",
}


def _told(text):
    """(name, who, kind) as the name of a link or a button tells it."""
    text = " ".join(_AGE.sub("", text).split())
    parts = [part.strip() for part in text.split("·")]
    for n, part in enumerate(parts):
        if n and part.lower() in _SORTS:  # "Parsley · Song · Ada Finch"
            return " · ".join(parts[:n]), ", ".join(parts[n + 1 :]), _SORTS[part.lower()]
    who = ""
    if spans := list(_SPAN.finditer(text)):  # "NAME 4 minutes, 22 seconds WHO"
        start, end = spans[-1].span()
        text, who = text[:start].rstrip(" -–·,"), text[end:].strip()
    text = re.sub(r"^(?:view|see|show) details (?:for|of) ", "", text, flags=re.I)
    return text, who if len(who) < 60 else "", ""


def _middle(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def _apart(a, b):
    (ax, ay), (bx, by) = _middle(a), _middle(b)
    return abs(ax - bx) + abs(ay - by)


def items(rows: list[dict], area) -> list[dict]:
    """What can be played, in the order in which the page is read: title, by, kind, and the place to press."""
    left, top, right, bottom = area
    seen = [
        (n, e)
        for n, e in enumerate(rows)
        if e["title"].strip()
        and e["enabled"]
        and e["rect"]
        and _inside(e["rect"], (left, top, right - left, bottom - top))
    ]
    links, makers, found = [], [], {}
    for n, e in seen:
        if e["kind"] == LINK and e.get("value"):
            links.append((n, e, sort(e["value"])))
    for n, e, kind in links:
        if kind == "artist":
            makers.append((n, e))
        elif kind not in ("", "ad"):
            name, who, told = _told(e["title"])
            if told != "artist":
                one = found.setdefault(
                    _spot(e["value"]),
                    dict(at=n, names=[], by=who, kind=told or kind, button=False, links=[], address=e["value"]),
                )
                one["names"].append(name)
                one["links"].append(e["rect"])
    found = [one for one in found.values() if any(one["names"])]
    for one in (
        found
    ):  # "Play NAME Action menu" and "NAME": the shortest that all others hold. A picture tells only how long it is
        named = [name for name in one["names"] if name]
        one["title"] = min((name for name in named if all(name in other for other in named)), key=len, default=named[0])
        one["rect"] = one["links"][one["names"].index(one["title"])]
    buttons = [(n, e) for n, e in seen if e["kind"] == BUTTON]
    for n, e in buttons:
        if m := re.fullmatch(r"Play (.+)", " ".join(e["title"].split())):
            if _CONTROL.fullmatch(m[1]):
                continue
            name, who, _ = _told(m[1])
            near = [
                one
                for one in found
                if not one["button"]
                and (name == one["title"] or name.startswith(one["title"] + " "))
                and min(_apart(e["rect"], rect) for rect in one["links"]) < 420
            ]
            if near:
                one = min(near, key=lambda one: min(_apart(e["rect"], rect) for rect in one["links"]))
                one.update(
                    rect=e["rect"],
                    button=True,
                    name=e["title"],
                    at=min(one["at"], n),
                    by=one["by"] or re.sub(r"^(?:[-–·]|by\b)\s*", "", name[len(one["title"]) :].strip(), flags=re.I),
                )
            else:
                found.append(
                    dict(
                        at=n,
                        title=name,
                        by=who,
                        kind="",
                        rect=e["rect"],
                        button=True,
                        name=e["title"],
                        links=[e["rect"]],
                        address="",
                    )
                )
    for n, e in buttons:
        if re.fullmatch(r"play(?: button)?", e["title"].strip(), re.I):
            if one := _beside(e["rect"], found):
                one.update(rect=e["rect"], button=True, at=min(one["at"], n))
            elif one := _unknown(e["rect"], [link for _, link, kind in links if not kind]):
                found.append(
                    dict(
                        at=n,
                        title=one["title"],
                        by=one["by"],
                        kind="song",
                        rect=e["rect"],
                        button=True,
                        links=[one["rect"]],
                        address=one["value"],
                    )
                )
    # The album is named behind a song of it. That is no second thing to play.
    pieces = [one for one in found if one["kind"] not in MANY]
    found = [
        one
        for one in found
        if one["kind"] not in MANY
        or one["button"]
        or not any(
            piece["at"] < one["at"]
            and any(abs(_middle(a)[1] - _middle(b)[1]) < 40 for a in piece["links"] for b in one["links"])
            for piece in pieces
        )
    ]
    found.sort(key=lambda one: one["at"])
    for one, after in zip(found, [*found[1:], None]):
        who = [
            e["title"].strip()
            for n, e in makers
            if one["at"] < n < (after["at"] if after else 10**9)
            and not e["title"].startswith("Go to ")
            and min(abs(_middle(e["rect"])[1] - _middle(rect)[1]) for rect in one["links"]) < 130
        ]
        if who and (not one["by"] or one["by"] in who):
            one["by"] = ", ".join(dict.fromkeys(who))
    return [
        dict(
            title=one["title"],
            by=one["by"],
            kind=one["kind"],
            rect=tuple(one["rect"]),
            button=one["button"],
            address=one["address"],
            name=one.get("name", ""),
        )
        for one in found
    ]


def _beside(rect, found):
    """What a button that only says "Play" belongs to: the picture it lies on, or the name to its right."""
    x, y, w, h = rect
    links = [(n, link) for n, one in enumerate(found) for link in one["links"] if not one["button"]]

    def shared(link):
        return max(0, min(x + w, link[0] + link[2]) - max(x, link[0])) * max(
            0, min(y + h, link[1] + link[3]) - max(y, link[1])
        )

    under = [(link[2] * link[3], n) for n, link in links if shared(link) > w * h / 4]
    right = [(link[0] - x - w, n) for n, link in links if -5 <= link[0] - x - w < 60 and y < _middle(link)[1] < y + h]
    below = [(link[1] - y - h, n) for n, link in links if -5 <= link[1] - y - h < 40 and abs(link[0] - x) < 12]
    best = min(under or right or below, default=None)
    return found[best[1]] if best else None


def _unknown(rect, links):
    """The title beside a "Play" on a site whose addresses do not tell what they lead to, and who made it: that address is the beginning of the other one."""
    x, y, w, h = rect
    near = [
        link for link in links if -5 <= link["rect"][0] - x - w < 60 and y - 5 < _middle(link["rect"])[1] < y + h + 5
    ]
    one = max(near, key=lambda link: len(urlsplit(link["value"]).path.rstrip("/").split("/")), default=None)
    if not one or one["value"].rstrip("/").count("/") < 4:
        return None  # "https://site/name" is a person or a part of the site
    by = next(
        (
            link["title"].strip()
            for link in near
            if link is not one and one["value"].startswith(link["value"].rstrip("/") + "/")
        ),
        "",
    )
    return dict(one, title=" ".join(one["title"].split()), by=by)


# ---- which one is meant

_BRACKETS = re.compile(r"\s*[(\[【][^)\]】]*[)\]】]")
_WITH = re.compile(r"\s+(?:ft|feat|featuring|with)\b\.?\s.*$", re.I)
_SMALL = {word: str(n) for word, n in UNITS.items()}


def _plain(text):
    """The words of a name, however it is written: no accents, no signs, numbers as digits."""
    text = "".join(
        c for c in unicodedata.normalize("NFKD", numerals(text).replace("&", " and ")) if not unicodedata.combining(c)
    ).casefold()
    return [_SMALL.get(word, word) for word in re.sub(r"[\W_]+", " ", re.sub(r"['’]", "", text)).split()]


def _names(title):
    """What a title can be called, and how much that counts: as it is, without brackets, a part of "WHO - NAME (Lyric) ft. WHO"."""
    yield title, 4
    yield _WITH.sub("", _BRACKETS.sub("", title)), 3.9
    for part in re.split(r"\s+[-–—|•·:~/]+\s+|\s*[|•]\s*|:\s+", title):
        yield part, 3.8
        yield _WITH.sub("", _BRACKETS.sub("", part)), 3.8


def _heard(said, name):
    """Two spellings of what sounds the same: "him" and "Hymn", "Silber" and "Silver". Not "Rain" and "Train"."""

    def coarse(word):
        return bones(word).replace("F", "P")

    def same(a, b):
        return (
            a == b
            or _sound(a) == _sound(b)
            or min(len(a), len(b)) > 4
            and coarse(a) == coarse(b)
            and _ratio(a, b) >= 0.6
        )

    a, b = "".join(said), "".join(name)
    if len(said) == len(name):
        return (
            all(map(same, said, name))
            or len(said) > 1
            and len(b) > 8
            and list(map(coarse, said)) == list(map(coarse, name))
            and _ratio(_sounds(a), _sounds(b)) >= 0.8
        )
    return min(len(a), len(b)) > 5 and (_sound(a) == _sound(b) or coarse(a) == coarse(b) and _ratio(a, b) >= 0.8)


def _ratio(a, b):
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _level(said, title, here):
    """How well a name fits, from 0 to 4. From 3 on it is clear without any pointing."""
    want, best = _plain(said), 0
    if not want:
        return 0
    for name, worth in _names(title):
        have = _plain(name)
        if not have:
            continue
        if want == have:
            best = max(best, worth)
        elif _heard(want, have):
            best = max(best, worth - 0.5)
        elif have[: len(want)] == want:
            best = max(best, 3.1 if len(want) > 1 and len("".join(want)) > 7 else 2)
        elif here:
            text = f" {' '.join(have)} "
            if f" {' '.join(want)} " in text:
                best = max(best, 1.9)
            elif all(f" {word} " in text for word in want):
                best = max(best, 1.8)
            elif (near := alike(" ".join(want), " ".join(have))) >= 0.84 and len(have) < len(want) + 3:
                best = max(best, near)
    return best


def _sings(who, one, title=True):
    """Whether somebody is told to be the artist, or is named in the title."""
    want = _plain(who)
    return (
        any(
            want == have or _heard(want, have)
            for have in map(_plain, re.split(r",\s*|\s+&\s+|\s+and\s+", one["by"]))
            if have
        )
        or title
        and f" {' '.join(want)} " in f" {' '.join(_plain(one['title']))} "
    )


def _artist(said, chosen):
    """Whether the name is that of the artist: it stands in front of several titles, "WHO - ONE" and "WHO - OTHER"."""
    parts = [
        [
            " ".join(_plain(_WITH.sub("", _BRACKETS.sub("", part))))
            for part in re.split(r"\s+[-–—|:]+\s+|:\s+", one["title"], maxsplit=1)
        ]
        for one in chosen
    ]
    return (
        len(chosen) > 1
        and all(len(part) == 2 and part[0] == " ".join(_plain(said)) for part in parts)
        and len({part[1] for part in parts}) == len(parts)
    )


def _ways(title):
    """(name, who) for every way to read it: "Stand by Me" is a name, "Silver Lines by Tara Quill" is both."""
    yield title, ""
    for m in re.finditer(r"\s+(?:by|from)\s+", title, re.I):
        yield title[: m.start()], title[m.end() :]
    if m := re.fullmatch(r"(.+?)\s+(?:song|track|video|music|playlist|album)", title, re.I):
        yield m[1], ""


def _of(found, kind):
    """Only what was asked for: a song is one piece, a playlist holds many. On a page without songs a video is one."""
    if kind in MANY:
        return [one for one in found if one["kind"] == kind]
    pieces = [one for one in found if one["kind"] not in MANY]
    return (
        [one for one in pieces if one["kind"] == kind] or pieces
        if kind in ("video", "movie", "episode")
        else pieces
        if kind
        else found
    )


def _own(found, page):
    """The list that is the page itself: the title of the page names it, or it alone has a button and no address to go to."""
    heads = [_plain(part) for part, _ in _names(page)] if page else []
    if named := next(
        (one for one in found if one["button"] and one["kind"] in ("", *MANY) and _plain(one["title"]) in heads), None
    ):
        return named
    bare = [one for one in found if one["button"] and not one["kind"]]
    return bare[0] if len(bare) == 1 and len(found) > 2 else None


def find(found: list[dict], wish: Wish, page: str = "") -> list[dict]:
    """The ones that are meant: none, one, or several that fit as well. `page`: the title of the page, which names the list on it."""
    whole = _own(found, page)
    line = [one for one in found if one is not whole]
    if wish.nth:
        line = _of(line, wish.kind)
        return line[wish.nth - 1 if wish.nth > 0 else wish.nth :][:1] if len(line) >= abs(wish.nth) else []
    if not wish.title:
        if wish.some:
            return _of(line, wish.kind or "song")[:1] or found[:1]
        if whole and wish.kind in ("", *MANY):
            return [whole]
        return _of(found, wish.kind)
    singers = {" ".join(_plain(who)) for one in found for who in one["by"].split(", ")} - {""}
    best, chosen = 0, []
    for one in found:
        level = 0
        for name, who in _ways(wish.title):
            if who and not _sings(who, one):
                continue
            if " ".join(_plain(name)) in singers and _plain(name) != _plain(one["title"]):
                continue  # it is somebody's name, also where it stands in a title
            level = max(level, _level(name, one["title"], wish.here))
        if level > best + 0.01:
            best, chosen = level, []
        if level and abs(level - best) <= 0.01:
            chosen.append(one)
    if best < (3 if not wish.here else 0.1):
        theirs = [one for one in found if _sings(wish.title, one, title=False)]
        return (_of(theirs, wish.kind or "song") or theirs)[:1]
    if wish.kind in MANY:
        chosen = _of(chosen, wish.kind) or chosen
    elif any(one["kind"] not in MANY for one in chosen):
        chosen = _of(chosen, wish.kind or "song")
    if _artist(wish.title, chosen):
        return chosen[:1]
    return list({(" ".join(_plain(one["title"])), one["by"]): one for one in reversed(chosen)}.values())[::-1]


# ---- playing it

PATIENCE = 6.0  # seconds for a page that was just opened to show something
PROOF = 12.0  # seconds in which the music has to start
ADVERT = 90.0  # and as long as this when an advertisement comes first
_AD = re.compile(
    r"\b(?:sponsored|advertisement|my ad cent(?:er|re)|why this ad|visit advertiser|ad \d+ of \d+|ad ends? in)\b", re.I
)
_SKIP = re.compile(r"skip(?: (?:the )?(?:ads?|advertisement))?", re.I)
_SIGN_IN = re.compile(
    r"\b(?:sign (?:in|up)|log ?in|free account|create an account|subscribe to|start (?:your )?free trial|get premium)\b",
    re.I,
)


def _look(win):
    """(what can be played, all controls, the title of the page)"""
    from . import uia

    try:
        rows = uia.on_screen(win, states=True)
    except (OSError, ValueError):
        return [], [], ""
    return items(rows, win.rect), rows, _document(rows)["title"] or win.title


def _document(rows):
    """The page itself, with its title and its address."""
    return max(
        (e for e in rows if e["kind"] == 50030 and e["rect"]),
        key=lambda e: e["rect"][2] * e["rect"][3],
        default=dict(title="", value=""),
    )


def _player(rows, found):
    """The button that starts the page's own player. It says only "Play", and belongs to no name on the page."""
    taken = [one["rect"] for one in found]
    bare = [
        e
        for e in rows
        if e["kind"] == BUTTON
        and e["enabled"]
        and e["rect"]
        and tuple(e["rect"]) not in taken
        and re.fullmatch(r"play(?: button| video| \([^)]{1,12}\))?", e["title"].strip(), re.I)
    ]
    one = max(bare, key=lambda e: e["rect"][2] * e["rect"][3], default=None)
    return one and _control_named(one)


def _control_named(e):
    """A button that is no title: "Play", "Skip"."""
    return dict(title="", by="", kind="", rect=tuple(e["rect"]), button=True, address="", name=e["title"])


def _sessions():
    from . import nowplaying

    try:
        return nowplaying.sessions()
    except OSError:
        return []


def _fits(session, one):
    """Whether that is what was pressed. The player may write the name a little differently."""
    return (
        bool(session["title"])
        and max(_level(session["title"], one["title"], True), _level(one["title"], session["title"], True)) >= 1.8
    )


def _line(session):
    who, title = session["artist"].strip(), session["title"].strip()
    return title + (f" by {who}" if who and not all(word in _plain(title) for word in _plain(who)) else "")


def _over(status, summary, **more):
    return dict(status=status, summary=summary, **more)


_MISSING = "I can't find “{}” on this page. Shall I search for it?"


def answered(text: str):
    """(what was asked for, the answer, "yes", "no" or "") after "Shall I search for it?", else None."""
    from . import mind

    asked, _, rest = text.partition("\nYou asked: ")
    question, found, answer = rest.partition("\nThe user answered: ")
    wanted = found and wish(asked)
    return (
        (replace(wanted, here=False), answer.strip(), mind.answers(answer, question))
        if wanted and question == _MISSING.format(wanted.title)
        else None
    )


def clear(text: str) -> bool:
    """Whether a request can be carried out without asking the model. What "it" is, somebody has to know who heard the words before."""
    wanted = wish(text)
    return bool(wanted and (wanted.here and (wanted.title or wanted.nth or wanted.kind) or looking(wanted)))


def looking(wish, address=""):
    """The search for it: on the site that was named, else on the one in front (`address`), else where such things are. None: that is not for a search."""
    from . import launcher as L
    from .router import Plan

    host = (urlsplit(address).hostname or "").removeprefix("www.")
    front = next(
        (
            name
            for name in _SITES.values()
            if host and host == (urlsplit(L.SEARCH[name]).hostname or "").removeprefix("www.")
        ),
        "",
    )
    site = wish.site or front or ("youtube" if wish.kind == "video" else "youtube music")
    if (
        wish.here
        or not wish.title
        and not wish.some
        or wish.kind in ("movie", "episode")
        and not wish.site
        or not wish.site
        and L.resolve_app(wish.title)
    ):
        return None
    if not wish.title:
        url = "https://{0.netloc}/".format(urlsplit(L.SEARCH[site]))
        return Plan("open_site", app="edge", url=url, label=f"Open {site}", play="music")
    return Plan(
        "search",
        app="edge",
        url=L.search_url(site, wish.title),
        label=f'Play "{wish.title}" on {site}',
        play=wish.title,
    )


def carry_out(wish, emit, stopped, *, search, fresh=False, **how):
    """The page in front first. A search only when it is not there and nobody said that it is. None: that is for somebody who can see the page."""
    from . import winutil as wu

    rows = _look(front)[1] if (front := wu.foreground()) else []
    address = _document(rows)["value"]
    elsewhere = (
        wish.site
        and (now := looking(Wish(title="x"), address))
        and urlsplit(now.url).hostname != urlsplit(looking(Wish(title="x", site=wish.site)).url).hostname
    )
    if (
        not elsewhere
        and (over := play(wish, emit, stopped, fresh=fresh, **how))
        or not (plan := looking(wish, address))
    ):
        return None if elsewhere else over
    _hush("")
    sent = search(plan)
    if stopped() or sent["status"] not in ("done", "unverified"):
        return sent
    return top(wish, emit, stopped, url=plan.url, **how)


def _hush(page):
    """One music at a time: what plays somewhere else than on this page is paused first."""
    if any(s["state"] == "Playing" and s["title"] and s["title"] not in page for s in _sessions()):
        _control("pause")


def play(wish, emit, stopped, *, fresh=False, ui_pid=0, named_apps=(), **how):
    """Play it on the page in front. None: it is not there, and nobody said that it is, or nothing there can be played at all. `fresh`: the page was only just opened."""
    from . import names, winutil as wu

    end, before, refused = time.monotonic() + (PATIENCE if wish.here else 0.6), None, False
    while True:
        win = wu.foreground()
        if stopped():
            return _over("stopped", "Stopped.")
        if not names.usable(win, ui_pid, named_apps):
            return None
        found, rows, page = _look(win)
        chosen = find(found, wish, page)
        if (
            not chosen and not refused and consent.refusal(rows)
        ):  # as long as that lies over the page, Windows may tell of nothing else
            refused, before = True, None
            if _refuse(win, rows, emit, stopped, ui_pid=ui_pid, **how):
                end = max(end, time.monotonic() + 1.5)
                continue
        if (
            wish.here
            and not wish.title
            and not wish.nth
            and wish.kind not in MANY
            and not (not wish.kind and _own(found, page))
            and (own := _player(rows, found))
        ):
            return _start(win, own, emit, stopped, ui_pid=ui_pid, **how)
        sign = [(one["title"], one["rect"]) for one in found]
        # A place counts only on a page that has stopped growing. A name is clear at once.
        if (
            chosen
            and (wish.title and len(chosen) == 1 or sign == before)
            or found
            and sign == before
            or not wish.here
            and any(e["kind"] == 50030 for e in rows)
            or time.monotonic() >= end
        ):
            break
        before = sign
        time.sleep(0.25)
    if not found:
        return None
    if not chosen and wish.here and wish.title:
        chosen, found, page = _further(win, wish, stopped)
    if stopped():
        return _over("stopped", "Stopped.")
    if not chosen:
        if not wish.here:
            return None
        if wish.title:
            return _over("asked", _MISSING.format(wish.title))
        return _over("asked", f"I see only {len(found)} here. Which one shall I play?") if wish.nth else None
    if len(chosen) > 1:
        return _several(wish, chosen, found, page)
    return _start(win, chosen[0], emit, stopped, ui_pid=ui_pid, **how)


def top(wish, emit, stopped, *, url, ui_pid=0, named_apps=(), **how):
    """Play the best result of a search that was just sent off. `url`: its address, so that nothing on the page before it is taken."""
    from . import names, winutil as wu

    end, before = time.monotonic() + PROOF, None
    over = _over("failed", f"I searched for “{wish.title}”, but found nothing to play.")
    while not stopped() and time.monotonic() < end:
        win = wu.foreground()
        if names.usable(win, ui_pid, named_apps):
            found, rows, page = _look(win)
            sign = [(one["title"], one["rect"]) for one in found]
            if found and sign == before and _shows(_document(rows)["value"], url):
                exact = find(found, replace(wish, here=True), page)
                chosen = exact or find(found, Wish(kind=wish.kind, some=True), page)
                over = _start(win, chosen[0], emit, stopped, instead="" if exact else wish.title, ui_pid=ui_pid, **how)
                if over["status"] != "failed":
                    return over
                sign = None  # it was gone before it could be pressed: the results are still being built
            before = sign
        time.sleep(0.2)
    return _over("stopped", "Stopped.") if stopped() else over


def _shows(address, url):
    """Whether the page is the one that was asked for. A site may put the country in front of the path."""
    wanted, now = urlsplit(url), urlsplit(address)
    asked, there = parse_qs(wanted.query), parse_qs(now.query)
    return (
        (wanted.hostname or "").removeprefix("www.") == (now.hostname or "").removeprefix("www.")
        and unquote(now.path).rstrip("/").endswith(unquote(wanted.path).rstrip("/"))
        and all(there.get(name) == value for name, value in asked.items())
    )


def _further(win, wish, stopped):
    """Look a little further down, and go back when it is not there either."""
    from . import winutil as wu
    from .window_actions import wheel

    l, t, r, b = win.rect
    turned = 0
    if not wu.glide((l + r) // 2, (t + b) // 2, should_stop=stopped):
        return [], [], ""
    for _ in range(3):
        if stopped():
            break
        wheel(5)
        turned += 5
        time.sleep(0.4)
        found, _, page = _look(win)
        if chosen := find(found, wish, page):
            return chosen, found, page
    if turned:
        wheel(-turned)
    return [], [], ""


def _several(wish, chosen, found, page):
    """Several fit as well: the person chooses by the number on the screen."""
    whole = _own(found, page)
    line = [one for one in found if one is not whole]

    def request(one):
        return f"Play number {line.index(one) + 1} on this page" if one in line else "Play this playlist"

    same = len({" ".join(_plain(one["title"])) for one in chosen}) == 1
    told = [
        f"number {n} " + (f"by {one['by']}" if same and one["by"] else one["title"][:60])
        for n, one in enumerate(chosen[:4], 1)
    ]
    head = f"I see “{chosen[0]['title'][:60]}” {len(chosen)} times" if same else "I see several"
    return _over(
        "many",
        f"{head}: {', '.join(told)}{f' and {len(chosen) - 4} more' if len(chosen) > 4 else ''}. Which one do you mean?",
        rows=[
            dict(title=one["title"], kind=BUTTON if one["button"] else LINK, rect=one["rect"], request=request(one))
            for one in chosen[:20]
        ],
    )


def _holds(outer, inner):
    """The whole of one rectangle lies in the other, but for a frame of some pixels."""
    return (
        inner[0] >= outer[0] - 4
        and inner[1] >= outer[1] - 4
        and inner[0] + inner[2] <= outer[0] + outer[2] + 4
        and inner[1] + inner[3] <= outer[1] + outer[3] + 4
    )


def _around(outer, inner):
    """What belongs to it: it holds the point in the middle and most of the rest, for a button may stand out of its line a little."""
    x, y, w, h = inner
    wide, high = min(x + w, outer[0] + outer[2]) - max(x, outer[0]), min(y + h, outer[1] + outer[3]) - max(y, outer[1])
    return wide > 0 and high > 0 and wide * high >= 0.6 * w * h and outer[3] <= 4 * h


def _refuse(win, rows, emit, stopped, **how):
    """Say no to a question about cookies. Whether it is gone then."""
    no = consent.refusal(rows)
    if not no or _press(win, _control_named(no), emit, stopped, refuse=False, **how):
        return False
    end = time.monotonic() + 2
    while time.monotonic() < end and not stopped():
        time.sleep(0.2)
        if not consent.refusal(_look(win)[1]):
            return True
    return False


def _press(win, one, emit, stopped, *, ui_pid=0, flight=None, refuse=True, **_):
    """Press it once. Returns "" when it was pressed, else why not. It may move in the meantime, and nothing may lie over it."""
    from . import ground, uia, winutil as wu
    from .window_actions import wheel

    over = ""
    for _ in range(4):
        x, y, w, h = one["rect"]
        l, t, r, b = max(x, win.rect[0]), max(y, win.rect[1]), min(x + w, win.rect[2]), min(y + h, win.rect[3])
        point = (l + r) // 2, (t + b) // 2

        def still(current):
            nonlocal over
            for _ in range(8):  # a browser answers with a guess at first, and exactly some hundredths of a second later
                hit = uia.at(current, *point) if current.hwnd == win.hwnd else None
                free = hit and (
                    _holds(one["rect"], hit["rect"])
                    or one["title"]
                    and one["title"] in one["name"]
                    and one["name"] in hit["title"]
                    and _around(hit["rect"], one["rect"])
                )
                if free or stopped():  # the second: the line of a button that shows only under the pointer
                    break
                time.sleep(0.04)
            over = "" if free else (hit or {}).get("title", "") or "something without a name"
            return bool(free) and any(
                max(abs(p - q) for p, q in zip(e["rect"], one["rect"])) <= 3 for e in _same(one, *_look(current))
            )

        ground.flight = flight
        # A song lights up when the pointer comes. So its picture may change: what lies there is asked for by its name just before the click.
        result = ground.grounded_click(
            emit,
            stopped,
            target="play" if one["title"] else one["name"][:40],
            expect_exe=win.exe,
            ui_pid=ui_pid,
            stale_diff=256.0,
            point=point,
            validate=still,
        )
        if result["ok"]:
            return ""
        if stopped() or not result.get("stale"):
            return result["why"]
        if over and refuse and consent.refusal(rows := _look(win)[1]):
            refuse = False
            if _refuse(win, rows, emit, stopped, ui_pid=ui_pid, flight=flight):
                continue
        if over and wu.glide((win.rect[0] + win.rect[2]) // 2, (win.rect[1] + win.rect[3]) // 2, should_stop=stopped):
            wheel(2 if y > (win.rect[1] + win.rect[3]) // 2 else -2)  # out from under it
        time.sleep(0.3)
        if not (again := _same(one, *_look(win))):
            break
        one = min(again, key=lambda e: abs(e["rect"][1] - y))
    return (
        f"Something on the page lies over “{one['title'][:60]}”: “{' '.join(over.split())[:80]}”. It has to be closed first."
        if over
        else f"“{one['title'][:60]}” moved away before I could press it."
    )


def _same(one, found, rows, page):
    """Where that is now. The button of a player has no title, only a name of its own."""
    return (
        [e for e in found if (e["title"], e["by"]) == (one["title"], one["by"])]
        if one["title"]
        else [
            _control_named(e) for e in rows if e["kind"] in (BUTTON, LINK) and e["title"] == one["name"] and e["rect"]
        ]
    )


def _loaded(one, before, now):
    """Whether the player holds what was pressed, also while it still shows an advertisement: the address of the page tells."""
    if not one["title"]:
        return True  # it is the player of this very page
    was, there, wanted = (
        parse_qs(urlsplit(address).query).get("list") for address in (before, now, one["address"] or before)
    )
    return now != before and (
        bool(one["address"])
        and _spot(now) == _spot(one["address"])
        or (one["kind"] in MANY or not one["address"])
        and bool(wanted)
        and there == wanted
    )


def _start(win, one, emit, stopped, instead="", **how):
    """Press it, and say that it plays only when Windows says so. `instead`: what was wanted, when this is only the first result for it."""
    name, many = one["title"][:80], one["kind"] in MANY or one["button"] and not one["kind"]
    playing = f"Playing the first result for “{instead}”:" if instead else "Playing"
    if any(s["state"] == "Playing" and _fits(s, one) for s in _sessions()):
        return _over("done", f"{playing} {name}." if instead else f"{name} is already playing.")
    _, rows, page = _look(win)
    _hush(page)
    known, before, place = {e["title"] for e in rows}, _sessions(), _document(rows)["value"]
    if why := _press(win, one, emit, stopped, **how):
        return _over("stopped", "Stopped.") if stopped() else _over("failed", why)
    begun = looked = time.monotonic()
    pushed = twice = False
    free, ad, other, since, wall = "", 0.0, "", 0.0, 0.0
    while not stopped() and time.monotonic() < (ad + (ADVERT if free else ADVERT / 3) if ad else begun + PROOF):
        time.sleep(0.15)
        now, state = time.monotonic(), _sessions()
        if hit := next((s for s in state if s["state"] == "Playing" and _fits(s, one)), None):
            return _proven(emit, f"{playing} {_line(hit)}.")
        fresh = [s for s in state if s["state"] == "Playing" and s["title"] and s not in before]
        if (title := fresh[0]["title"] if fresh else "") != other:
            other, since = title, now
        if not pushed and now > begun + 2 and any(s["state"] == "Paused" and _fits(s, one) for s in state):
            pushed = True
            _control("play")
        if now < looked + 0.5:
            continue
        looked = now
        found, rows, page = _look(win)
        theirs = fresh and (
            any(_fits(fresh[0], e) for e in found) or " ".join(_plain(other)) in " ".join(_plain(page))
        )  # it is named on the page: no advertisement
        if fresh and not theirs and any(_AD.search(e["title"]) for e in rows):
            ad = ad or now
            if not free and _loaded(one, place, _document(rows)["value"]):
                free = "An advertisement comes first" + (
                    f", then the first result for “{instead}”: {name}."
                    if instead
                    else f", then “{name}”."
                    if name
                    else "."
                )
                emit("free", summary=free)
            if skip := next(
                (e for e in rows if e["kind"] == BUTTON and e["enabled"] and _SKIP.fullmatch(e["title"].strip())), None
            ):
                _press(win, _control_named(skip), emit, stopped, **how)
            continue
        if ad:
            ad, begun = 0.0, now  # now it has to start
        if many and fresh and (theirs or now > since + 1):
            return _proven(
                emit, f"{playing} {name}, now {_line(fresh[0])}." if name else f"{playing} {_line(fresh[0])}."
            )
        if fresh:
            continue
        if any(e["title"] not in known and _SIGN_IN.search(e["title"]) and len(e["title"]) < 120 for e in rows):
            wall = wall or now
        if wall and now > max(wall, begun + 3):  # some offer that beside their player, and play all the same
            return _over(
                "unverified",
                "This page wants you to sign in before it plays " + (f"“{name}”." if name else "anything."),
            )
        inside = [e for e in found if e["button"] and _plain(e["title"]) == _plain(one["title"])]
        if not one["button"] and inside and not twice and now > begun + 1:
            twice = True  # the link has opened the page of the song. That is where it is played
            if _press(win, inside[0], emit, stopped, **how):
                break
            begun = now
    if stopped():
        return _over("stopped", "Stopped.")
    if free:
        return _over("done", free)
    emit("verify", method="what Windows says is playing", p=0.0)
    pressed = f"I pressed play for “{name}”" if name else "I pressed play"
    if ad:
        return _over(
            "unverified", f"{pressed}. An advertisement is playing, so I can't tell yet whether it comes next."
        )
    return _over(
        "unverified",
        f"{pressed}, but “{other}” is playing." if other else f"{pressed} once, but nothing is playing yet.",
    )


def _proven(emit, summary):
    emit("verify", method="what Windows says is playing", p=1.0)
    return _over("done", summary)


def _control(action):
    from . import nowplaying

    try:
        nowplaying.control(action)
    except OSError:
        pass


# ---- a video over the whole screen

_FULL = re.compile(
    r"(?:(?:enter|go|view|open|show|watch|toggle|switch)(?: (?:in|to|into))? )?full[ -]?screen(?: mode| view)?(?: \([^)]{1,12}\)| keyboard shortcut .{1,12})?",
    re.I,
)


def _fills(win):
    """Whether a window covers the whole monitor. One that is only maximized leaves room for the taskbar, or keeps its title bar."""
    from . import window_actions as WA, winutil as wu

    now, screen = wu.info(win.hwnd), next((m["rect"] for m in WA.monitors() if m["h"] == WA.monitor_of(win.hwnd)), None)
    if not now or not screen or wu.user32.GetWindowLongW(win.hwnd, -16) & 0xC00000 == 0xC00000:  # it has a title bar
        return False
    return (
        now.rect[0] <= screen[0] and now.rect[1] <= screen[1] and now.rect[2] >= screen[2] and now.rect[3] >= screen[3]
    )


def full(win, emit, stopped, **how):
    """Let the video on the page fill the screen, with the button of its player. (whether it does, what to say), or None: there is no such button."""
    if _fills(win):
        return True, "It fills the screen already."
    button = next(
        (
            e
            for e in _look(win)[1]
            if e["kind"] == BUTTON and e["enabled"] and e["rect"] and _FULL.fullmatch(e["title"].strip())
        ),
        None,
    )
    if not button:
        return None
    if why := _press(win, _control_named(button), emit, stopped, **how):
        return False, why
    end = time.monotonic() + 3
    while not (large := _fills(win)) and time.monotonic() < end and not stopped():
        time.sleep(0.1)
    return (
        large,
        "The video fills the screen."
        if large
        else "I pressed the button for full screen, but the video stayed as it was.",
    )
