"""Text by voice: what is written for the words that were heard, and changing words that already stand in a field.

Everything happens on this PC. What is written or read here is in no report, no log and no question to a model:
a result says how it went, never what the text is.
"""

from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from difflib import SequenceMatcher
from types import SimpleNamespace

from . import steps, tongues, winutil as wu
from .listed import BROWSERS
from .mind import NUMBERS
from .router import VK_CONTROL, VK_RETURN, _Unexpected

LIMIT = 200_000  # characters of a text that is searched. A longer one is written to, but not changed
PATIENCE = 1.5  # seconds until a field shows what was typed
SILENT = 15.0  # seconds without a word from the ear, in the middle of a phrase. Then what stands there is all
SECRET = "secret"
PAGES = {"notepad.exe", "winword.exe", "wordpad.exe", "soffice.bin"}  # Enter is a new line there. Elsewhere it may send

# ---- what is written for what is heard

BOTH, LEFT, FREE = "both", "left", "free"  # what a mark sticks to
MARKS = {
    "comma": (",", LEFT),
    "full stop": (".", LEFT),
    "period": (".", LEFT),
    "question mark": ("?", LEFT),
    "exclamation mark": ("!", LEFT),
    "exclamation point": ("!", LEFT),
    "semicolon": (";", LEFT),
    "colon": (":", LEFT),
    "percent sign": ("%", LEFT),
    "new line": ("\n", LEFT),
    "newline": ("\n", LEFT),
    "next line": ("\n", LEFT),
    "new paragraph": ("\n\n", LEFT),
    "next paragraph": ("\n\n", LEFT),
    "open quote": ('"', FREE),
    "open quotes": ('"', FREE),
    "close quote": ('"', LEFT),
    "close quotes": ('"', LEFT),
    "unquote": ('"', LEFT),
    "open bracket": ("(", FREE),
    "open parenthesis": ("(", FREE),
    "close bracket": (")", LEFT),
    "close parenthesis": (")", LEFT),
    "hash sign": ("#", FREE),
    "hashtag": ("#", FREE),
    "dash": ("-", FREE),
    "ampersand": ("&", FREE),
    "plus sign": ("+", FREE),
    "equals sign": ("=", FREE),
    "hyphen": ("-", BOTH),
    "underscore": ("_", BOTH),
    "slash": ("/", BOTH),
    "forward slash": ("/", BOTH),
    "backslash": ("\\", BOTH),
    "at sign": ("@", BOTH),
    "dot": (".", BOTH),
}
AS_IS, NAMED = (
    "\ue000",
    "\ue001",
)  # stand before a word whose first letter stays, and before a mark that is meant as a word
_MARK = re.compile(rf"(?<!{NAMED})\b(" + "|".join(sorted(MARKS, key=len, reverse=True)) + r")\b[,.;:!?]*", re.I)
# “a new line of shoes”, “the word comma”: the word itself is meant.
_ARTICLE = re.compile(r"\b(?:a|an|the|my|your|our|their|its|each|every|long|short|trial|same|polka|words?)\s+$", re.I)
_NUMBER = "|".join(NUMBERS)
_DIGIT = "|".join(list(NUMBERS)[:10])
CAPITAL = {
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "january",
    "february",
    "april",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
    "i",
}
SMALL = set(
    "a an and are as at because but by for from he her his i'm if in is it my not of on or our she so that the their then there they this to today tomorrow was we "
    "when which while who will with would yesterday you your".split()
) - {"i'm"}
_CALLED = re.compile(r"\b(?:dear|hi|hello|hey|mr|mrs|ms|miss|dr|prof|named|called)\.? *$", re.I)  # a name comes next
_GREETING = re.compile(
    r"(?:dear|hi|hello|hey|good (?:morning|afternoon|evening))\b|.*\b(?:regards|wishes|sincerely|faithfully|thanks|love|cheers)\W*$",
    re.I,
)


def own_words():
    """The user's own words, when Freefall keeps some."""
    try:
        from . import memory

        return list(memory.words())
    except Exception:
        return []


def _figures(text):
    """Numbers in a row are digits: “nine eight seven six” is a phone number, “one of them” is not."""

    def digit(word):
        return str(NUMBERS.get(word.lower(), word))

    text = re.sub(rf"\bnumerals? ({_NUMBER})\b", lambda m: digit(m[1]), text, flags=re.I)
    text = re.sub(
        rf"\b(\d+|{_NUMBER}) point ((?:\d+|{_DIGIT})(?: (?:{_DIGIT}))*)\b",
        lambda m: digit(m[1]) + "." + "".join(map(digit, m[2].split())),
        text,
        flags=re.I,
    )
    return re.sub(
        rf"\b(?:{_DIGIT})(?:[ -](?:{_DIGIT})){{2,}}\b",
        lambda m: "".join(map(digit, re.split("[ -]", m[0]))),
        text,
        flags=re.I,
    )


def quoted(text):
    """A quotation mark at the end of this text opens something."""
    return text.endswith("“") or text.endswith('"') and text.rsplit("\n", 1)[-1].count('"') % 2 == 1


def begins(before):
    """A sentence begins after this text. None: it cannot be told."""
    line = before.rstrip(" \t")
    if not line or line.endswith("\n"):
        return True
    if quoted(line) or line[-1] in ":([{#@":
        return None
    return line.rstrip("\"'”’)]")[-1:] in (".", "!", "?", "…")


def gap(before, text):
    """The space between what stands there and what comes."""
    if not before or not text or before[-1].isspace() or text[0] in ",.;:!?%)]}…\n” ":
        return ""
    if quoted(before) or before[-1] in "([{/\\@#_" or before[-1] == "-" and before[-2:-1] not in (" ", ""):
        return ""
    return " "


def _first(words, before, names):
    """The first letter as the place asks for it: the ear begins every phrase with a capital."""
    word = re.match(r"\S*", words)[0]
    core = re.sub(r"^\W+|\W+$", "", word)
    now = begins(before)
    if words.startswith(AS_IS) or now is None or not core or not core[0].isalpha() or re.search(r"\w[@.]\w", core):
        return words
    at = words.index(core[0])
    if now:
        return words[:at] + words[at].upper() + words[at + 1 :]
    follows = words[len(word) :].lstrip()[:2]
    name = follows[:1].isupper() and follows not in ("I", "I ", "I'") and word == core and core.lower() not in SMALL
    if (
        name
        or core[1:] != core[1:].lower()
        or core.lower() in CAPITAL
        or core.lower().startswith("i'")
        or core.casefold() in {n.casefold() for n in names}
        or _CALLED.search(before)
        and core.lower() not in SMALL
    ):
        return words
    return words[:at] + words[at].lower() + words[at + 1 :]


def written(heard, before="", names=(), typed=False):
    """What to write for a phrase when `before` stands left of the cursor. `typed`: these very words, without a sentence made of them."""
    heard = _figures(" ".join(tongues.signs(heard).split()))
    heard = re.sub(r"\ball caps (\w+)", lambda m: m[1].upper(), heard, flags=re.I)
    heard = re.sub(
        r"\b(\w+ )?(?:capital|cap) (?!(?:of|city|cities|gains?|letters?|punishment|market|is|was)\b)(\w)",
        lambda m: m[0] if m[1] and _ARTICLE.search(m[1]) else (m[1] or "") + AS_IS + m[2].upper(),
        heard,
        flags=re.I,
    )
    heard = re.sub(rf"\bliteral (?={'|'.join(MARKS)})", NAMED, heard, flags=re.I)
    marks = [m for m in _MARK.finditer(heard) if not _ARTICLE.search(heard[: m.start()])]
    out, at, tight = "", 0, False
    for mark in [*marks, None]:
        words = heard[at : mark.start() if mark else None].strip()
        char, sticks = MARKS[mark[1].lower()] if mark else ("", "")
        if at:
            words = re.sub(r"^[\s,.;:!?]+(?=\w|$)", "", words)  # the ear's own marks around a spoken one
        if "\n" in char:
            line = (before + out + words).rsplit("\n", 1)[-1].strip()
            words = words if _GREETING.match(line) else words.rstrip(" ,")
            if len(line.split()) < 4:
                words = words.rstrip(".")
        elif mark:
            words = words.rstrip(" ,;:" if sticks == FREE else " ,.;:!?")
        elif words.endswith(".") and not words.endswith("..") and not re.search(r"[.!?…]\s", words):
            if typed or len(words.split()) < 3 and not (before + out).rstrip(" ").rsplit("\n", 1)[-1]:
                words = words[:-1]  # a name, an entry of a list, a word to search for
        if words:
            words = words if tight or typed and not out else _first(words, before + out, names)
            out += ("" if tight else gap(before + out, words.lstrip(AS_IS + NAMED))) + words
        if mark:
            out += (gap(before + out, "x") if sticks == FREE else "") + char
            tight = sticks == BOTH
            at = mark.end()
    return out.replace(AS_IS, "").replace(NAMED, "")


# The first words of what is no text when more follows: “new line”, “scratch that”. They wait for the next word.
_BEGINS = {name.split()[0] for name in MARKS if " " in name} | {
    "stop",
    "end",
    "finish",
    "quit",
    "scratch",
    "all",
    "capital",
    "cap",
    "caps",
    "numeral",
    "literal",
}


def steady(heard, paused=False):
    """The part of an unfinished phrase that will hardly change any more. The last word may be only half of one, unless they pause."""
    words = heard.split()
    words = words if paused else words[:-1]
    while words and re.sub(r"\W", "", words[-1]).lower() in _BEGINS:
        words.pop()
    return " ".join(words).rstrip(" .,;:!?…-")


# ---- finding words again


def _same(word):
    word = re.sub(r"['’]", "", word.casefold())
    return str(NUMBERS.get(word, word))


def _tokens(text):
    return [
        (m.start(), m.end(), _same(m[0]))
        for m in re.finditer(rf"(?:[^\W_]|[{tongues.LETTERS}])+(?:['’](?:[^\W_]|[{tongues.LETTERS}])+)*", text)
    ]


def key(words):
    """Words as compared: no case, no marks, no spaces."""
    return "".join(word for _, _, word in _tokens(words))


def find(text, words):
    """The places of these words. When they stand nowhere like this, words that look much like them."""
    tokens, want = _tokens(text), key(words)
    if not want:
        return []
    found, n = [], 0
    while n < len(tokens):
        joined, end = "", n
        while end < len(tokens) and len(joined) < len(want) and want.startswith(joined):
            joined, end = joined + tokens[end][2], end + 1
        if joined == want:
            found.append((tokens[n][0], tokens[end - 1][1]))
            n = end
        else:
            n += 1
    if found:
        return found
    size, known = len(_tokens(words)), {}

    def alike(other):
        if other not in known:
            match = SequenceMatcher(None, want, other, autojunk=False)
            near = other[:1] == want[:1] and abs(len(other) - len(want)) <= 2 and not want.isdigit()
            known[other] = match.ratio() if near and match.quick_ratio() >= 0.8 else 0
        return known[other]

    spots = [
        (tokens[n][0], tokens[n + size - 1][1], alike("".join(word for _, _, word in tokens[n : n + size])))
        for n in range(len(tokens) - size + 1)
    ]
    best = max((spot[2] for spot in spots), default=0)
    return [spot[:2] for spot in spots if spot[2] == best] if best >= 0.8 else []


def _ends(text, start, end):
    """How to find this part in the field: its first and its last line, each with the number of the same words before it."""
    lines = [line for line in re.finditer(r"[^\n]+", text[start:end])]
    if not lines:
        return None
    return [(line[0], text[: start + line.start()].count(line[0])) for line in (lines[0], lines[-1])]


def stamp(text):
    """To know a phrase again without keeping or reporting it."""
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def _plain(text):
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("\xa0", " ")


def _equal(one, other):
    return steps.plain(_plain(one)).casefold() == steps.plain(_plain(other)).casefold()


# ---- the field with the cursor, through Windows UI Automation


def _focused(engine, win):
    """The text field with the cursor, SECRET for a password, None for everything else. A field has to be released."""
    from . import uia

    el = uia.P(uia.interface(engine, 8))
    good = False
    try:
        if not el or not uia.within(el, win):
            return None
        if uia.prop(el, 30019) is not False:
            return SECRET
        kind = uia.prop(el, 30003)
        page = kind == 50030 and (
            wu._class(win.hwnd) == "Chrome_WidgetWin_1" or uia.prop(el, 30002) != win.pid
        )  # a web page to read
        if (
            uia.ROLES.get(kind) not in uia.FIELDS
            or page
            or uia.prop(el, 30010) is not True
            or uia.prop(el, 30043) is True
            and uia.prop(el, 30046) is True
        ):
            return None
        good = True
        return el
    finally:
        if not good:
            uia.release(el)


def _read(part, limit=-1):
    from . import uia

    raw = uia.P(uia.interface(part, 12, (uia.I,), limit))
    if not raw:
        return ""
    try:
        text = uia.c.wstring_at(raw.value, uia.aut.SysStringLen(raw))
        return (
            text.replace("\ufffc", " ")
            .replace("\xa0", " ")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\v", "\n")
        )
    finally:
        uia.aut.SysFreeString(raw)


SEEK = re.compile(r"\b(?:search|find|filter|address|url|go to)\b", re.I)


def place(win, size=400, whole=False):
    """The field with the cursor: text left of the cursor, selected text, the next character, whether it has several lines.

    `whole` reads all of it, else `size` characters before the cursor. `before` is None when the app does not tell where the
    cursor is. SECRET for a password field, None without a field."""
    from . import uia
    from .uia import I, P, call, interface, release

    held = []

    def keep(ptr):
        held.append(ptr)
        return ptr

    with uia.session(win.hwnd) as (_, _, engine):
        el = _focused(engine, win)
        if el is None or el == SECRET:
            return el
        try:
            kind, handle = uia.prop(el, 30003), uia.prop(el, 30020)
            lines = (
                kind == 50030
                or "multiline=true" in str(uia.prop(el, 30102) or "").replace(" ", "").lower()
                or bool(handle and wu._class(handle).lower() == "edit" and wu.user32.GetWindowLongW(handle, -16) & 4)
            )
            spot = SimpleNamespace(
                text="", before=None, chosen="", after="", lines=lines, name=str(uia.prop(el, 30005) or "")
            )
            try:
                pattern = keep(uia._text_pattern(el))
                found = keep(interface(pattern, 5)) if pattern else None
                count = I()
                if found:
                    call(found, 3, (P,), uia.c.byref(count))
                if count.value:
                    moved = I()
                    cursor, page = keep(interface(found, 4, (I,), 0)), keep(interface(pattern, 7))
                    left, right = keep(interface(cursor, 3)), keep(interface(cursor, 3))
                    call(left, 15, (I, P, I), 1, cursor, 0)  # nothing yet, right before the cursor
                    if whole:
                        call(left, 15, (I, P, I), 0, page, 0)
                        spot.text = _read(page, LIMIT)
                    else:
                        call(left, 14, (I, I, I, P), 0, 0, -size, uia.c.byref(moved))
                    call(right, 15, (I, P, I), 0, cursor, 1)
                    call(right, 14, (I, I, I, P), 1, 0, 1, uia.c.byref(moved))
                    spot.chosen, spot.after, spot.before = _read(cursor, LIMIT), _read(right, 2), _read(left, LIMIT)
            except OSError:
                spot.before = None
            if spot.before is None:
                spot.text, spot.chosen, spot.after = uia.prop(el, 30045) or "", "", ""
            spot.lines = lines or "\n" in spot.text + (spot.before or "")
            return spot
        finally:
            for ptr in reversed(held):
                release(ptr)
            release(el)


def choose(win, first, last):
    """Select from one place to another, each given as (words, how often they stand before). As with the mouse, nothing is typed."""
    from . import uia
    from .uia import I, P, call, interface, release

    held = []

    def keep(ptr):
        held.append(ptr)
        return ptr

    def spot(page, words, nth):
        area, part = keep(interface(page, 3)), None
        uia.aut.SysAllocString.restype = P
        raw = P(uia.aut.SysAllocString(uia.c.c_wchar_p(words)))
        try:
            for _ in range(nth + 1):
                part = keep(interface(area, 8, (P, I, I), raw, 0, 0))
                if not part:
                    return None
                call(area, 15, (I, P, I), 0, part, 1)
        finally:
            uia.aut.SysFreeString(raw)
        return part

    with uia.session(win.hwnd) as (_, _, engine):
        el = _focused(engine, win)
        if el is None or el == SECRET:
            return False
        try:
            pattern = keep(uia._text_pattern(el))
            page = keep(interface(pattern, 7)) if pattern else None
            begin = spot(page, *first) if page else None
            end = begin if last == first else spot(page, *last) if begin else None
            if not end:
                return False
            if end is not begin:
                call(begin, 15, (I, P, I), 1, end, 1)
            call(begin, 16)
            call(begin, 19, (I,), 0)
            return True
        finally:
            for ptr in reversed(held):
                release(ptr)
            release(el)


# ---- the hands


class Hands(steps.Hands):
    reason = ""

    def fail(self, why):
        return dict(super().fail(why), reason=self.reason)

    def refuse(self, reason, why):
        self.reason = reason
        raise _Unexpected(why)

    def _guard_fg(self, expect_hwnd):
        """Also a sign-in page may be written on: nothing of it leaves this PC, and `spot` keeps out of its password fields."""
        if wu.input_desktop().lower() != "default":
            raise _Unexpected("secure desktop")
        front = wu.foreground()
        if not front or front.hwnd != expect_hwnd:
            raise _Unexpected("the window in front changed, so I stopped")
        if why := wu.protected_reason(front):
            raise _Unexpected(why)
        self.expected = expect_hwnd

    def tap(self, win, *codes, times=1):
        self._guard_fg(win.hwnd)
        for _ in range(times):
            self._check()
            if wu.user32.GetForegroundWindow() != win.hwnd:
                raise _Unexpected("the window in front changed, so I stopped")
            wu._send([steps._key(code, False) for code in codes] + [steps._key(code, True) for code in reversed(codes)])
            time.sleep(0.004)

    def see(self, win, **how):
        try:
            return place(win, **how)
        except (OSError, ValueError):
            return None

    def spot(self, win, **how):
        """The field with the cursor. Without one, or in a password field, this step ends."""
        now = self.see(win, **how)
        if now == SECRET:
            self.refuse(
                "secret", "that is a password field. Say “my password is” and the password, and I write it there"
            )
        if now is None:
            self.refuse("no_field", "the cursor is not in a text field. Say “click” and its name")
        return now

    def settled(self, win, good, **how):
        """The field once it is as wanted, or as it is after a moment."""
        end = time.monotonic() + PATIENCE
        while True:
            now = self.see(win, **how)
            if now == SECRET:
                now = None
            if now and good(now) or time.monotonic() > end:
                return now
            self._check()
            time.sleep(0.04)

    def go_to_field(self, win):
        """Like a person who clicks into the message box first, when there is only one."""
        now = self.see(win)
        if (
            now is not None
            and win.exe in ("msedge.exe", "chrome.exe")
            and not re.match(r"(?:new tab|about:blank|untitled)", win.title, re.I)
        ):
            from .media import address

            if address(win, focused=True) is not None:
                now = None  # the address bar, not a place on the page
        if now is None:
            from . import names

            names.click(
                "the text box",
                self.emit,
                self.stopped,
                ui_pid=self.ui_pid,
                wait=0.6,
                flight=getattr(self, "flight", None),
                named_apps=self.named_apps,
                pick=names.writing_place,
            )
            win = self.front()
            self.settled(win, bool)
        return win

    def go_to(self, win, place):
        """Click into the field that the user named, such as “my note”. Else into the only one there is, when it is just called that."""
        from . import names

        words = re.sub(r"^(?:my|the|this) ", "", names._norm(place))

        if (
            re.fullmatch(r"(?:note|document|text|page|file|editor|letter|message)s?", words)
            and (now := self.see(win)) not in (None, SECRET)
            and not SEEK.search(getattr(now, "name", "") or "")
        ):
            from .media import address

            if win.exe not in BROWSERS or address(win, focused=True) is None:
                return win  # no name, only what everybody calls it, and the cursor is in one

        def pick(rows, area):
            fields = [
                row
                for row in rows
                if row["kind"] in (50004, 50030) and row["enabled"] and row["rect"] and not SEEK.search(row["title"])
            ]
            named = [row for row in fields if words in names._norm(row["title"])] or [
                row for row in fields if names.alike(words, row["title"]) >= 0.86
            ]
            if len(named) == 1:
                return dict(named[0], fit=4, row=None)
            if len(fields) == 1 and re.search(
                r"\b(?:note|document|text|page|file|editor|field|box|letter|message)s?$", words
            ):
                return dict(fields[0], fit=4, row=None)

        if not names.click(
            place,
            self.emit,
            self.stopped,
            ui_pid=self.ui_pid,
            wait=1.0,
            flight=getattr(self, "flight", None),
            named_apps=self.named_apps,
            pick=pick,
            more=() if win.exe in BROWSERS else (50030,),
        ):  # there the whole page is a document
            self.refuse(
                "no_field", f"I can't tell which field is “{place}”. Say “click” and its name, then “start dictation”"
            )
        win = self.front()
        self.settled(win, bool)
        return win

    def opened(self):
        """The window that was opened for this, once it has a page to write on. The user's own notes are never typed into."""
        end = time.monotonic() + 5
        while True:
            win = wu.foreground()
            if win and win.exe == "notepad.exe" and win.pid != self.ui_pid:
                self.expected = win.hwnd
                return self.page()
            now = self.see(win) if win and win.pid != self.ui_pid and not wu.protected_reason(win) else None
            if now not in (None, SECRET) and now.lines and not SEEK.search(getattr(now, "name", "") or ""):
                return self.front()
            if time.monotonic() > end:
                self.refuse("no_field", "there is no page to write on yet")
            self._check()
            time.sleep(0.06)

    def follow(self, win, was, how, names):
        """Write a phrase while it is still being said. The ear may take a word back: then it is changed here as well. In the end exactly the
        same stands there as if it had been written at once. -> what was written"""
        before = was.text if was.before is None else was.before
        newline = (VK_RETURN,) if win.exe in PAGES else (0x10, VK_RETURN)
        typed, heard, last = "", "", time.monotonic()

        def wanted(phrase):
            out = written(phrase, before, names, typed=how == "typed") if phrase else ""
            return out if was.lines else re.sub(r"\s*\n\s*", " ", out)

        while True:
            self._check()
            told = self.word("words")
            if told is None:
                if time.monotonic() - last < SILENT:
                    time.sleep(0.015)
                    continue
                told = dict(text=heard, final=True)
            last, heard, final = time.monotonic(), str(told.get("text") or ""), told.get("final") is True
            if was.before is None and not final:
                continue  # what stands in this field cannot be read, so nothing could be put right
            out = wanted(heard if final else steady(heard, told.get("paused") is True))
            if final and out and was.after[:1].isalnum():
                out = (out[:-1] if out.endswith(".") and was.after.islower() else out).rstrip(" ") + " "
            same = next((n for n, (a, b) in enumerate(zip(typed, out)) if a != b), min(len(typed), len(out)))
            while same and any(
                unicodedata.category(text[same]).startswith("M") for text in (typed, out) if same < len(text)
            ):
                same -= 1  # a letter and the sign on it belong together, as in Tamil or Hindi
            if not final and same == len(out):
                continue  # nothing new, only the last word is open again
            if same < len(typed):
                now = self.settled(
                    win,
                    lambda now: now.before is not None and _plain(now.before).endswith(_plain(typed)),
                    size=len(typed) + 40,
                )
                if not now or now.before is None or not _plain(now.before).endswith(_plain(typed)):
                    if not final:
                        continue  # the app has changed it. It is not touched
                    if not out:
                        raise _Unexpected("I could not take back what I had begun to write. Please have a look")
                    return out
                self.tap(win, steps.VK["backspace"], times=len(typed) - same)
                if not typed.isascii():  # some fields take away a whole letter with its signs at once
                    left = _plain(typed[:same])[-40:]
                    now = (
                        self.settled(
                            win,
                            lambda now: now.before is not None and _plain(now.before).endswith(left),
                            size=len(typed) + 40,
                        )
                        if left
                        else None
                    )
                    if now and now.before is not None and not _plain(now.before).endswith(left):
                        keep = next(
                            (n for n in range(same, 0, -1) if _plain(now.before).endswith(_plain(typed[:n])[-40:])), 0
                        )
                        same = keep if same - keep < 12 else same
            if out[same:]:
                self.put(win, out[same:], newline)
            typed = out
            if final:
                return out

    def do_dictate(
        self, arg="", text=(), how="heard", look=False, like=False, end=False, place="", live=False, opened=False
    ):
        """Write phrases at the cursor. Without one it only looks whether that is possible.

        `how`: "heard" makes sentences of it, "typed" takes the words as they are, "spelled" are ready characters, "glue" goes on with a word.
        `place`: the field to go to first, in the user's words.
        `live`: the words come one after the other, while they are being said. `opened`: into what was opened for it just now.
        `like`: with a capital if the selected word has one, and without a full stop if it has none. `end`: go to the end of the text first."""
        win = self.opened() if opened else self.front()
        if place:
            win = self.go_to(win, place)
        elif look:
            win = self.go_to_field(win)
        was = self.spot(win)
        if end and text and was.before is not None and not was.chosen:
            self.tap(win, VK_CONTROL, steps.VK["end"])
            was = self.spot(win)
        before = was.text if was.before is None else was.before
        out, names = "", own_words()
        for phrase in [text] if isinstance(text, str) else text:
            if how in ("spelled", "glue"):
                phrase = phrase[:1].upper() + phrase[1:] if like and was.chosen[:1].isupper() else phrase
                out += (gap(before + out, phrase) if how == "spelled" else "") + phrase
            else:
                phrase = written(phrase, before + out, names, typed=how == "typed")
                if like and not out and was.chosen:  # said again: it stands in the same place
                    phrase = phrase[:-1] if phrase.endswith(".") and not was.chosen.endswith(".") else phrase
                    phrase = phrase[:1].upper() + phrase[1:] if was.chosen[:1].isupper() else phrase
                out += phrase
        if "\n" in out and not was.lines:
            if not out.strip():
                self.refuse("one_line", "this field has only one line")
            out = re.sub(r"\s*\n\s*", " ", out)
        if live:
            self.step("write")
            out = self.follow(win, was, how, names)
        elif was.after[:1].isalnum() and out and how != "glue":
            out = (out[:-1] if out.endswith(".") and was.after.islower() else out).rstrip(" ") + " "
        if not out:
            return dict(status="done", summary="Ready.", empty=True)
        if not live:
            self.step("write")
            self.put(win, out, (VK_RETURN,) if win.exe in PAGES else (0x10, VK_RETURN))
        size = max(400, 2 * len(out))
        if was.before is None:
            now = self.settled(win, lambda now: steps.plain(_plain(out)) in steps.plain(_plain(now.text)), whole=True)
            good, got = bool(now) and steps.plain(_plain(out)) in steps.plain(_plain(now.text)), ""
        else:
            now = self.settled(
                win, lambda now: now.before is not None and _plain(now.before).endswith(_plain(out)), size=size
            )
            before = now.before if now and now.before is not None else ""
            got = before[-len(out) :]
            if _plain(got) != _plain(
                out
            ):  # the app has changed something on the way, such as a list or a misspelled word
                anchor = was.before[-40:]
                at = before.rfind(anchor)
                got = before[at + len(anchor) :] if at >= 0 else ""
            good = SequenceMatcher(None, _plain(out), _plain(got), autojunk=False).ratio() > 0.85
        self.emit("verify", method="field text", p=float(good))
        if not good:
            return dict(status="unverified", summary="I wrote it, but I could not check it. Please have a look.")
        return dict(
            status="done",
            summary="Written.",
            big=like and was.chosen[:1].isupper(),
            **(dict(n=len(got), sum=stamp(got)) if got else {}),
        )

    def do_edit(self, arg="", act="", a="", b="", which=None, n=0, sum="", like=False):
        """Change what stands in the field. `a`: the words that are meant, else the selection. `which`: 1, 2, "first", "last" or "all" when they
        stand there several times. `n` and `sum` belong to the phrase that was written last."""
        win = self.front()
        was = self.spot(win, whole=True)
        if act in ("undo", "redo"):
            self.step(act)
            self.tap(win, VK_CONTROL, ord("Z" if act == "undo" else "Y"))
            if was.before is None and not was.text:
                return dict(status="unverified", summary="I tried it, but I can't read this field. Please have a look.")
            now = self.settled(win, lambda now: now.text != was.text, whole=True)
            if now and now.text == was.text:
                self.refuse("same", f"there was nothing to {act}")
            return dict(status="done", summary="Done.")
        text, before = was.text, was.before
        if before is None or len(text) >= LIMIT or not text.startswith(before):
            self.refuse(
                "unreadable",
                "I can write here, but I can't change words in this field. Say “undo that” to take back the last ones",
            )
        at = len(before)
        if act == "all":
            self.tap(win, VK_CONTROL, ord("A"))
            return dict(status="done", summary="Selected.")
        spans = self.meant(act, text, before, was.chosen, a, b, n, sum)
        if which is None and len(spans) > 1:
            return dict(
                status="failed", reason="many", summary="These words stand there several times.", count=len(spans)
            )
        if which not in (None, "all"):
            spot = {"first": 0, "last": -1}.get(which, which if isinstance(which, str) else which - 1)
            if not isinstance(spot, int) or spot >= len(spans):
                self.refuse("none", "there are not so many")
            spans = [spans[spot]]
        at_end = not text[at + len(was.chosen) :].strip()
        report = dict(alike=True) if a and key(text[spans[0][0] : spans[0][1]]) != key(a) and act != "range" else {}
        if act in ("select", "range", "word", "phrase"):
            self.pick(win, text, *spans[0])
            return dict(status="done", summary="Selected.", end=at_end, **report)
        self.step("change the text")
        new, b = text, b if act == "replace" else ""
        for start, end in reversed(spans):
            words = b
            if words and text[start:end][:1].isupper() and (like or begins(text[:start])):
                words = words[:1].upper() + words[1:]
            if a and not words:  # and the space beside it
                if text[start - 1 : start] == " " and not text[end : end + 1].isalnum():
                    start -= 1
                elif text[end : end + 1] == " ":
                    end += 1
            if act == "scratch":
                self.tap(win, steps.VK["backspace"], times=end - start)
            else:
                if (start, end) != (at, at + len(was.chosen)):
                    self.pick(win, text, start, end)
                self.put(win, words) if words else self.tap(win, steps.VK["backspace"])
            new = new[:start] + words + new[end:]
        now = self.settled(win, lambda now: _equal(now.text, new), whole=True)
        self.emit("verify", method="field text", p=float(bool(now) and _equal(now.text, new)))
        if not now or not _equal(now.text, new):
            if now and _equal(now.text, text):
                return self.fail("That did not work. The text is as it was.")
            self.tap(win, VK_CONTROL, ord("Z"))
            now = self.settled(win, lambda now: _equal(now.text, text), whole=True)
            return self.fail(
                "That went wrong, I took it back."
                if now and _equal(now.text, text)
                else "That went wrong. Say “undo that” until the text is right again."
            )
        if at_end and spans[-1][1] < len(text.rstrip()):
            self.tap(win, VK_CONTROL, steps.VK["end"])  # writing goes on where it was
        return dict(status="done", summary="Changed.", **report)

    def meant(self, act, text, before, chosen, a, b, n, sum):
        """The places in the text that an order is about."""
        at = len(before)
        if act == "range":
            for start, end in find(text, a):
                for begin, last in find(text[end:], b):
                    return [(start, end + last)]
            self.refuse("none", "I can't find these words")
        if a:
            return find(text, a) or self.refuse("none", "I can't find these words")
        if act == "word":
            word = re.search(r"[^\W_]+(?:['’-][^\W_]+)*(?=[\W_]*$)", before)
            return [word.span()] if word else self.refuse("none", "there is no word before the cursor")
        if act in ("scratch", "phrase") or not chosen and n:
            if n and stamp(before[-n:]) == sum:
                return [(at - n if act != "phrase" else at - len(before[-n:].lstrip()), at)]
            self.refuse("moved", "your last words have changed, or the cursor is somewhere else. So I left them")
        if not chosen:
            self.refuse("none", "I don't know which words. Select them first")
        return [(at, at + len(chosen))]

    def pick(self, win, text, start, end):
        """Select this part, and make sure that it is what is selected now."""
        self._check()
        ends = _ends(text, start, end)
        try:
            good = bool(ends) and choose(win, *ends)
        except (OSError, ValueError):
            good = False
        now = self.settled(win, lambda now: _equal(now.chosen, text[start:end]), whole=True) if good else None
        if not now or not _equal(now.chosen, text[start:end]) or now.before != text[:start]:
            self.refuse("select", "I could not select these words, so I changed nothing")
