"""Open or click something on screen by the name a person says: a chat, a link, a tab, a button.

Windows already knows the names of visible controls (UI Automation), so this needs no model and
sends nothing anywhere. The names are read, matched and forgotten; they are never logged.
"""

from __future__ import annotations

import re
import time
import unicodedata
from difflib import SequenceMatcher

BUTTON, CHECK, COMBO, EDIT, LINK, IMAGE, ROW, MENU, RADIO, TAB, TEXT, TREE, CUSTOM, GROUP, DATA, SPLIT = (
    50000,
    50002,
    50003,
    50004,
    50005,
    50006,
    50007,
    50011,
    50013,
    50019,
    50020,
    50024,
    50025,
    50026,
    50029,
    50031,
)
ROWS = {ROW, TREE, DATA}
PRESSABLE = {BUTTON, CHECK, LINK, MENU, RADIO, TAB, SPLIT} | ROWS
KINDS = PRESSABLE | {COMBO, EDIT, IMAGE, TEXT, CUSTOM, GROUP}
# What the person called it -> (words, control types). A chat is a row in a list.
WHAT = {
    "chat": (r"group chat|chat|conversation|contact|group|dm|thread|messages?", ROWS | {TEXT, LINK, BUTTON}),
    "link": (r"links?|hyperlink", {LINK}),
    "button": (r"button|icon", {BUTTON, SPLIT, MENU, CHECK, RADIO}),
    "field": (r"(?:search |text |input )?(?:box|bar|field)|input", {EDIT, COMBO}),
    "tab": (r"tab", {TAB}),
    "item": (r"menu item|item|option|entry|row|result|article|video|song|channel|playlist|section|heading", set()),
}
_VERB = r"(?:open(?: up)?|click(?: on)?|tap(?: on)?|press(?: on)?|select|choose|pick|go (?:in)?to|show me|hit)"
_POINTING = re.compile(
    r"^(?:it|that|this|these|those|here|there|them|everything|something|anything|nothing)\b|\bone$|"
    r"^(?:first|second|third|fourth|fifth|last|next|previous|top|bottom|\d+(?:st|nd|rd|th))\b",
    re.I,
)


def request(text: str) -> tuple[str, str] | None:
    """("Asha Rao", "chat") for "open Asha Rao's chat". None when the words do not name one visible thing."""
    from .router import _POLITE, polite_tail

    said = polite_tail(_POLITE.sub("", text.strip()).strip().rstrip(".!?"))
    m = re.fullmatch(_VERB + r"\s+(.{2,80})", said, re.I)
    if not m or "\n" in said:
        return None
    rest = re.sub(r"^(?:the|my|a|an|on)\s+", "", m[1].strip(" .,!?\"'"), flags=re.I)
    if re.search(r"\s(?:and|then|in|on|inside|using|from|to)\s|[,;:]", rest, re.I):
        # More than one step, or a place to look: that needs planning. But “Add to cart” may be the very name of a button.
        return (
            (rest, "exact")
            if re.match(r"(?:click|tap|press|hit)\b", said, re.I) and not re.search(r"[,;:]", rest)
            else None
        )
    what = ""
    for kind, (words, _) in WHAT.items():
        if tail := re.fullmatch(rf"(.+?)(?:'s|’s|s')?\s+(?:{words})", rest, re.I):
            what, rest = kind, tail[1]
            break
        if head := re.fullmatch(rf"(?:{words})\s+(?:(?:with|of|for|named|called)\s+)?(.+)", rest, re.I):
            what, rest = kind, head[1]
            break
    rest = re.sub(r"^(?:the|my)\s+", "", rest.strip(" \"'"), flags=re.I)
    if len(rest) < 2 or _POINTING.search(rest):
        return None
    return rest, what


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", text.casefold()).split())


_SOUNDS = [
    (re.compile(a), b)
    for a, b in (
        ("mn$", "m"),
        ("^kn", "n"),
        ("^wr", "r"),
        ("ph", "f"),
        ("sch|sh", "s"),
        ("ck|q", "k"),
        ("c(?=[eiy])", "s"),
        ("c", "k"),
        ("x", "ks"),
        ("w", "v"),
        ("(?<=.)h", ""),
        ("ee|ea|ie|y", "i"),
        ("oo|ou", "u"),
        (r"(.)\1+", r"\1"),
        ("(?<=..)(?:er|ar|ur|uh|ah|eh)$", "a"),
    )
]  # "Asher" is how "Asha" sounds


def _sound(word: str) -> str:
    word = "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c))
    for pattern, plain in _SOUNDS:
        word = pattern.sub(plain, word)
    return word


def sounds_like(said: str, saved: str) -> bool:
    """Every spoken word is another spelling of the saved name's words, in order: Kavin = Kaveen, not Ravi."""
    want, have = _norm(said).split(), _norm(saved).split()
    return bool(want) and len(have) >= len(want) and all(_sound(a) == _sound(b) for a, b in zip(want, have))


def joined(said: str, saved: str, guess: bool = False) -> float:
    """How close one spoken word is to the first two words of a name: "Asherau" is Asha Rao. The vowels are what gets lost.

    `guess`: equal consonants count for much. Only for a hint, because Marina is not Mary Ann."""
    want, have = _norm(said).split(), _norm(saved).split()
    if len(want) != 1 or len(have) < 2:
        return 0
    a, b = _sound(want[0]), "".join(map(_sound, have[:2]))
    if len(a) < 6 or a[:1] != b[:1]:
        return 0
    ratio, bones = (
        SequenceMatcher(None, a, b, autojunk=False).ratio(),
        [re.sub("[aeiouy]", "", word) for word in (a, b)],
    )
    return max(ratio, 0.9) if guess and bones[0] == bones[1] and len(bones[0]) > 1 and ratio > 0.65 else ratio


def alike(said: str, saved: str, guess: bool = False) -> float:
    """How close two names sound, from 0 to 1. "Kaveen Enna" is .9 like "Kaveen Anna", .7 like "Kaveen Kumar"."""
    want, have = _norm(said).split(), _norm(saved).split()
    a, b = " ".join(map(_sound, want)), " ".join(map(_sound, have[: len(want)]))
    if len(a) < 6 or a[:1] != b[:1]:
        return 0
    return max(SequenceMatcher(None, a, b, autojunk=False).ratio(), joined(said, saved, guess))


def _inside(a, b) -> bool:
    """The middle of rectangle a lies in rectangle b."""
    x, y = a[0] + a[2] // 2, a[1] + a[3] // 2
    return b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]


def _fit(name: str, title: str, kind: int) -> float:
    """How well a control's title answers to a spoken name. 0 = not at all."""
    want, have = _norm(name), _norm(title)
    if not want or not have:
        return 0
    if want == have:
        return 4
    if have.startswith(want + " "):
        after = title.strip()[len(name) :].lstrip()[:1]
        return 3 if not after.isalpha() else 2.5  # "Asha Rao, 2 unread" before "Asha Rao Work"
    if re.search(rf"(?<!\w){re.escape(want)}(?!\w)", have) and kind != TEXT and len(have) <= 6 * len(want):
        return 1
    # Speech can misspell a name. Below 1: used only when nothing fits better.
    start = " ".join(have.split()[: len(want.split())])
    if (len(want) >= 3 and sounds_like(name, title)) or (
        len(want) >= 10 and SequenceMatcher(None, want, start).ratio() >= 0.92
    ):
        return 0.8 + SequenceMatcher(None, want, have).ratio() * 0.1
    return 0


def choose(entries: list[dict], name: str, area, what: str = "") -> dict | None:
    """The one visible item a person means by `name`, or None.

    In a list, only the row's own name counts. A message that mentions somebody is not their chat."""
    return next(iter(_answers(entries, name, area, what)), None)


def equals(entries: list[dict], name: str, area, what: str = "") -> list[dict]:
    """The items that carry the very name of the chosen one and are as good as it: "Reply" under each comment."""
    found, apart = _answers(entries, name, area, what), []

    def rank(e):
        return (e.get("rank") or ("",) * 4)[:1] + (e.get("rank") or ("",) * 4)[
            1 if e["fit"] >= 1 else 2 :
        ]  # how close a misheard name is decides nothing

    if (
        found and found[0]["fit"] < 1
    ):  # a misheard name fits the text in a line as well as the line. The lines are what is meant
        lines = {
            id(line): dict(line, fit=e["fit"], row=None, rank=e.get("rank"))
            for e in found
            for line in [e["row"] or e]
            if line["kind"] in ROWS
        }
        found = (
            [found[0], *(e for e in lines.values() if not _inside(found[0]["rect"], e["rect"]))]
            if len(lines) > 1
            else found
        )

    def like(e):
        return (
            rank(e) == rank(found[0])
            or {e["fit"], found[0]["fit"]} == {2.5, 3}
            and (e["rank"][:1] + e["rank"][2:]) == (found[0]["rank"][:1] + found[0]["rank"][2:])
        )

    for e in found:
        other = _norm(e["title"]) != _norm(found[0]["title"])
        # “Asha” is Asha Rao as much as Asha Rao Work. Of links and buttons that begin alike the first is meant.
        if other and (e["kind"] not in ROWS or what == "exact" or not _as_good(name, found[0], e)):
            continue
        if (
            (e["fit"] >= 1 or other or found[0]["fit"] < 1)
            and like(e)
            and not any(
                _inside(e["rect"], o["rect"]) or _inside(o["rect"], e["rect"]) or e["row"] and e["row"] is o["row"]
                for o in apart
            )
        ):
            apart.append(e)
    return apart


# What a list says about somebody after the name. It is no part of it.
STATUS = re.compile(
    r"[\W_]*(?:\d{1,2}[:.]\d\d|\d+ (?:unread|new|messages?)|unread|online|offline|typing|today|yesterday|(?:last )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:mon|tue|wed|thu|fri|sat|sun)\b[ ,.]+\d|(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)\w*\.? \d+|\d{1,2}\.? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|pinned|muted)\b",
    re.I,
)


def _as_good(name, first, other) -> bool:
    """Whether a name means this other line as much as the first one."""
    if first["fit"] < 1 and other["fit"] < 1:
        return _norm(first["title"]).split()[0] == _norm(other["title"]).split()[0]

    def status(e):
        return bool(STATUS.match(e["title"].strip()[len(name) :]))

    if first["fit"] == 3 and other["fit"] == 2.5 and status(other) and not status(first):
        return True  # “Tom, Ana, Leo” and “Tom yesterday hi”
    return first["fit"] == other["fit"] and (
        first["fit"] in (1, 2.5) or first["fit"] == 3 and (status(other) or not status(first))
    )


ANSWERS = re.compile(
    r"(?:cancel|discard|stay|keep|save|delete|remove|ok|okay|yes|no|continue|go back|leave|close|replace|skip|allow|block|not now|later|retry|try again|don['’]?t)\b",
    re.I,
)


def question(before, after) -> str:
    """A question that came up with a click, such as “Discard your draft?”, in words for the person. "" when none did."""
    from .cloud import withheld

    known = {(e["kind"], _norm(e["title"])) for e in before}
    new = [e for e in after if e["title"] and (e["kind"], _norm(e["title"])) not in known]
    asks = next(
        (
            e["title"].strip()
            for e in new
            if e["kind"] in (TEXT, GROUP) and re.search(r"\w[”\"')]?\?(?:\s|$)", e["title"]) and len(e["title"]) <= 160
        ),
        "",
    )
    # The page may have had a “Cancel” already. One at another place is another one.
    places = {(_norm(e["title"]), tuple(e["rect"][:2])) for e in before if e["rect"]}
    new += [
        e
        for e in after
        if e["title"]
        and e not in new
        and ANSWERS.match(e["title"])
        and e["rect"]
        and (_norm(e["title"]), tuple(e["rect"][:2])) not in places
    ]
    buttons = list(
        dict.fromkeys(
            e["title"].strip()
            for e in new
            if (e["kind"] == BUTTON or e["kind"] == LINK and ANSWERS.match(e["title"]))
            and _norm(e["title"]) not in ("close", "minimize", "maximize", "restore")
        )
    )
    # Without an answer among them it is a message that asks something, beside new buttons of the page.
    if not asks or not 2 <= len(buttons) <= 5 or not any(ANSWERS.match(b) for b in buttons) or withheld(asks):
        return ""
    # “Yes” and “No” said aloud could come back through the microphone as the answer.
    plain = any(re.match(r"(?:yes|no|ok|okay)\b", b, re.I) for b in buttons)
    return f" It asks: “{asks}”" + ("" if plain else f" You can say {', '.join(buttons[:-1])} or {buttons[-1]}.")


def _answers(entries, name, area, what):
    """Everything that answers to the name, the best one first."""
    left, top, right, bottom = area
    seen = [
        e
        for e in entries
        if e["rect"]
        and min(e["rect"][2:]) > 3
        and e["kind"] in KINDS
        and e["enabled"]
        and _inside(e["rect"], (left, top, right - left, bottom - top))
    ]
    rows = [e for e in seen if e["kind"] in ROWS]
    wanted = WHAT[what][1] if what in WHAT else set()
    found = []
    for e in seen:
        fit = _fit(name, e["title"], e["kind"])
        if not fit or what == "exact" and fit < 4:
            continue
        x, y, w, h = e["rect"]
        if e["kind"] == GROUP and (fit < 4 or w * h > 0.2 * (right - left) * (bottom - top)):
            continue
        row = None
        if e["kind"] not in ROWS:
            holders = [r for r in rows if _inside(e["rect"], r["rect"]) and r["rect"][2] * r["rect"][3] > w * h]
            row = min(holders, key=lambda r: r["rect"][2] * r["rect"][3], default=None)
            if row and not _norm(row["title"]).startswith(_norm(e["title"])):
                _, ry, _, rh = row["rect"]
                if rh > 2.2 * h and y + h / 2 > ry + rh / 2:
                    continue  # the second line of a row: a preview, not the row's name
        fits_word = not wanted or e["kind"] in wanted
        found.append(
            (
                (not fits_word, -round(fit, 2), not (row or e["kind"] in ROWS), e["kind"] not in PRESSABLE, y // 8, x),
                dict(e, fit=fit, row=row),
            )
        )
        found[-1][1]["rank"] = found[-1][0][:4]
    if what == "field" and not any(f["kind"] in wanted for _, f in found):
        return []
    if not found and what not in ("field", "exact"):
        # A misheard name: taken only when it is much closer to one name than to any other.
        near = sorted(
            (-alike(name, e["title"]), len(e["title"]), n)
            for n, e in enumerate(seen)
            if e["kind"] in PRESSABLE | {TEXT} and len(_norm(e["title"])) < 4 * len(name)
        )
        if near and near[0][0] <= -0.84:
            best = seen[near[0][2]]
            first = " ".join(_norm(best["title"]).split()[: len(_norm(name).split())])
            if all(score > near[0][0] + 0.1 or _norm(seen[n]["title"]).startswith(first) for score, _, n in near[1:]):
                holders = [r for r in rows if best["kind"] not in ROWS and _inside(best["rect"], r["rect"])]
                same = [
                    dict(seen[n], fit=0.7, row=None)
                    for _, _, n in near[1:]
                    if best["kind"] in ROWS and seen[n]["kind"] in ROWS and _norm(seen[n]["title"]).startswith(first)
                ]
                return [
                    dict(best, fit=0.7, row=min(holders, key=lambda r: r["rect"][2] * r["rect"][3], default=None)),
                    *same,
                ]
    return [e for _, e in sorted(found, key=lambda f: f[0])]


def writing_place(entries: list[dict], area) -> dict | None:
    """The one text field on screen that is meant for writing, such as a chat's message box. None when unclear."""
    left, top, right, bottom = area
    fields = [
        e
        for e in entries
        if e["kind"] == EDIT
        and e["enabled"]
        and e["rect"]
        and min(e["rect"][2:]) > 8
        and _inside(e["rect"], (left, top, right - left, bottom - top))
        and not re.search(r"\b(?:search|find|filter|address|url|go to)\b", e["title"], re.I)
    ]
    if len(fields) > 1:
        fields = [
            e
            for e in fields
            if re.search(r"\b(?:message|type|write|reply|comment|note|compose|body|post|chat|ask)\b", e["title"], re.I)
        ]
    return dict(fields[0], fit=4, row=None) if len(fields) == 1 else None


# ---------------------------------------------------------------------------- live window


def visible(win, more=()) -> list[dict]:
    """Every named control that is on screen in one window, in one cross-process call."""
    from . import uia, winutil as wu

    if wu.user32.IsHungAppWindow(win.hwnd):
        return []  # it would keep the question waiting
    return [e for e in uia.on_screen(win) if e["kind"] in KINDS or e["kind"] in more]


def _picture(rect):
    from .ground import grab

    return grab(rect).convert("L")


def _moved(before, after, rect, skip) -> float:
    """Share of the picture that changed, leaving out the clicked item itself."""
    from PIL import ImageChops, ImageDraw

    difference = ImageChops.difference(before, after).point([0] * 14 + [255] * 242)
    x, y, w, h = skip
    ImageDraw.Draw(difference).rectangle((x - rect[0], y - rect[1], x - rect[0] + w, y - rect[1] + h), fill=0)
    return difference.histogram()[255] / (difference.width * difference.height)


def _sign(win, entries, name):
    """What tells one view from another, without keeping page text."""
    want = _norm(name)
    return dict(
        title=win.title,
        hwnd=win.hwnd,
        headings=sum(e["fit"] >= 1 for e in (dict(fit=_fit(name, x["title"], x["kind"])) for x in entries)),
        chosen=any(e["selected"] and _norm(e["title"]).startswith(want) for e in entries),
    )


def usable(win, ui_pid: int = 0, named_apps=(), sign_in: bool = False) -> bool:
    """A window where an item may be clicked: not Freefall, a shell, or an AI chat nobody named. A sign-in page only with `sign_in`."""
    from . import winutil as wu

    return bool(
        win
        and win.pid != ui_pid
        and not wu.protected_reason(win)
        and (sign_in or not wu.AUTH_TITLE.search(win.title))
        and win.exe != "explorer.exe"
        and (win.exe not in wu.AI_CHAT_EXES or win.exe in named_apps)
    )


def click(
    name: str,
    emit,
    stopped,
    *,
    what: str = "",
    ui_pid: int = 0,
    stale_diff: float = 30.0,
    wait: float = 2.0,
    flight=None,
    named_apps=(),
    tries: int = 2,
    pick=None,
    agreed: bool = False,
    more=(),
) -> dict | None:
    """Click the visible item called `name` with the real mouse and check that something happened.

    `pick(entries, area)` chooses the item instead of the name. None: it is not on screen (nothing was touched).
    Status "many": several carry this name, `rows` are they, and nothing was touched. `agreed`: the user has chosen this button already."""
    from . import ground, winutil as wu
    from .intent import act

    if not agreed and act(name):
        return None  # Send, Delete, Pay, Allow...: these keep their own confirmation path
    end = time.monotonic() + wait
    hit = win = None
    entries: list[dict] = []
    count = -1
    while not stopped():
        win = wu.foreground()
        if usable(win, ui_pid, named_apps):
            try:
                entries = visible(win, more) if more else visible(win)
            except (OSError, ValueError):
                entries = []
            hit = pick(entries, win.rect) if pick else choose(entries, name, win.rect, what)
            # A name that only sounds alike is taken once the page has stopped growing.
            if hit and (hit["fit"] >= 1 or len(entries) == count):
                break
            count = len(entries)
        if time.monotonic() >= end:
            break
        time.sleep(0.25)
    if stopped():
        return dict(status="stopped", summary="Stopped.")
    if not hit:
        return None
    if not pick and len(same := equals(entries, name, win.rect, what)) > 1:
        equal = len({_norm(e["title"]) for e in same}) == 1
        return dict(
            status="many",
            summary=(
                f"I see “{hit['title'][:60]}” {len(same)} times." if equal else f"Several names begin with “{name}”."
            )
            + " Which one do you mean?",
            rows=[dict(title=e["title"], kind=e["kind"], rect=e["rect"], hwnd=win.hwnd) for e in same[:20]],
        )
    x, y, w, h = hit["rect"]
    screen = wu.monitor_rect_for(win.hwnd)
    # Stay on the visible part of a long row.
    l, t, r, b = (max(x, win.rect[0]), max(y, win.rect[1]), min(x + w, win.rect[2]), min(y + h, win.rect[3]))
    point = (l + r) // 2, (t + b) // 2
    # A row also reads out its message: only ever show or speak the name.
    label = (
        hit["title"]
        if hit["fit"] >= 4
        else name
        if hit["fit"] >= 1
        else " ".join(hit["title"].split()[: len(name.split())])
    ).strip(" ,;:")[:60]
    before, picture = _sign(win, entries, label), _picture(screen)

    def still(current):
        try:
            now = visible(current)
        except (OSError, ValueError):
            return False
        return current.hwnd == win.hwnd and any(
            e["title"] == hit["title"]
            and e["kind"] == hit["kind"]
            and all(abs(p - q) <= 3 for p, q in zip(e["rect"], hit["rect"]))
            for e in now
        )

    ground.flight = flight
    result = ground.grounded_click(
        emit,
        stopped,
        target="the named item",
        expect_exe=win.exe,
        ui_pid=ui_pid,
        stale_diff=stale_diff,
        point=point,
        validate=still,
    )
    if not result["ok"]:
        if stopped():
            return dict(status="stopped", summary="Stopped.")
        if tries and result.get("stale"):
            # Nothing was clicked. The list moved or a caption passed over it: look again.
            time.sleep(0.3)
            return click(
                name,
                emit,
                stopped,
                what=what,
                ui_pid=ui_pid,
                stale_diff=stale_diff,
                wait=wait,
                flight=flight,
                named_apps=named_apps,
                tries=tries - 1,
                pick=pick,
                agreed=agreed,
                more=more,
            )
        return dict(
            status="unverified",
            summary=f"I found {label}, but the screen changed before I could click it. Please say it again.",
            stale=bool(result.get("stale")),
        )
    if hit["kind"] in (EDIT, COMBO):
        return dict(status="done", summary=f"The {label} field is ready.")
    from .window_actions import display_name

    start, moved, app, after = time.monotonic(), 0.0, display_name(win), None

    def over(summary, seen):
        asks = question(entries, seen["entries"]) if seen else ""
        return dict(status="done", summary=summary + asks, **(dict(say=True) if asks else {}))

    while time.monotonic() < start + 3 and not stopped():
        time.sleep(0.15)
        if not wu.answers(win.hwnd):
            if (
                not wu.wait_for_app(
                    win.hwnd, stopped, lambda: emit("progress", now=f"Waiting for {app}, it does not answer")
                )
                and not stopped()
            ):
                return dict(
                    status="unverified",
                    summary=f"I clicked {label} once, but {app} does not answer. I can wait, or you can say “close it”.",
                )
            start = time.monotonic()
            continue
        now = wu.foreground()
        if not now:
            continue
        try:
            shown = visible(now)
            after = dict(_sign(now, shown, label), entries=shown)
        except (OSError, ValueError):
            continue
        if (
            (after["hwnd"], after["title"]) != (before["hwnd"], before["title"])
            or after["chosen"] > before["chosen"]
            or after["headings"] > before["headings"]
        ):
            emit("verify", method="named item", p=1.0)
            return over(f"Opened {label}.", after)
        moved = _moved(picture, _picture(screen), screen, hit["rect"])
        if moved > 0.02 and time.monotonic() > start + 0.9:
            break
    emit("verify", method="picture change", p=round(min(1.0, moved * 20), 2))
    if moved > 0.002:
        return over(f"Clicked {label}.", after)
    if hit["selected"] or (hit["row"] or {}).get("selected"):
        return dict(status="done", summary=f"{label} is already open.")
    return dict(status="unverified", summary=f"I clicked {label}, but nothing on the screen changed.")
