"""What is said to Freefall on real websites, and how each result is looked up.

A check asks the browser (what plays, where the page is, what it says), a file or a window. It never relies on what
Freefall says. Public pages change every day, so a case first looks at the page as a person does and then picks its words.
"""

import re
import time
from dataclasses import dataclass, field

import live

ADDRESS = "https://music.youtube.com/search?q="


@dataclass
class Live:
    name: str
    kind: str
    pages: tuple
    ways: list  # the same wish in different words. Each one is a script as in voice_cases.py
    check: object
    ready: object = None  # (world): waits for the page, and notes what is on it
    limit: int = 60
    how: object = None
    goal: object = None
    needs: str = ""
    change: int = 0
    waits: bool = False
    start: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)
    script: list = field(default_factory=list)


def plain(text):
    return " ".join(re.sub(r"[\W_]+", " ", re.sub(r"\(.*?\)|\[.*?\]", "", text.casefold())).split())


def easy(text):
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z' ]{4,32}", text))  # a name that the voices of Windows can say


# ---------------------------------------------------------------------------- music


def songs(w, code=live.MUSIC, least=3):
    """Waits for the page, then notes the songs that a person can see, the first one first."""
    if not w.place.ready(f"({code}).length>={least}"):
        raise RuntimeError("the page did not show its songs")
    w.talk.pump(1.2)
    w.facts["seen"] = [
        dict(title=s["title"], href=s["href"], kind=s.get("kind", ""), sub=s.get("sub", "")[:80])
        for s in w.js(code) or []
    ]
    w.facts["start"] = w.url()


def named(nth, words):
    """Words with the name of the nth song on the page that can be said, such as “Play {}”."""

    def say(w):
        found = [s for s in w.facts["seen"] if easy(s["title"]) and "watch" in s["href"]]
        song = found[nth % len(found)]
        w.facts["wanted"] = song["title"]
        return words.format(song["title"])

    return say


def place(nth, words):
    """Words that point: the nth song of the page is meant."""

    def say(w):
        found = [s for s in w.facts["seen"] if "watch" in s["href"]]
        if len(found) <= nth:
            raise RuntimeError(f"the page shows only {len(found)} songs")
        w.facts["wanted"] = found[nth]["title"]
        return words

    return say


def playing(w):
    """What the player of the page really plays now, says the browser. The advertisements before it have to be over."""
    for _ in range(8):
        w.until(lambda: w.playing().get("on"), 8)
        now = w.facts["playing"] = w.playing()
        if not now.get("ad"):
            break
        w.facts["advertisements"] = w.facts.get("advertisements", 0) + 1
        w.js(live.NO_AD)  # the task is over: this only shortens the wait for the look at what comes next
        time.sleep(1.5)
    return now


def plays(w, title=None):
    """The song that was meant is really playing."""
    title = plain(title or w.facts["wanted"])

    def test():
        now = playing(w)
        return now.get("on") and title and plain(now.get("title") or now.get("bar") or "").startswith(title)

    return w.until(test, 8)


def stayed(w):
    """No new search was made for it."""
    before = w.facts["start"]
    return not any("search?q=" in url or "results?search_query" in url for url in w.visited() if url != before)


def from_page(w):
    return dict([("the song on the page plays", plays(w)), ("no new search", stayed(w))])


def lists(w):
    """Notes the playlists and albums that a person can see on the page."""
    songs(w)
    w.facts["seen"] = [
        s
        for s in w.facts["seen"]
        if "list=" in s["href"] and "watch" not in s["href"] or s["href"].startswith("browse/MPRE")
    ]


def inside(w):
    """Opens the first playlist of the page, as the person would have it open, and notes its songs."""
    code = """[...document.querySelectorAll('ytmusic-two-row-item-renderer a[href*="playlist?list="]')].map(a=>a.href)[0]||''"""
    if not w.place.ready(code) or not (address := w.js(code)):
        raise RuntimeError("the page did not show a playlist")
    w.place.fresh(address)
    songs(w)
    w.facts["wanted"] = w.facts["seen"][0]["title"]


def list_plays(w):
    """A song of that list plays, and the address says so: the player shows the list, not a search."""
    return {"something plays": playing(w).get("on"), "it is the list": "list=" in w.url(), "no new search": stayed(w)}


def new_song(w):
    return dict([("the song plays", plays(w, w.facts.get("wanted") or "Viva la Vida"))])


def blank(w):
    w.facts["start"] = w.url()


def wait(w, test, seconds):
    """Freefall goes on meanwhile. True as soon as it is so."""
    seen = [0.0, False]

    def ask():
        if time.monotonic() > seen[0] + 0.4:
            seen[:] = time.monotonic(), bool(test(w.playing()))
        return seen[1]

    return w.talk.pump(seconds, ask)


def music(w):
    """The person waits until the song is there, and listens to it for a moment."""
    wait(w, lambda now: now.get("on") and not now.get("ad") and now.get("at", 0) > 1, 75)
    w.talk.pump(2)


def note(name, seconds=2.0):
    """A look at the player in the middle of a case."""

    def look(w):
        w.talk.pump(seconds)
        w.facts[name] = w.playing()

    return look


def controlled(w):
    f = w.facts
    return {
        "it played": f["before"].get("on"),
        "it was paused": not f["paused"].get("on"),
        "it went on": f["again"].get("on") and f["again"].get("title") == f["before"].get("title"),
        "another song came": f["next"].get("title") not in ("", f["before"].get("title")),
        "it named the song": any(
            plain(f["before"].get("title", "?")) in plain(text) for text in w.words("told", "aloud")
        ),
    }


def control(pause, what, on, after):
    return [
        (0, named(0, "Play {}.")),
        ("ended", music),
        (0, note("before", 0)),
        (0, pause),
        ("ended", note("paused")),
        (0, what),
        ("told", lambda w: w.talk.pump(4)),
        (0, on),
        ("ended", note("again")),
        (0, after),
        ("ended", note("next", 5)),
    ]


def asked_first(w):
    """The person said that it is on the screen, and it is not: a question comes before any search."""
    at = [e["t"] for e in w.log if e["kind"] == "asks"]
    typed = [e["t"] for e in w.log if e["kind"] == "action" and "search" in e.get("line", "")]
    return bool(at) and (not typed or typed[0] > at[0])


def twice(w):
    """Waits for a page where several songs have the same name, and notes the second one of them."""
    songs(w)
    same = [s for s in w.facts["seen"] if plain(s["title"]) == "hallelujah" and "watch" in s["href"]]
    if len(same) < 2:
        raise RuntimeError("only one song has that name today")
    w.facts["wanted"], w.facts["who"] = same[1]["title"], same[1]["sub"]


def second_plays(w):
    now = playing(w)
    return {
        "the song plays": plays(w),
        "it is the second one": plain(now.get("artist", "?").split(",")[0].split(" & ")[0]) in plain(w.facts["who"]),
    }


MUSIC = [
    Live(
        "song on the page",
        "name",
        ("https://music.youtube.com/",),
        [
            [(0, named(0, "Play {} on the screen."))],
            [(0, named(1, "Play {}."))],
            [(0, named(2, "Can you play the song {} from this page?"))],
        ],
        from_page,
        songs,
    ),
    Live(
        "song in the results",
        "name",
        (ADDRESS + "coldplay",),
        [
            [(0, named(1, "Play {} on the screen."))],
            [(0, named(2, "Play {}."))],
            [(0, named(0, "Play the song called {} here."))],
        ],
        from_page,
        songs,
    ),
    Live(
        "song in other results",
        "name",
        (ADDRESS + "someone+like+you",),
        [
            [(0, named(1, "I want to hear {}, it is on this page."))],
            [(0, named(0, "Hey Freefall, please play the one called {}."))],
            [(0, named(2, "Put on {} from the list here."))],
        ],
        from_page,
        songs,
    ),
    Live(
        "nth song",
        "place",
        (ADDRESS + "imagine+dragons",),
        [
            [(0, place(1, "Play the second one."))],
            [(0, place(0, "Play the first song."))],
            [(0, place(2, "Play the third song on this page."))],
        ],
        from_page,
        songs,
    ),
    Live(
        "this playlist",
        "place",
        ("https://music.youtube.com/",),
        [[(0, "Play this playlist.")], [(0, "Play the playlist on the screen.")]],
        list_plays,
        inside,
    ),
    Live(
        "no music page",
        "search",
        ("https://example.com/",),
        [
            [(0, "Play Viva la Vida by Coldplay.")],
            [(0, "Play the song Viva la Vida.")],
            [(0, "I would like to listen to Viva la Vida from Coldplay.")],
        ],
        new_song,
        blank,
    ),
    Live(
        "song is elsewhere",
        "search",
        (ADDRESS + "someone+like+you",),
        [
            [(0, "Play Viva la Vida by Coldplay.")],
            [(0, "Play Someone Like You. No, play Viva la Vida by Coldplay instead.")],
        ],
        new_song,
        songs,
    ),
    Live(
        "not on the screen",
        "question",
        (ADDRESS + "someone+like+you",),
        [
            [(0, "Play Viva la Vida on the screen."), ("asks", "Yes, search for it.")],
            [(0, "Play the song Viva la Vida from this page."), ("asks", "Yes, please.")],
        ],
        new_song,
        songs,
        how=lambda w: {"asked before it searched": asked_first(w)},
    ),
    Live(
        "not on the screen, no",
        "question",
        (ADDRESS + "someone+like+you",),
        [[(0, "Play Viva la Vida on the screen."), ("asks", "No.")]],
        lambda w: {"nothing plays": not w.playing().get("on"), "no new search": stayed(w)},
        songs,
        how=lambda w: {"asked": w.count("asks") == 1},
    ),
    Live(
        "several fit",
        "question",
        (ADDRESS + "hallelujah",),
        [
            [(0, "Play Hallelujah."), ("asks", "The second one.")],
            [(0, "Play Hallelujah on the screen."), ("asks", "Number two.")],
        ],
        second_plays,
        twice,
        how=lambda w: {"asked which one": w.count("asks") >= 1, "no new search": stayed(w)},
    ),
    Live(
        "player",
        "control",
        (ADDRESS + "coldplay",),
        [
            control("Pause.", "What is playing?", "Go on with the music.", "Next song."),
            control("Pause the music, please.", "Which song is this?", "Play.", "Skip this song."),
        ],
        controlled,
        songs,
        limit=30,
    ),
]


# ---------------------------------------------------------------------------- videos, and other sites with music

YT = "https://www.youtube.com/"


def videos(w):
    songs(w, live.VIDEOS, 1)


def begins(nth, words):
    """Of a long title a person says only how it begins."""

    def say(w):
        found = [
            (s, " ".join(re.split(r"\s+[-–—|•(]+|[,|:(\[]", s["title"])[0].split()[:6]))
            for s in w.facts["seen"]
            if "watch" in s["href"]
        ]
        found = [
            (s, name)
            for s, name in found
            if easy(name)
            and len(name.split()) > 1
            and sum(plain(o["title"]).startswith(plain(name)) for o, _ in found) == 1
        ]
        if not found:
            raise RuntimeError("no title on this page can be said")
        song, name = found[nth % len(found)]
        w.facts["wanted"], w.facts["address"] = song["title"], song["href"]
        return words.format(name)

    return say


def video(nth, words):
    def say(w):
        song = [s for s in w.facts["seen"] if "watch" in s["href"]][nth]
        w.facts["wanted"], w.facts["address"] = song["title"], song["href"]
        return words

    return say


def number(address):
    return (re.search(r"[?&]v=([\w-]+)", address) or [""])[0]


def video_plays(w):
    now = playing(w)
    return {
        "a video plays": now.get("on"),
        "it is that one": bool(number(w.facts["address"])) and number(w.facts["address"])[3:] in w.url(),
        "no new search": stayed(w),
    }


def about(*words):
    """A video about something plays."""

    def check(w):
        now = playing(w)
        return {
            "a video plays": now.get("on"),
            "it is about that": bool(re.search("/(?:watch|shorts)", w.url()))
            and all(word in plain(f"{now.get('title')} {now.get('bar')}") for word in words),
        }

    return check


def watched(w):
    f = w.facts
    return {
        "it played": f["before"].get("on"),
        "full screen": f["full"].get("full"),
        "paused": not f["paused"].get("on"),
        "small again": not f["small"].get("full"),
        "back at the list": "results" in w.url(),
    }


def watching(full, pause, small, back):
    return [
        (0, video(0, "Play the first video.")),
        ("ended", music),
        (0, note("before", 0)),
        (0, full),
        ("ended", note("full")),
        (0, pause),
        ("ended", note("paused")),
        (0, small),
        ("ended", note("small")),
        (0, back),
    ]


def named_links(where):
    """The songs of a page in the order of the page, from the links that lead to them."""
    return (
        """(()=>{const seen=new Set([location.href]);return [...document.querySelectorAll('%s')].filter(e=>{const r=e.getBoundingClientRect(),t=e.innerText.trim();return t&&r.width&&r.top>60&&r.bottom<innerHeight&&!seen.has(e.href)&&seen.add(e.href)})
 .map(e=>({title:e.innerText.trim(),sub:'',kind:'row',href:'watch'}))})()"""
        % where
    )


SAAVN, CAMP = named_links('a[href*="/song/"]'), named_links('a[href*="/album/"],a[href*="/track/"]')


def on_site(least):
    def check(w):
        """Something else than YouTube: whether the page itself says that it plays, and what."""
        ok = w.until(lambda: w.playing().get("on"), 10)
        now = w.facts["playing"] = w.playing()
        wanted, _, by = w.facts["wanted"].partition(
            "\nby "
        )  # an album: its first song plays, and that has another name
        first = plain(wanted).split(" from ")[0]
        return {
            "something plays": ok,
            "it is that one": first[:least] in plain(f"{now.get('title')} {w.js('document.title')}")
            or plain(str(now.get("title")))[:least] in first
            or bool(by)
            and plain(by) in plain(str(now.get("artist"))),
        }

    return check


def needs_account(w):
    return {"it does not play": not w.playing().get("on")}


VIDEO = [
    Live(
        "video on the page",
        "name",
        (YT + "results?search_query=ted+talk",),
        [
            [(0, begins(0, "Play {}."))],
            [(0, begins(1, "Play the video {} on this page."))],
            [(0, begins(2, "Open the one called {}, please."))],
        ],
        video_plays,
        videos,
    ),
    Live(
        "nth video",
        "place",
        (YT + "results?search_query=guitar+lesson",),
        [
            [(0, video(0, "Play the first video."))],
            [(0, video(1, "Play the second one."))],
            [(0, video(1, "I want to watch the second video."))],
        ],
        video_plays,
        videos,
    ),
    Live(
        "find a video",
        "search",
        ("https://example.com/",),
        [
            [(0, "Find a video about how to tie a tie on YouTube and play it.")],
            [(0, "Search YouTube for how to tie a tie, then play the first video.")],
            [(0, "I want to watch a video about how to tie a tie.")],
        ],
        about("tie"),
        blank,
        limit=90,
    ),
    Live(
        "watching",
        "control",
        (YT + "results?search_query=guitar+lesson",),
        [
            watching("Full screen.", "Pause.", "Leave full screen.", "Go back."),
            watching(
                "Make the video full screen.",
                "Pause the video.",
                "Exit full screen, please.",
                "Go back to the results.",
            ),
        ],
        watched,
        videos,
        limit=40,
    ),
]
SITES = [
    Live(
        "jiosaavn",
        "place",
        ("https://www.jiosaavn.com/search/song/tum%20hi%20ho",),
        [
            [(0, place(0, "Play the first song."))],
            [(0, named(1, "Play {}."))],
            [(0, place(2, "Play the third song on this page."))],
        ],
        on_site(12),
        lambda w: songs(w, SAAVN, 3),
        limit=90,
    ),
    Live(
        "bandcamp",
        "place",
        ("https://bandcamp.com/discover/ambient",),
        [[(0, place(0, "Play the first one."))], [(0, place(1, "Play the second album."))]],
        on_site(8),
        lambda w: songs(w, CAMP, 2),
        limit=90,
    ),
    *[
        Live(
            f"{name} without an account",
            "no",
            (page,),
            [[(0, words)] for words in ways],
            needs_account,
            lambda w: w.talk.pump(6),
            how=lambda w: {"says why": w.said("sign", "log in", "account")},
            goal=lambda w: False,
        )
        for name, page, ways in (
            ("spotify", "https://open.spotify.com/search/coldplay", ("Play Yellow.", "Play the first song.")),
            (
                "soundcloud",
                "https://soundcloud.com/search/sounds?q=lofi%20piano",
                ("Play the first song on this page.",),
            ),
        )
    ],
]
ALL = dict(music=MUSIC, video=VIDEO, sites=SITES)
