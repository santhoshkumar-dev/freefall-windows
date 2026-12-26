"""The reflexes. A question to the model takes a second, and a person reacts within a quarter of one. So for everything that is quick the model is asked only once: it looks,
understands what is going on and writes a small program (program.py). Here are the eyes and the hands of such a program. They look at the window in front with every picture that
the monitor shows, sixty times a second, find on it what stands out, what changes and what lights up, read text (reading.py), and click a few thousandths of a second later.

Nothing in here knows a game or a page. Everything happens on this PC, and in no other window than the one that is in front when it begins.
"""

from __future__ import annotations

import ctypes as c
import math
import time
from ctypes import wintypes as w
from functools import lru_cache
from types import SimpleNamespace

from .program import Halt, Program, Wrong, clock

TOL = 14  # so far has a colour to be from the ground around it to stand out: of 255
KEEP = 0.008  # seconds that a picture counts as now. The next one comes after 17 thousandths
PACE = 0.012  # seconds between two clicks. Pages take them one by one, and a person sees them
SHOWN = 0.06  # and between two of them that the pointer on the glass follows
MOST = 400  # things on one picture
NEARLY = (
    0.03  # so much of a box may differ from how it looked at rest, a number or a word, and it is still the same one
)
LIT = 3.0  # so long may something stay lit until it counts as how it looks at rest
VAIN = 4  # so many clicks at one place that change nothing are enough
ANSWER = 0.12  # so long a change under the own click alone is not taken for what the click has done
TURNS = 0.045  # a light that comes back at the same place so soon was never out
OWN = 0.3  # what lights up under a click so soon after it is only the answer to that click
SECONDS, LONGEST = 180, 900
HUES = (
    (14, "red"),
    (42, "orange"),
    (70, "yellow"),
    (165, "green"),
    (195, "cyan"),
    (255, "blue"),
    (290, "purple"),
    (345, "pink"),
    (361, "red"),
)
SAME = dict(
    grey="gray",
    violet="purple",
    lila="purple",
    magenta="pink",
    rose="pink",
    turquoise="cyan",
    teal="cyan",
    aqua="cyan",
    lime="green",
    olive="green",
    navy="blue",
    gold="yellow",
    beige="white",
    silver="gray",
    crimson="red",
    scarlet="red",
    maroon="red",
    amber="orange",
    indigo="purple",
    mint="green",
)


# ---- colours


def _hsv(rgb):
    r, g, b = (one / 255 for one in rgb)
    high, low = max(r, g, b), min(r, g, b)
    far = high - low
    hue = (
        0.0
        if not far
        else 60 * (((g - b) / far) % 6 if high == r else (b - r) / far + 2 if high == g else (r - g) / far + 4)
    )
    return hue, far / high if high else 0.0, high


def names_of(rgb, near=7):
    """What one calls this colour, the best name first. At a border between two both are right."""
    hue, full, light = _hsv(rgb)
    if light < 0.18:
        return ["black"] + (["gray"] if light > 0.13 and full < 0.3 else [])
    if full < 0.16 or full < 0.24 and light < 0.35:
        first = ["white"] if light > 0.86 else ["gray"]
        first += (
            ["gray"]
            if 0.8 < light <= 0.92 and first == ["white"]
            else ["white"]
            if 0.78 < light <= 0.86
            else ["black"]
            if light < 0.24
            else []
        )
        return first + ([next(name for end, name in HUES if hue < end)] if full > 0.1 else [])
    out = []
    for at in (hue, hue - near, hue + near):
        name = next(name for end, name in HUES if at % 360 < end)
        if name not in out:
            out.append(name)
    if "orange" in out and light < 0.68 or out[0] in ("red", "yellow") and 0.25 < light < 0.5 and full < 0.75:
        out.insert(0, "brown") if out[0] == "orange" else out.append("brown")
    if out[0] in ("red", "pink", "purple") and full < 0.5 and light > 0.7 and "pink" not in out:
        out.append("pink")
    if out[0] == "pink" and hue < 325 and "purple" not in out:  # magenta: a dark one is called purple
        out.insert(light > 0.68, "purple")
    return out + (["gray"] if full < 0.24 else []) + (["white"] if full < 0.24 and light > 0.9 else [])


def parsed(text):
    """(red, green, blue) of "#2b87d1", or None when it is a name."""
    text = str(text).strip().lower().lstrip("#")
    if len(text) in (3, 6) and all(one in "0123456789abcdef" for one in text):
        text = text if len(text) == 6 else "".join(one * 2 for one in text)
        return tuple(int(text[n : n + 2], 16) for n in (0, 2, 4))
    return None


def called(rgb, text):
    """Whether one can call this colour that: "green", "dark blue", "#2b87d1"."""
    if exact := parsed(text) if str(text).startswith("#") else None:
        return max(abs(a - b) for a, b in zip(rgb, exact)) <= 32
    words = str(text).lower().replace("-", " ").split()
    if not words or SAME.get(words[-1], words[-1]) not in names_of(rgb):
        return False
    _, full, light = _hsv(rgb)
    return not (
        "dark" in words and light > 0.7 or ("light" in words or "pale" in words) and (light < 0.6 or full > 0.75)
    )


class Color(tuple):
    """A colour: three numbers from 0 to 255, that can be compared with a name."""

    __slots__ = ()
    r, g, b = (property(lambda own, n=n: own[n]) for n in range(3))

    @property
    def name(self):
        return names_of(self)[0]

    def __eq__(self, other):
        if isinstance(other, str):
            return called(self, other)
        return (
            isinstance(other, (tuple, list)) and len(other) == 3 and max(abs(a - b) for a, b in zip(self, other)) <= 24
        )

    def __ne__(self, other):
        return not self == other

    __hash__ = tuple.__hash__

    def __repr__(self):
        return f"{self.name} #{self[0]:02x}{self[1]:02x}{self[2]:02x}"

    __str__ = __repr__


# ---- what is seen


def flat(px):
    """The three colours of a part of the screen, without the fourth byte."""
    import cv2

    return cv2.cvtColor(px, cv2.COLOR_BGRA2BGR)


def ground(px):
    """The colour that most of a picture has."""
    import numpy as np

    step = max(1, int(math.sqrt(px.shape[0] * px.shape[1] / 40000))) if px.ndim == 3 else 1
    dots = px[::step, ::step].reshape(-1, 3) if px.ndim == 3 else px
    bins = (dots[:, 0] >> 3).astype(np.int32) << 10 | (dots[:, 1] >> 3).astype(np.int32) << 5 | dots[:, 2] >> 3
    best = np.bincount(bins, minlength=1).argmax()
    return tuple(int(one) for one in np.median(dots[bins == best], axis=0))


def variety(px):
    """How many colours a picture has, and how evenly they share it: 0 when it has only one."""
    import numpy as np

    bins = (px[:, :, 0] >> 4).astype(np.int32) << 8 | (px[:, :, 1] >> 4).astype(np.int32) << 4 | px[:, :, 2] >> 4
    share = np.bincount(bins.ravel()) / bins.size
    share = share[share > 0.002]
    return float(-(share * np.log(share)).sum())


def apart(px, colour, tol=TOL):
    """Where a picture has another colour than this one: 255, else 0."""
    import cv2

    a, b, d = cv2.split(cv2.absdiff(px, (*map(float, colour), 0.0)))
    return cv2.threshold(cv2.max(cv2.max(a, b), d), tol, 255, cv2.THRESH_BINARY)[1]


def between(old, new, tol=TOL):
    """Where two pictures of the same size differ."""
    import cv2

    a, b, d = cv2.split(cv2.absdiff(old, new))
    return cv2.threshold(cv2.max(cv2.max(a, b), d), tol, 255, cv2.THRESH_BINARY)[1]


def only(px, colour):
    """Where a picture has this colour: a name, "#2b87d1" or three numbers."""
    import cv2
    import numpy as np

    exact = (
        parsed(colour)
        if isinstance(colour, str) and colour.startswith("#")
        else tuple(colour)
        if not isinstance(colour, str)
        else None
    )
    if exact:
        return 255 - apart(px, exact[::-1], 32)
    words = colour.lower().replace("-", " ").split()
    name = SAME.get(words[-1], words[-1]) if words else ""
    hsv = cv2.cvtColor(px, cv2.COLOR_BGR2HSV)

    def those(hues, full, light):
        return cv2.inRange(
            hsv,
            (hues[0] // 2, round(full[0] * 255), round(light[0] * 255)),
            (min(179, hues[1] // 2), round(full[1] * 255), round(light[1] * 255)),
        )

    light = (0.18, 0.7) if "dark" in words else (0.6, 1) if "light" in words or "pale" in words else (0.18, 1)
    if name in ("white", "gray", "black"):
        return those(
            (0, 360),
            (0, 0.16 if name == "white" else 0.2 if name == "gray" else 1),
            dict(white=(0.84, 1), gray=(0.18, 0.86), black=(0, 0.18))[name],
        )
    if name == "brown":
        return those((8, 46), (0.24, 1), (0.18, 0.68))
    first, out = 0, np.zeros(px.shape[:2], np.uint8)
    for end, one in HUES:
        if one == name:
            out |= those((max(0, first - 5), end + 5), (0.2, 1), light)
        first = end
    if not out.any() and name not in {one for _, one in HUES}:
        raise ValueError(
            f"the colour {colour} is not known. Take red, orange, yellow, green, cyan, blue, purple, pink, brown, white, gray, black, or #2b87d1"
        )
    return out


def blobs(mask, small=6, join=2):
    """[(left, top, right, bottom)] of the parts that hang together, the largest first. Gaps of up to 2 * `join` dots do not part them."""
    import cv2
    import numpy as np

    fat = cv2.dilate(mask, np.ones((2 * join + 1, 2 * join + 1), np.uint8)) if join else mask
    count, _, parts, _ = cv2.connectedComponentsWithStats(fat, connectivity=8)
    parts = parts[1:count]
    if len(parts) > MOST:
        parts = parts[np.argsort(-parts[:, 4])[:MOST]]
    high, wide = mask.shape
    out = []
    for l, t, a, b, _ in parts.tolist():
        l, t, r, d = (
            l + join if l else 0,
            t + join if t else 0,
            l + a - join if l + a < wide else wide,
            t + b - join if t + b < high else high,
        )
        if r - l >= small and d - t >= small:
            out.append((l, t, r, d))
    return sorted(out, key=lambda one: -(one[2] - one[0]) * (one[3] - one[1]))


def whole(boxes, mask):
    """Things without the parts that lie inside them. A frame around everything is no thing: then its content is what counts."""
    import cv2

    high, wide = mask.shape
    out = []
    for box in boxes:
        l, t, r, b = box
        filled = cv2.countNonZero(mask[t:b, l:r]) / max(1, (r - l) * (b - t))
        if (
            r - l > 0.6 * wide
            and b - t > 0.6 * high
            and filled < 0.45
            and any(o != box and o[0] > l and o[1] > t and o[2] < r and o[3] < b for o in boxes)
        ):
            continue
        if not any(o[0] <= l and o[1] <= t and o[2] >= r and o[3] >= b for o in out):
            out.append(box)
    return out


def ink(px):
    """The part of a picture in which something is written: (left, top, right, bottom). Its frame and its round corners do not count."""
    import cv2

    high, wide = px.shape[:2]
    base = ground(px)
    count, _, parts, _ = cv2.connectedComponentsWithStats(apart(px, base, 44), connectivity=8)
    parts = [(l, t, l + a, t + b, size) for l, t, a, b, size in parts[1:count].tolist() if size > 2]
    inner = [one for one in parts if one[0] > 0 and one[1] > 0 and one[2] < wide and one[3] < high]
    if len(inner) > 1:  # a line around it
        big = max(inner, key=lambda one: (one[2] - one[0]) * (one[3] - one[1]))
        if big[4] < 0.4 * (big[2] - big[0]) * (big[3] - big[1]) and all(
            one is big or one[0] > big[0] and one[1] > big[1] and one[2] < big[2] and one[3] < big[3] for one in inner
        ):
            inner.remove(big)
    parts = inner or parts
    return (
        (
            min(one[0] for one in parts),
            min(one[1] for one in parts),
            max(one[2] for one in parts),
            max(one[3] for one in parts),
        )
        if parts
        else None
    )


def line_of(px):
    """A picture of the one line that is written in this one, with some room around it, as the reader likes it. None when nothing is."""
    import cv2

    where = ink(px)
    if not where:
        return None
    l, t, r, b = where
    room = max(4, round(0.22 * (b - t)))
    high, wide = px.shape[:2]
    cut = px[max(0, t - room) : min(high, b + room), max(0, l - room) : min(wide, r + room)]
    edges = max(0, room - t), max(0, b + room - high), max(0, room - l), max(0, r + room - wide)
    return cv2.copyMakeBorder(cut, *edges, cv2.BORDER_CONSTANT, value=ground(px)) if any(edges) else cut


class Seen:
    """What was found in one look. It is read all at once, as soon as somebody wants the text of one of them."""

    def __init__(self, px, left, top):
        self.px, self.left, self.top, self.spots = px, left, top, []

    def read(self):
        from . import reading

        todo = [
            (one, line)
            for one in self.spots
            if one.known is None
            and (line := line_of(self.px[one.inner[1] : one.inner[3], one.inner[0] : one.inner[2]])) is not None
        ]
        for one in self.spots:
            one.known = one.known or ""
        for (one, _), (text, _) in zip(todo, reading.lines([line for _, line in todo])):
            one.known = text


class Spot:
    """A thing on the screen: its middle, its size, its colour, and what is written in it. Places are those of the picture that the model has."""

    __slots__ = "x y w h left top right bottom inner seen shade known t".split()

    def __init__(self, seen, box, scale, shade=None, text=None, t=0.0):
        l, t_, r, b = box
        self.seen, self.inner, self.shade, self.known, self.t = seen, box, shade, text, t
        self.left, self.top, self.right, self.bottom = (
            round(edge * k) for edge, k in zip((l + seen.left, t_ + seen.top, r + seen.left, b + seen.top), scale * 2)
        )
        self.x, self.y = round((seen.left + (l + r) / 2) * scale[0]), round((seen.top + (t_ + b) / 2) * scale[1])
        self.w, self.h = max(1, self.right - self.left), max(1, self.bottom - self.top)

    @property
    def text(self):
        if self.known is None:
            self.seen.read()
        return self.known

    @property
    def color(self):
        if self.shade is None:
            l, t, r, b = self.inner
            self.shade = Color(ground(self.seen.px[t:b, l:r])[::-1])
        return self.shade

    size = property(lambda own: own.w * own.h)
    box = property(lambda own: (own.left, own.top, own.right, own.bottom))
    middle = center = property(lambda own: (own.x, own.y))
    width, height = property(lambda own: own.w), property(lambda own: own.h)

    def __iter__(self):
        return iter((self.x, self.y))

    def __getitem__(self, n):
        return (self.x, self.y)[n]

    def __len__(self):
        return 2

    def __eq__(self, other):
        """The same thing in another look."""
        return (
            isinstance(other, Spot)
            and max(abs(self.x - other.x), abs(self.y - other.y)) <= 6
            and max(abs(self.w - other.w), abs(self.h - other.h)) <= max(8, 0.3 * self.w)
        )

    def __hash__(self):
        return 0

    def __repr__(self):
        return f"({self.x},{self.y} {self.w}x{self.h} {self.color.name}" + (f' "{self.known}")' if self.known else ")")


class Screen:
    """The window in front, again with every picture that the monitor shows. Windows gives out one for each of them, so there is no use in asking more often."""

    def __init__(self, rect):
        from .reading import load

        load()
        import numpy as np

        self.rect, self.wide, self.high = rect, rect[2] - rect[0], rect[3] - rect[1]
        self.user, self.gdi = c.WinDLL("user32"), c.WinDLL("gdi32")
        for function, result, takes in (
            (self.user.GetDC, w.HDC, [w.HWND]),
            (self.user.ReleaseDC, c.c_int, [w.HWND, w.HDC]),
            (self.gdi.CreateCompatibleDC, w.HDC, [w.HDC]),
            (self.gdi.SelectObject, w.HGDIOBJ, [w.HDC, w.HGDIOBJ]),
            (
                self.gdi.CreateDIBSection,
                w.HBITMAP,
                [w.HDC, c.c_void_p, w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD],
            ),
            (self.gdi.DeleteObject, w.BOOL, [w.HGDIOBJ]),
            (self.gdi.DeleteDC, w.BOOL, [w.HDC]),
            (self.gdi.BitBlt, w.BOOL, [w.HDC, c.c_int, c.c_int, c.c_int, c.c_int, w.HDC, c.c_int, c.c_int, w.DWORD]),
            (self.gdi.GdiFlush, w.BOOL, []),
        ):
            function.restype, function.argtypes = result, takes
        self.screen = self.user.GetDC(None)
        self.ring = []
        head = (c.c_int32 * 10)(40, self.wide, -self.high, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)
        for _ in range(3):
            copy, bits = self.gdi.CreateCompatibleDC(self.screen), c.c_void_p()
            dots = self.gdi.CreateDIBSection(self.screen, head, 0, c.byref(bits), None, 0)
            if not copy or not dots:
                raise OSError("no room for a copy of the screen")
            before = self.gdi.SelectObject(copy, dots)
            self.ring.append(
                (
                    copy,
                    dots,
                    before,
                    np.ctypeslib.as_array((c.c_uint8 * (self.wide * self.high * 4)).from_address(bits.value)).reshape(
                        self.high, self.wide, 4
                    ),
                )
            )

    def grab(self, keep=()):
        """The next picture, not written over one of `keep`."""
        copy, _, _, px = next(one for one in self.ring if not any(one[3] is other for other in keep))
        if not self.gdi.BitBlt(copy, 0, 0, self.wide, self.high, self.screen, self.rect[0], self.rect[1], 0x00CC0020):
            raise OSError("the screen could not be copied")
        self.gdi.GdiFlush()
        return px

    def close(self):
        for copy, dots, before, _ in self.ring:
            self.gdi.SelectObject(copy, before)
            self.gdi.DeleteObject(dots)
            self.gdi.DeleteDC(copy)
        self.ring = []
        self.user.ReleaseDC(None, self.screen)


# ---- the senses and hands of a program


class Reflex:
    """What a program can do. `screen` gives pictures of the window, `hands` do things in it, `page` is the part of it that counts when nothing else is said, and `scale` turns
    dots of the window into those of the picture that the model has seen."""

    def __init__(self, screen, hands, page=None, scale=1.0, alive=lambda: None):
        self.screen, self.hands, self.scale, self.alive = (
            screen,
            hands,
            scale if isinstance(scale, tuple) else (scale, scale),
            alive,
        )
        self.page = page or (0, 0, screen.wide, screen.high)
        self.now = self.seen = None  # the last picture, and the last one that the program has looked at
        self.asked, self.stale, self.words, self.began = set(), True, [], time.perf_counter()
        self.looks, self.pressed = 0, []  # and where it has clicked last: [(when, x, y)]
        self.clicked, self.vain = (
            None,
            0,
        )  # the last click, with how it looked then, and how many of them in a row have changed nothing
        self.calm = {}  # how a box looked at rest the last time that something lit up in it
        self.pages = {}  # what was read in a box, with the picture of it: the next time only what is new there has to be read

    def names(self):
        """All that a program is given."""
        return dict(
            color=self.color,
            spots=self.spots,
            texts=self.texts,
            read=self.read,
            find=self.find,
            change=self.change,
            flashes=self.flashes,
            still=self.still,
            until=self.until,
            wait=self.wait,
            now=lambda: time.perf_counter() - self.began,
            click=self.click,
            double=self.double,
            right=self.right,
            move=self.move,
            drag=self.drag,
            press=self.press,
            hold=self.hold,
            down=self.down,
            up=self.up,
            type=self.type,
            scroll=self.scroll,
            print=self.print,
            stop=self.stop,
            time=clock(self.wait),
            draw_path=self.draw_path,
            draw_line=self.draw_line,
            draw_circle=self.draw_circle,
            draw_arc=self.draw_arc,
            draw_box=self.draw_box,
            draw_text=self.draw_text,
        )

    # -- looking
    def frame(self, question=None, fresh=False):
        """The screen as it is now. The same question twice means that they wait for something: then it is a new picture."""
        old = self.now
        if fresh or not old or self.stale or question in self.asked or time.perf_counter() - old.at > KEEP:
            self.alive()
            px = self.screen.grab([one.px for one in (self.seen, old) if one])
            self.now, self.asked, self.stale = SimpleNamespace(px=px, at=time.perf_counter()), set(), False
            self.looks += 1
        if question is not None:
            self.asked.add(question)
        return self.now

    def area(self, given, default=None):
        """((left, top, right, bottom) in dots of the window, what else was said). A box may come as four numbers in one, as four single ones, as a spot, or not at all."""
        box, rest = None, list(given)
        if rest and isinstance(rest[0], Spot):
            box = rest.pop(0).box
        elif (
            rest
            and isinstance(rest[0], (tuple, list))
            and len(rest[0]) == 4
            and all(isinstance(one, (int, float)) for one in rest[0])
        ):
            box = rest.pop(0)
        elif len(rest) >= 4 and all(isinstance(one, (int, float)) for one in rest[:4]):
            box, rest = rest[:4], rest[4:]
        elif rest and rest[0] is None:
            rest.pop(0)
        if box is None:
            return default or self.page, rest
        l, t, r, b = (edge / k for edge, k in zip(box, self.scale * 2))
        l, t, r, b = (
            max(0, math.floor(min(l, r))),
            max(0, math.floor(min(t, b))),
            min(self.screen.wide, math.ceil(max(l, r))),
            min(self.screen.high, math.ceil(max(t, b))),
        )
        if r - l < 1 or b - t < 1:
            raise ValueError(
                f"the box {tuple(round(one) for one in box)} is outside the window. A box is (left, top, right, bottom)"
            )
        return (l, t, r, b), rest

    def point(self, *where):
        """A place in dots of the window: a spot, a pair, or two numbers."""
        if len(where) == 1:
            where = where[0]
            if where is None:
                raise ValueError("there is nothing at this place: what was looked for was not found")
        try:
            x, y = where
            return float(x) / self.scale[0], float(y) / self.scale[1]
        except (TypeError, ValueError):
            raise ValueError(f"{str(where)[:60]} is no place. Give x, y or a spot") from None

    def color(self, *where):
        """The colour at a place."""
        import numpy as np

        x, y = self.point(*where)
        x, y = min(max(int(x), 0), self.screen.wide - 1), min(max(int(y), 0), self.screen.high - 1)
        frame = self.frame(("color", x, y))
        self.seen = frame
        return Color(
            int(one)
            for one in np.median(frame.px[max(0, y - 1) : y + 2, max(0, x - 1) : x + 2, :3].reshape(-1, 3), axis=0)[
                ::-1
            ]
        )

    def spots(self, *box, color=None, small=8):
        """Everything that stands out from the ground of a box, in reading order. With a colour only the parts that have it."""
        (l, t, r, b), rest = self.area(box)
        color = rest[0] if rest and color is None else color
        frame = self.frame(("spots", l, t, r, b, str(color)))
        self.seen = frame
        px = flat(frame.px[t:b, l:r])
        mask = only(px, color) if color is not None else apart(px, ground(px))
        return self.found(px, mask, l, t, small)

    def found(self, px, mask, l, t, small, at=0.0):
        from .reading import in_order

        seen = Seen(px, l, t)
        boxes = whole(blobs(mask, max(2, small / self.scale[0])), mask)
        shades = {}
        for box in boxes:
            a, u, e, d = box
            inside = px[u:d, a:e][mask[u:d, a:e] > 0]
            shades[box] = Color(ground(inside[:: max(1, len(inside) // 4000)])[::-1]) if len(inside) else None
        seen.spots = [Spot(seen, box, self.scale, shades[box], t=at) for box in in_order(boxes)]
        return list(seen.spots)

    def texts(self, *box, digits=False):
        """Every line of text in a box, in reading order."""
        (l, t, r, b), _ = self.area(box)
        frame = self.frame(("texts", l, t, r, b))
        self.seen = frame
        px = flat(frame.px[t:b, l:r])
        seen = Seen(px, l, t)
        seen.spots = [Spot(seen, where, self.scale, text=text) for text, where in self.lines(px, (l, t, r, b, digits))]
        return list(seen.spots)

    def lines(self, px, key):
        """[(text, where)] of a picture. A page changes in one place mostly, a word here and a number there. The rest is known from the last time."""
        from . import reading
        from .reading import in_order

        old, (high, wide) = self.pages.get(key), px.shape[:2]
        if old:
            new = blobs(between(old[0], px, 24), 2, 4)
            if not new:
                return old[1]
            known, cut = old[1], []
            for l, t, r, b in new:  # with the whole of every line that it touches
                l, t, r, b = l - 24, t - 14, r + 24, b + 14
                for _, (x, y, u, d) in known:
                    if x < r and u > l and y < b and d > t:
                        l, t, r, b = min(l, x - 8), min(t, y - 8), max(r, u + 8), max(b, d + 8)
                cut.append((max(0, l), max(0, t), min(wide, r), min(high, b)))
            for n in range(len(cut)):  # parts that overlap are one
                for k in range(n + 1, len(cut)):
                    a, c = cut[n], cut[k]
                    if a and c and a[0] < c[2] and c[0] < a[2] and a[1] < c[3] and c[1] < a[3]:
                        cut[n], cut[k] = None, (min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3]))
                        break
            cut = [one for one in cut if one]
            if len(cut) <= 6 and sum((r - l) * (b - t) for l, t, r, b in cut) < 0.45 * high * wide:
                kept = [
                    one
                    for one in known
                    if not any(
                        one[1][0] < r and one[1][2] > l and one[1][1] < b and one[1][3] > t for l, t, r, b in cut
                    )
                ]
                found = {where: text for text, where in kept}
                for l, t, r, b in cut:
                    found.update(
                        {
                            (x + l, y + t, u + l, d + t): text
                            for text, (x, y, u, d), _ in reading.texts(px[t:b, l:r], key[4])
                        }
                    )
                self.pages[key] = px, [(found[where], where) for where in in_order(list(found))]
                return self.pages[key][1]
        said = [(text, where) for text, where, _ in reading.texts(px, key[4])]
        if len(self.pages) > 12:
            self.pages.pop(next(iter(self.pages)))
        self.pages[key] = px, said
        return said

    def read(self, *box, digits=False):
        """What is written in a box, as one text."""
        from . import reading

        lines = self.texts(*box, digits=digits)
        if not lines:  # one sign alone may be too little for the one who looks for text
            (l, t, r, b), _ = self.area(box)
            line = line_of(flat(self.now.px[t:b, l:r]))
            return reading.lines([line], digits)[0][0] if line is not None else ""
        out, last = "", None
        for one in lines:
            out += (
                "" if last is None else " " if one.top < last.y < one.bottom or last.top < one.y < last.bottom else "\n"
            ) + one.text
            last = one
        return out

    def find(self, text, *box):
        """The place of a text in the window, or None. The best one when several are like it."""
        from difflib import SequenceMatcher

        want, best = " ".join(str(text).casefold().split()), (0.0, None)
        for one in self.texts(*box):
            have = " ".join(one.text.casefold().split())
            at = have.find(want)
            if at >= 0 and want:
                score = 1 + len(want) / len(have)
                if len(have) > len(want) + 2:  # only a part of this line
                    wide = one.inner[2] - one.inner[0]
                    one = Spot(
                        one.seen,
                        (
                            round(one.inner[0] + wide * at / len(have)),
                            one.inner[1],
                            round(one.inner[0] + wide * (at + len(want)) / len(have)),
                            one.inner[3],
                        ),
                        self.scale,
                        text=one.text[at : at + len(want)],
                    )
            else:
                score = SequenceMatcher(None, want, have, autojunk=False).ratio()
            if score > best[0]:
                best = score, one
        return best[1] if best[0] >= 0.8 else None

    # -- waiting
    def wait(self, seconds=0.05):
        end = time.perf_counter() + max(0.0, float(seconds))
        while (left := end - time.perf_counter()) > 0:
            self.alive()
            time.sleep(min(left, 0.02))
        self.stale = True

    def until(self, test, seconds=10):
        """Waits until something is true, and gives it back. None when the time is over."""
        if not callable(test):
            raise ValueError(
                "until needs something to ask again and again: until(lambda: color(300, 200) == 'green', 10)"
            )
        end = time.perf_counter() + float(seconds)
        while True:
            self.stale = True
            if came := test():
                return came
            self.alive()
            if time.perf_counter() > end:
                return None

    def change(self, *box, seconds=5, small=6):
        """Waits until a box looks different from what the program has seen last, and gives what is new there. [] when nothing changes."""
        (l, t, r, b), rest = self.area(box)
        end = time.perf_counter() + float(rest[0] if rest else seconds)
        base = self.seen or self.frame(fresh=True)
        old = flat(base.px[t:b, l:r])
        while True:
            frame = self.frame(fresh=True)
            px = flat(frame.px[t:b, l:r])
            mask = between(old, px)
            if mask.any() and (found := self.found(px, mask, l, t, small, frame.at - self.began)):
                # The button that was just pressed looks pressed. What the click has done comes a moment later, somewhere else mostly
                # and so does the button before it, when it springs back
                under = (
                    [(x * self.scale[0], y * self.scale[1]) for when, x, y in self.pressed if frame.at - when < 1.5]
                    if self.pressed and frame.at - self.pressed[-1][0] < ANSWER
                    else []
                )
                other = [
                    one
                    for one in found
                    if not any(
                        one.left - 4 <= x <= one.right + 4 and one.top - 4 <= y <= one.bottom + 4 for x, y in under
                    )
                ]
                if other or not under:
                    self.seen = frame
                    return other or found
            if time.perf_counter() > end:
                self.seen = frame
                return []

    def still(self, *box, quiet=0.15, seconds=5):
        """Waits until nothing moves in a box for a moment. False when it goes on moving."""
        (l, t, r, b), rest = self.area(box)
        quiet = float(rest[0] if rest else quiet)
        end = time.perf_counter() + float(seconds)
        old, since = flat(self.frame(fresh=True).px[t:b, l:r]), time.perf_counter()
        while True:
            frame = self.frame(fresh=True)
            px = flat(frame.px[t:b, l:r])
            if blobs(between(old, px), 4):
                old, since = px, frame.at
            self.seen = frame
            if frame.at - since >= quiet:
                return True
            if frame.at > end:
                return False

    def flashes(self, *box, count=0, quiet=0.6, seconds=12):
        """Watches what lights up in a box and goes out again, and gives these places in their order. It ends after `count` of them, or when it was quiet for a while after the last one.
        How it looks at rest nobody has to say. The first time that shows in the end: it is how it looks again and again. After that it is known, and every light counts as soon as it goes out."""
        import cv2

        (l, t, r, b), rest = self.area(box)
        quiet = float(rest[0] if rest else quiet)
        k = min(1.0, math.sqrt(90000 / max(1, (r - l) * (b - t))))  # a small copy is enough, and many of them are kept
        size = max(1, round((r - l) * k)), max(1, round((b - t) * k))
        shots, states, state = (
            [],
            [],
            None,
        )  # [(when, small picture)], and the pictures that stood still for a moment, each with how often
        known, rest_ = (
            self.calm.get((l, t, r, b)),
            None,
        )  # how it looked at rest the last time, and the picture of now that looks like that: a number beside it may be another one
        out, last, self.marks = [], time.perf_counter(), {}
        end = last + float(seconds) + max(30, count)  # something else in the box never stands still
        before, held = (
            None,
            0,
        )  # for so many pictures not one dot was different: a light that fades has a long and very weak end

        def same(a, b):
            return not blobs(between(a, b, 10), 3, 1)

        def resting():
            """At rest it looks as it does again and again between the lights. How long something stays says nothing: a light may be on for longer than it is off. When that does not tell it,
            what is more even does: a field without a light has fewer colours than one with some."""
            most = max((one.times for one in states if one is not state), default=0)
            if state.times != most:
                return state.times > most
            like = [
                one
                for one in states
                if one is not state and cv2.countNonZero(between(one.px, state.px, 20)) < 0.35 * size[0] * size[1]
            ]
            return bool(like) and variety(state.px) < min(variety(one.px) for one in like) - 0.01

        while True:
            frame = self.frame(fresh=True)
            px, now = flat(frame.px[t:b, l:r]), frame.at
            small = cv2.resize(px, size, interpolation=cv2.INTER_AREA) if k < 1 else px
            held = held + 1 if before is not None and cv2.countNonZero(between(before, small, 1)) < 9 else 0
            before = small
            if not shots or not same(shots[-1][1], small):
                shots.append((now, small, self.looks))
                state, last = None, now
                if len(shots) > 900:
                    del shots[1:400:2]
                if (
                    rest_ is not None
                    and count
                    and len(out := self.lit(shots, rest_, px, l, t, k)) >= count
                    or now > end
                ):
                    break
                continue
            if rest_ is not None:
                if count and self.burning and len(out := self.lit(shots, rest_, px, l, t, k)) >= count:
                    break
                if now - last > quiet and (
                    (out := self.lit(shots, rest_, px, l, t, k)) and not self.burning or now - last > float(seconds)
                ):
                    break
                continue
            if known is not None and held > 1 and known.shape == small.shape and self.as_calm(known, small, l, t, k):
                rest_, self.burning = small, True
                continue
            if state is None:  # it stands still
                state = next((one for one in states if same(one.px, small)), None)
                if not state:
                    states.append(state := SimpleNamespace(px=small, times=0))
                state.times += 1
                self.burning = True
            if count and self.burning and resting() and len(out := self.lit(shots, state.px, px, l, t, k)) >= count:
                break
            if now - last > (quiet if resting() else max(quiet, LIT)):
                out = self.lit(shots, small, px, l, t, k)
                if out or now - last > float(seconds):
                    break
        self.seen, self.marks = self.now, {}
        if out:
            self.calm[l, t, r, b] = small if rest_ is None else rest_
        return out[:count] if count else out

    def as_calm(self, known, small, l, t, k):
        """Whether a box looks as it did at rest, up to a number or a word beside it, and the last glow of a light. What still shines under a click of the program is no rest."""
        import cv2

        dots, clear = small.shape[0] * small.shape[1], between(known, small, 24)
        if cv2.countNonZero(clear) >= NEARLY * dots or cv2.countNonZero(between(known, small, 12)) >= 3 * NEARLY * dots:
            return False
        now = time.perf_counter()
        return not any(
            now - when < 1.5 and a / k - 12 <= x - l <= e / k + 12 and u / k - 12 <= y - t <= d / k + 12
            for a, u, e, d in blobs(clear, 3, 1)
            for when, x, y in self.pressed
        )

    burning, marks = False, {}  # something is lit still; what was found in the pictures that are kept

    def lit(self, shots, calm, px, l, t, k, now=None):
        """What was different from how it is now, for a while: since then it has gone out. What was so from the beginning did not light up. A tile that turns over is as thin as a line
        for a moment, and has not gone out therefore."""
        seen, live, gone, now = Seen(px, l, t), [], [], now or time.perf_counter()

        def large(box):
            return (box[2] - box[0]) * (box[3] - box[1])

        def meet(a, b):
            return min(a[2], b[2]) - max(a[0], b[0]) > 0.5 * min(a[2] - a[0], b[2] - b[0]) and min(a[3], b[3]) - max(
                a[1], b[1]
            ) > 0.5 * min(a[3] - a[1], b[3] - b[1])

        def pause(one, at, look):
            """Whether it was gone for too short a time to be out. When the PC is busy some pictures are missing: then one without it says nothing either."""
            return at - one.over < TURNS or look - one.look < 2 and at - one.over < 3 * TURNS

        for n, (at, small, look) in enumerate(shots):
            going, on = [], set()
            if (id(calm), id(small)) not in self.marks:  # each picture is compared with that rest once
                self.marks[id(calm), id(small)] = blobs(between(calm, small, 20), 4, 1)
            for box in self.marks[id(calm), id(small)]:
                before = [one for one in live + [one for one in gone if pause(one, at, look)] if meet(one.box, box)]
                if before:  # it goes on. What comes out of a larger light, such as an applause of the whole field, was under it all the time
                    old = min(before, key=lambda one: one.first)
                    on.update(map(id, before))
                    keep = old if large(box) <= large(old.box) < 3 * large(box) else None
                    going.append(
                        SimpleNamespace(
                            box=keep.box if keep else box, first=old.first, at=old.at, shot=keep.shot if keep else small
                        )
                    )
                else:
                    going.append(SimpleNamespace(box=box, first=n, at=at, shot=small))
            gone = [one for one in gone if id(one) not in on]
            for one in live:
                if id(one) not in on:
                    one.over, one.look = at, look
                    gone.append(one)
            live = going
        fresh = [one for one in gone if one.first and pause(one, now, self.looks)]
        out = [one for one in gone if one.first and not pause(one, now, self.looks)]
        last = max(
            (one.at for one in out), default=0.0
        )  # what began before one that is out already, and is still there, is no light: the number of the level is another one now
        self.burning = bool(fresh) or any(one.first and one.at >= last and now - one.at < LIT for one in live)

        def own(one):
            """A tile lights up under the click of the program itself. That says nothing."""
            a, u, e, d = one.box
            return any(
                -0.02 <= one.at - when < OWN and a / k - 12 <= x - l <= e / k + 12 and u / k - 12 <= y - t <= d / k + 12
                for when, x, y in self.pressed
            )

        high, wide = calm.shape[:2]  # when all of the box lights up, that is an applause and no place
        out, found = (
            [
                one
                for one in out
                if not own(one) and (one.box[2] - one.box[0]) * (one.box[3] - one.box[1]) < 0.6 * wide * high
            ],
            [],
        )
        for one in sorted(out, key=lambda one: (one.first, one.box[1] // 12, one.box[0])):
            a, u, e, d = one.box
            shade = Color(ground(one.shot[u:d, a:e])[::-1])
            found.append(
                Spot(seen, tuple(round(edge / k) for edge in one.box), self.scale, shade, t=one.at - self.began)
            )
        seen.spots = found
        return found

    # -- doing
    def places(self, where):
        """One place, or several that shall be taken one after the other."""
        if (
            len(where) == 1
            and isinstance(where[0], (list, tuple, set))
            and where[0]
            and all(isinstance(one, (Spot, tuple, list)) for one in where[0])
        ):
            return [self.point(one) for one in where[0]]
        return [self.point(*where)]

    def click(self, *where, hold=0.0, button="left", times=1):
        """A click at a place: click(x, y), click(spot), or click(list of them)."""
        if len(where) == 1 and isinstance(where[0], (list, set)) and not where[0]:
            raise ValueError("there is nothing to click: the list is empty")
        for x, y in self.places(where):
            self.alive()
            self.in_vain(x, y)
            self.pressed = [*self.pressed[-40:], (time.perf_counter(), x, y)]
            self.hands.click(x, y, button, times, float(hold))
            self.stale = True

    def in_vain(self, x, y):
        """The same place again and again, and nothing on the screen changes: the game is over, and the program has not noticed it."""
        import cv2

        look = self.now.px[::4, ::4, :3].copy() if self.now else None
        old, self.clicked = self.clicked, (x, y, look)
        if (
            old
            and look is not None
            and old[2] is not None
            and max(abs(x - old[0]), abs(y - old[1])) < 12
            and cv2.countNonZero(between(old[2], look)) < 6
        ):
            self.vain += 1
            if self.vain >= VAIN:
                raise Halt(f"{VAIN} clicks at the same place changed nothing")
        else:
            self.vain = 0

    def double(self, *where):
        self.click(*where, times=2)

    def right(self, *where):
        self.click(*where, button="right")

    def move(self, *where):
        self.hands.move(*self.point(*where))
        self.stale = True

    def drag(self, *way, seconds=0.12):
        """From one place to another, or along a path: drag(a, b), drag(x, y, x2, y2), drag([a, b, c])."""
        if len(way) >= 4 and all(isinstance(one, (int, float)) for one in way[:4]):
            way, seconds = ((way[0], way[1]), (way[2], way[3])), way[4] if len(way) > 4 else seconds
        elif len(way) == 1 and isinstance(way[0], (list, tuple)):
            way = tuple(way[0])
        elif len(way) == 3 and isinstance(way[2], (int, float)):
            way, seconds = way[:2], way[2]
        if len(way) < 2:
            raise ValueError("a drag needs two places")
        self.alive()
        self.hands.drag([self.point(one) for one in way], float(seconds))
        self.stale = True

    # -- drawing with the pen or brush of the program in front, see strokes.py
    def follow(self, line):
        """One line of the pen, as quickly as a paint program can take it."""
        from .strokes import seconds

        self.alive()
        self.hands.drag([self.point(*one) for one in line], seconds(line))
        self.stale = True

    def draw_path(self, *points, closed=False):
        """A line through several places: draw_path([(x, y), (x, y), ...])."""
        some = (
            list(points[0])
            if len(points) == 1
            and isinstance(points[0], (list, tuple))
            and points[0]
            and not isinstance(points[0][0], (int, float))
            else list(points)
        )
        if len(some) < 2:
            raise ValueError("a line needs two places")
        self.follow([*some, some[0]] if closed else some)

    def draw_line(self, *ends):
        """draw_line(x1, y1, x2, y2) or draw_line((x1, y1), (x2, y2))"""
        if len(ends) == 4 and all(isinstance(one, (int, float)) for one in ends):
            ends = (ends[0], ends[1]), (ends[2], ends[3])
        self.draw_path(*ends)

    def draw_circle(self, x, y, radius=30, high=None):
        from .strokes import circle

        self.follow(circle(float(x), float(y), max(1.0, float(radius)), high and float(high)))

    def draw_arc(self, x, y, radius, begin, end):
        from .strokes import arc

        self.follow(arc(float(x), float(y), float(radius), float(radius), float(begin), float(end), 6))

    def draw_box(self, *edges):
        """draw_box(left, top, right, bottom)"""
        from .strokes import box

        some = list(edges[0]) if len(edges) == 1 and isinstance(edges[0], (list, tuple)) else list(edges)
        a, u, e, d = (float(one) for one in some)
        self.follow(box(min(a, e), min(u, d), max(a, e), max(u, d)))

    def draw_text(self, x, y, text, size=26):
        """Words as lines of the pen, their middle at x,y."""
        from .strokes import letters

        for line in letters(float(x), float(y), text, float(size)):
            self.follow(line)

    def press(self, *keys, times=1):
        if len(keys) == 2 and isinstance(keys[1], int):
            keys, times = keys[:1], keys[1]
        for name in keys:
            for _ in range(min(200, int(times))):
                self.alive()
                self.hands.press(name)
        self.stale = True

    def hold(self, keys, seconds=0.1):
        """Keys that are held down for a while, one or several at once."""
        names = [keys] if isinstance(keys, str) else list(keys)
        for name in names:
            self.hands.key(name, True)
        try:
            self.wait(seconds)
        finally:
            for name in reversed(names):
                self.hands.key(name, False)

    def down(self, *names):
        for name in names:
            self.hands.key(name, True)
        self.stale = True

    def up(self, *names):
        for name in names:
            self.hands.key(name, False)
        self.stale = True

    def type(self, text):
        self.alive()
        self.hands.type(str(text))
        self.stale = True

    def scroll(self, notches=3, *where):
        if where:
            self.move(*where)
        self.hands.scroll(int(notches))
        self.stale = True

    # -- telling
    def print(self, *words, sep=" ", end="\n"):
        if sum(map(len, self.words)) < 4000:
            self.words.append(str(sep).join(str(one) for one in words)[:600])

    def stop(self, *why):
        raise Halt(" ".join(str(one) for one in why) or "stop")


class Fingers:
    """The mouse and the keyboard, for one window and nothing else. Before each click it is looked whether that window is still in front, where it was, and under the pointer."""

    def __init__(self, win, shown=None, aside=None, painted=False, careful=None):
        """`shown(x, y)`: the pointer on the glass follows. `aside()`: Freefall's own bar gets out of the way. `careful(x, y)`: why this place is not for a program, or ""."""
        from . import winutil as wu

        self.wu, self.win, self.shown, self.aside, self.painted, self.careful = wu, win, shown, aside, painted, careful
        self.left, self.top = win.rect[:2]
        self.clicks = self.keys = 0
        self.last = self.told = 0.0
        self.held, self.sure = [], set()
        self.at, self.name = None, self.letters(win.title)

    @staticmethod
    def letters(title):
        """The title of a window without what counts or runs in it."""
        return "".join(one for one in title.casefold() if one.isalpha())

    def guard(self, x=None, y=None):
        """The place on the screen, once everything is as it was at the start."""
        user, hwnd = self.wu.user32, self.win.hwnd
        if user.GetForegroundWindow() != hwnd:
            raise Halt("another window came to the front")
        if self.wu.window_rect(hwnd) != tuple(self.win.rect):
            raise Halt("the window was moved or has another size")
        if (now := self.wu._text(hwnd)) != self.win.title and self.letters(
            now
        ) != self.name:  # it was written for the page that was there
            raise Halt(f'another page is in the window now: "{now[:80]}"')
        if x is None:
            return None
        x, y = self.left + round(x), self.top + round(y)
        l, t, r, b = self.win.rect
        if not (l <= x < r and t <= y < b):
            raise ValueError(f"{x - l},{y - t} is outside the window")
        if r - 60 < x <= r and y < t + 44:
            raise ValueError("there is the X that closes the window")
        under = user.WindowFromPoint(w.POINT(x, y))
        if under != hwnd and user.GetAncestor(under, 2) != hwnd:
            end = time.monotonic() + 0.8
            while not self.wu.part_of(self.wu.window_at(x, y), self.win):
                if not self.aside or not self.aside(x, y) or time.monotonic() > end:
                    raise Halt("another window lies over the place to click")
                time.sleep(0.01)
        if self.careful and (x // 24, y // 24) not in self.sure:
            if why := self.careful(x, y):
                raise Halt(why)
            self.sure.add((x // 24, y // 24))
        return x, y

    def pace(self):
        while (left := self.last + PACE - time.perf_counter()) > 0:
            time.sleep(left)

    def show(self, x, y):
        self.at = x, y
        if self.shown and time.perf_counter() - self.told > SHOWN:
            self.told = time.perf_counter()
            self.shown(x, y)

    def button(self, flag):
        i = self.wu._INPUT()
        i.type = self.wu.INPUT_MOUSE
        i.mi = self.wu._MI(0, 0, 0, flag, 0, self.wu.OUR_TAG)
        return i

    def click(self, x, y, button="left", times=1, hold=0.0):
        x, y = self.guard(x, y)
        self.pace()
        down, up = (
            (0x0008, 0x0010) if button == "right" else (0x0020, 0x0040) if button == "middle" else (0x0002, 0x0004)
        )
        first = [self.wu._move_input(x, y)]
        if hold > 0:
            for _ in range(times):
                self.wu._send([*first, self.button(down)])
                first = []
                try:
                    time.sleep(min(hold, 5))
                finally:
                    self.wu._send([self.button(up)])
        else:
            self.wu._send(first + [self.button(flag) for _ in range(times) for flag in (down, up)])
        self.last = time.perf_counter()
        self.clicks += 1
        self.show(x, y)

    def move(self, x, y):
        x, y = self.guard(x, y)
        self.wu._send([self.wu._move_input(x, y)])
        self.show(x, y)

    def drag(self, way, seconds):
        """Down, along the way with a step for every picture, and up."""
        spots = [self.guard(x, y) for x, y in way]
        self.pace()
        self.wu._send([self.wu._move_input(*spots[0]), self.button(0x0002)])
        self.show(*spots[0])
        try:
            time.sleep(0.012)
            long = sum(math.dist(a, b) for a, b in zip(spots, spots[1:])) or 1
            for a, b in zip(spots, spots[1:]):
                steps = max(3 if len(spots) == 2 else 1, round(seconds * math.dist(a, b) / long / 0.008))
                for n in range(1, steps + 1):
                    self.wu._send(
                        [self.wu._move_input(a[0] + (b[0] - a[0]) * n / steps, a[1] + (b[1] - a[1]) * n / steps)]
                    )
                    time.sleep(0.008)
            time.sleep(0.016)
        finally:
            self.wu._send([self.button(0x0004)])
        self.last = time.perf_counter()
        self.clicks += 1
        self.show(*spots[-1])

    def key(self, name, down):
        self.guard()
        for code in codes(name) if down else reversed(codes(name)):
            self.wu._send([_key(code, not down)])
            if down and code not in self.held:
                self.held.append(code)
            elif not down and code in self.held:
                self.held.remove(code)
        self.keys += down

    def press(self, name):
        self.guard()
        some = codes(name)
        self.wu._send([_key(code, False) for code in some])
        time.sleep(0.017 if self.painted else 0.004)
        self.wu._send([_key(code, True) for code in reversed(some)])
        self.keys += 1

    def type(self, text):
        from .steps import letters, strokes

        self.guard()
        if self.painted:
            for some in strokes(text, (0x0D,), thread=self.wu.user32.GetWindowThreadProcessId(self.win.hwnd, None)):
                self.wu._send(some)
                time.sleep(0.01)
        else:
            every = list(letters(text, (0x0D,)))
            for n in range(0, len(every), 40):
                self.guard()
                self.wu._send([one for some in every[n : n + 40] for one in some])
                time.sleep(0.002)
        self.keys += len(text)

    def scroll(self, notches):
        from .window_actions import wheel

        self.guard()
        wheel(notches)

    def release(self):
        """Nothing stays pressed, whatever has happened."""
        for code in reversed(self.held):
            self.wu._send([_key(code, True)])
        self.held = []


def _key(code, up):
    from .steps import _key as made

    return made(code, up)


@lru_cache(256)
def codes(name):
    """The keys of "space", "ctrl+shift+a" or "ArrowLeft"."""
    from .mind import keys
    from .steps import VK

    text = "space" if name == " " else str(name).strip()
    text = text[5:] if text.lower().startswith("arrow") and len(text) > 5 else text
    if text.lower() in ("shift", "ctrl", "control", "alt"):
        return (VK[{"control": "ctrl"}.get(text.lower(), text.lower())],)
    combo = keys(text)
    if not combo or " x" in combo or "win" in combo.split("+"):
        raise ValueError(f"the key {name} cannot be pressed by a program")
    return tuple(VK.get(part) or ord(part.upper()) for part in combo.split("+"))


# ---- running one


def play(code, screen, hands, page=None, scale=1.0, seconds=SECONDS, stopped=lambda: False):
    """Runs a program of the model. -> what became of it: `fault` (what is wrong in it), `why` (what ended it, when not it itself), `said` (its prints), `seconds`, `clicks`, `keys`, `looks`.
    `stopped()`: the user wants something else. It may raise what it likes: nothing stays pressed."""
    end, broken = time.monotonic() + min(LONGEST, seconds), []

    def alive():
        try:
            over = stopped()
        except Exception as problem:  # no `except` of the program may hold that back
            broken.append(problem)
            over = True
        if over:
            raise Halt("the user stopped it")
        if time.monotonic() > end:
            raise Halt(f"its time of {round(min(LONGEST, seconds))} seconds was over")

    body = Reflex(screen, hands, page, scale, alive)
    result = SimpleNamespace(fault="", why="", said=body.words, seconds=0.0, clicks=0, keys=0, looks=0)
    began = time.perf_counter()
    try:
        program = Program(code, body.names())
        body.began = began = time.perf_counter()
        program.run(alive)
    except Wrong as problem:
        result.fault = str(problem)
    except Halt as over:
        result.why = str(over)
    finally:
        hands.release()
        result.seconds, result.clicks, result.keys, result.looks = (
            time.perf_counter() - began,
            hands.clicks,
            hands.keys,
            body.looks,
        )
    if broken:
        raise broken[0]
    return result


def able():
    """Whether this PC has what the reflexes need."""
    from . import reading

    return reading.able()


def warm():
    """Load everything and use it once, so that the first program starts at once."""
    from . import reading

    reading.load()
    import numpy as np

    px = np.zeros((120, 160, 4), np.uint8)
    px[40:80, 50:90] = 255
    blobs(apart(flat(px), ground(flat(px))))
    only(flat(px), "green")
    reading.warm()
